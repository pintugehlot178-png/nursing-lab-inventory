import csv
import functools
import io
import json
import mimetypes
import os
import re
import secrets
from datetime import date, datetime
from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

mimetypes.add_type("image/webp", ".webp")

from db import (
    DATA_DIR,
    ITEM_STATUSES,
    LOG_TYPES,
    RETURN_STATUSES,
    derive_lab_prefix,
    get_connection,
    init_db,
    seed_db,
)

app = Flask(__name__)


def _load_or_create_secret():
    env_secret = os.environ.get("SECRET_KEY", "").strip()
    if env_secret:
        return env_secret
    for candidate_dir in (DATA_DIR, "/tmp"):
        try:
            os.makedirs(candidate_dir, exist_ok=True)
            key_path = os.path.join(candidate_dir, ".jd_lab_secret_key")
            if os.path.exists(key_path):
                with open(key_path, "r", encoding="utf-8") as f:
                    val = f.read().strip()
                    if val:
                        return val
            val = secrets.token_hex(32)
            with open(key_path, "w", encoding="utf-8") as f:
                f.write(val)
            return val
        except OSError:
            continue
    return secrets.token_hex(32)


def is_unique_violation(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "unique constraint failed" in msg
        or "duplicate key value violates unique constraint" in msg
        or "23505" in msg
    )


app.secret_key = _load_or_create_secret()

_DB_INITIALIZED = False


def ensure_db_ready():
    global _DB_INITIALIZED
    if _DB_INITIALIZED:
        return
    init_db()
    seed_db()
    _DB_INITIALIZED = True


@app.before_request
def _before_request_init():
    if request.endpoint == "static":
        return
    ensure_db_ready()


ensure_db_ready()


def today_iso():
    return date.today().isoformat()


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_all_labs(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM labs ORDER BY lab_name ASC").fetchall()]


def get_current_user(conn):
    uid = session.get("user_id")
    if not uid:
        return None
    user = conn.execute(
        "SELECT user_id, username, full_name, role, is_active FROM users WHERE user_id = ?",
        (uid,),
    ).fetchone()
    if not user or not user["is_active"]:
        return None
    u = dict(user)
    if u["role"] == "admin":
        u["assigned_labs"] = [r["lab_name"] for r in get_all_labs(conn)]
    else:
        rows = conn.execute(
            """
            SELECT l.lab_name
            FROM tutor_labs tl
            JOIN labs l ON l.lab_id = tl.lab_id
            WHERE tl.user_id = ?
            ORDER BY l.lab_name ASC
            """,
            (u["user_id"],),
        ).fetchall()
        u["assigned_labs"] = [r["lab_name"] for r in rows]
    return u


def login_required(api=True):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            conn = get_connection()
            try:
                user = get_current_user(conn)
            finally:
                conn.close()
            if not user:
                if api:
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("login"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def admin_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        conn = get_connection()
        try:
            user = get_current_user(conn)
        finally:
            conn.close()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] != "admin":
            return jsonify({"error": "Admin privileges required."}), 403
        return fn(*args, **kwargs)
    return wrapper


def enforce_lab_access(user, requested_lab=""):
    """Return allowed lab filter list and validate requested_lab if provided."""
    allowed = user["assigned_labs"]
    if requested_lab:
        if requested_lab not in allowed:
            return None, False
        return [requested_lab], True
    return allowed, True


def generate_next_item_code(conn, lab_name: str) -> str:
    row = conn.execute(
        "SELECT lab_code_prefix FROM labs WHERE lab_name = ?", (lab_name,)
    ).fetchone()
    prefix = (row["lab_code_prefix"] if row else derive_lab_prefix(lab_name)).upper()
    existing = conn.execute(
        "SELECT item_code FROM items WHERE UPPER(item_code) LIKE UPPER(?)",
        (f"{prefix}-%",),
    ).fetchall()
    max_num = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$", re.IGNORECASE)
    for r in existing:
        m = pattern.match(r["item_code"].strip())
        if m:
            num = int(m.group(1))
            if num > max_num:
                max_num = num
    candidate_num = max_num + 1
    while True:
        code = f"{prefix}-{candidate_num:03d}"
        exists = conn.execute(
            "SELECT 1 FROM items WHERE UPPER(item_code) = UPPER(?)", (code,)
        ).fetchone()
        if not exists:
            return code
        candidate_num += 1


def build_items_query(allowed_labs, status="", q=""):
    if not allowed_labs:
        return "SELECT * FROM items WHERE 1=0", []
    placeholders = ",".join("?" for _ in allowed_labs)
    sql = f"""
        SELECT
            i.*,
            (
                SELECT MIN(s.expiry_date)
                FROM stock_in s
                WHERE s.item_id = i.item_id
                  AND s.expiry_date IS NOT NULL
                  AND TRIM(s.expiry_date) != ''
            ) AS nearest_expiry
        FROM items i
        WHERE i.lab_name IN ({placeholders})
    """
    params = list(allowed_labs)
    if status:
        sql += " AND i.status = ?"
        params.append(status)
    if q:
        like = f"%{q.strip()}%"
        sql += " AND (UPPER(i.item_code) LIKE UPPER(?) OR LOWER(i.item_name) LIKE LOWER(?) OR LOWER(i.notes) LIKE LOWER(?))"
        params.extend([like, like, like])
    sql += " ORDER BY i.lab_name ASC, i.item_name ASC"
    return sql, params


def enrich_item_row(row):
    item = dict(row)
    today = date.today()
    nearest_expiry = item.get("nearest_expiry") or None
    days_to_expiry = None
    if nearest_expiry:
        try:
            exp_dt = datetime.strptime(nearest_expiry, "%Y-%m-%d").date()
            days_to_expiry = (exp_dt - today).days
        except ValueError:
            days_to_expiry = None

    is_low_stock = item["available_qty"] <= item["min_qty"]
    is_expired = days_to_expiry is not None and days_to_expiry < 0
    is_expiring_soon = days_to_expiry is not None and 0 <= days_to_expiry <= 60

    if is_low_stock or is_expired:
        alert_level = "red"
    elif is_expiring_soon:
        alert_level = "yellow"
    else:
        alert_level = "none"

    flags = []
    if is_low_stock:
        flags.append("LOW STOCK")
    if is_expired:
        flags.append("EXPIRED")
    elif is_expiring_soon:
        flags.append(f"EXPIRING ({days_to_expiry}d)")

    item["nearest_expiry"] = nearest_expiry
    item["days_to_expiry"] = days_to_expiry
    item["is_low_stock"] = is_low_stock
    item["is_expired"] = is_expired
    item["is_expiring_soon"] = is_expiring_soon
    item["alert_level"] = alert_level
    item["alert_flag"] = " | ".join(flags) if flags else "OK"
    item["type_label"] = "Dummy / Asset" if item["is_dummy_or_asset"] else "Consumable"
    return item


def get_summary_metrics(conn, allowed_labs):
    if not allowed_labs:
        return {
            "total_items": 0,
            "total_units": 0,
            "currently_issued_out": 0,
            "currently_issued_qty": 0,
            "low_stock_alerts": 0,
            "low_stock_count": 0,
            "expiring_count": 0,
            "damaged_under_repair": 0,
        }
    placeholders = ",".join("?" for _ in allowed_labs)
    total_items = conn.execute(
        f"SELECT COUNT(*) FROM items WHERE lab_name IN ({placeholders})", allowed_labs
    ).fetchone()[0]
    total_units = conn.execute(
        f"SELECT COALESCE(SUM(available_qty), 0) FROM items WHERE lab_name IN ({placeholders})",
        allowed_labs,
    ).fetchone()[0]
    issued_row = conn.execute(
        f"""
        SELECT COUNT(*) AS cnt, COALESCE(SUM(r.qty_issued), 0) AS qty
        FROM issue_register r
        JOIN items i ON i.item_id = r.item_id
        WHERE r.return_status = 'Issued'
          AND (r.lab_name IN ({placeholders}) OR i.lab_name IN ({placeholders}))
        """,
        allowed_labs + allowed_labs,
    ).fetchone()
    damaged_items = conn.execute(
        f"SELECT COUNT(*) FROM items WHERE status IN ('Damaged', 'Condemned') AND lab_name IN ({placeholders})",
        allowed_labs,
    ).fetchone()[0]

    all_rows = conn.execute(
        f"""
        SELECT i.item_id, i.available_qty, i.min_qty,
               (SELECT MIN(s.expiry_date) FROM stock_in s
                WHERE s.item_id = i.item_id AND s.expiry_date IS NOT NULL AND TRIM(s.expiry_date) != '') AS nearest_expiry
        FROM items i
        WHERE i.lab_name IN ({placeholders})
        """,
        allowed_labs,
    ).fetchall()
    today = date.today()
    low_stock_count = 0
    expiring_count = 0
    alert_items_count = 0
    for r in all_rows:
        low = r["available_qty"] <= r["min_qty"]
        exp_soon = False
        if r["nearest_expiry"]:
            try:
                days = (datetime.strptime(r["nearest_expiry"], "%Y-%m-%d").date() - today).days
                if days <= 60:
                    exp_soon = True
            except ValueError:
                pass
        if low:
            low_stock_count += 1
        if exp_soon:
            expiring_count += 1
        if low or exp_soon:
            alert_items_count += 1

    return {
        "total_items": total_items,
        "total_units": total_units,
        "currently_issued_out": issued_row["cnt"],
        "currently_issued_qty": issued_row["qty"],
        "low_stock_alerts": alert_items_count,
        "low_stock_count": low_stock_count,
        "expiring_count": expiring_count,
        "damaged_under_repair": damaged_items,
    }


def csv_response(filename, headers, rows):
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow(r)
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ==================== AUTH ROUTES ====================


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        conn = get_connection()
        try:
            if get_current_user(conn):
                return redirect(url_for("index"))
        finally:
            conn.close()
        return render_template("login.html")

    # POST JSON or form
    data = request.get_json(silent=True) or request.form
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_connection()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = ?", (username,)
        ).fetchone()
        if not user or not user["is_active"] or not check_password_hash(user["password_hash"], password):
            if request.is_json:
                return jsonify({"error": "Invalid Login ID or password."}), 401
            return render_template("login.html", error="Invalid Login ID or password.", username=username)

        session["user_id"] = user["user_id"]
        if request.is_json:
            return jsonify({"message": "Logged in.", "role": user["role"]})
        return redirect(url_for("index"))
    finally:
        conn.close()


@app.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    if request.is_json:
        return jsonify({"message": "Logged out."})
    return redirect(url_for("login"))


@app.route("/api/me", methods=["GET"])
@login_required(api=True)
def api_me():
    conn = get_connection()
    try:
        user = get_current_user(conn)
        return jsonify({"user": user})
    finally:
        conn.close()


@app.route("/api/dashboard", methods=["GET"])
@login_required(api=True)
def api_dashboard():
    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs = user["assigned_labs"]
        summary = get_summary_metrics(conn, allowed_labs)

        # Low stock & expiring alerts
        sql, params = build_items_query(allowed_labs)
        all_items = [enrich_item_row(r) for r in conn.execute(sql, params).fetchall()]
        alerts = [it for it in all_items if it["alert_level"] != "none"]
        alerts.sort(key=lambda x: (0 if x["alert_level"] == "red" else 1, x["available_qty"]))

        # Active issued out entries
        active_issues = query_issues(conn, allowed_labs, status="Issued")

        # Per-lab breakdown
        lab_breakdown = []
        for lname in allowed_labs:
            lab_items = [it for it in all_items if it["lab_name"] == lname]
            lab_breakdown.append({
                "lab_name": lname,
                "item_count": len(lab_items),
                "total_units": sum(it["available_qty"] for it in lab_items),
                "alert_count": sum(1 for it in lab_items if it["alert_level"] != "none"),
                "damaged_count": sum(1 for it in lab_items if it["status"] in ("Damaged", "Condemned")),
            })

        # Current year bi-annual May/Nov audit status
        today = date.today()
        yr = today.year
        may_cycle = f"{yr}-05"
        nov_cycle = f"{yr}-11"
        audit_summary = []
        for lname in allowed_labs:
            def _cycle_st(cstr, tmonth):
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt, MAX(d.log_date) AS last_date
                    FROM damage_audit d
                    JOIN items i ON i.item_id = d.item_id
                    WHERE i.lab_name = ? AND d.log_type = 'Audit_Check' AND d.audit_cycle = ?
                    """,
                    (lname, cstr),
                ).fetchone()
                if (row["cnt"] or 0) > 0:
                    return {"status": "Completed", "last_date": row["last_date"]}
                if today.month > tmonth:
                    return {"status": "Overdue", "last_date": None}
                if today.month == tmonth:
                    return {"status": "Due Now", "last_date": None}
                return {"status": "Upcoming", "last_date": None}

            audit_summary.append({
                "lab_name": lname,
                "may": _cycle_st(may_cycle, 5),
                "november": _cycle_st(nov_cycle, 11),
            })

        return jsonify({
            "summary": summary,
            "alerts": alerts[:8],
            "active_issues": active_issues[:8],
            "lab_breakdown": lab_breakdown,
            "audit_year": yr,
            "audit_summary": audit_summary,
        })
    finally:
        conn.close()


@app.route("/")
@login_required(api=False)
def index():
    conn = get_connection()
    try:
        user = get_current_user(conn)
        return render_template(
            "index.html",
            user=user,
            labs=user["assigned_labs"],
            statuses=ITEM_STATUSES,
        )
    finally:
        conn.close()


# ==================== LABS & ADMIN USER MANAGEMENT ====================


@app.route("/api/labs", methods=["GET"])
@login_required(api=True)
def list_labs():
    conn = get_connection()
    try:
        user = get_current_user(conn)
        all_labs = get_all_labs(conn)
        if user["role"] == "admin":
            labs = all_labs
        else:
            allowed = set(user["assigned_labs"])
            labs = [l for l in all_labs if l["lab_name"] in allowed]
        return jsonify({"labs": labs})
    finally:
        conn.close()


@app.route("/api/labs", methods=["POST"])
@admin_required
def create_lab():
    data = request.get_json(silent=True) or {}
    lab_name = (data.get("lab_name") or "").strip()
    prefix = (data.get("lab_code_prefix") or "").strip().upper()
    if not lab_name:
        return jsonify({"error": "Lab name is required."}), 400
    if not prefix:
        prefix = derive_lab_prefix(lab_name)
    prefix = re.sub(r"[^A-Z0-9]", "", prefix)[:5] or "LAB"

    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO labs (lab_name, lab_code_prefix, created_at) VALUES (?, ?, ?)",
            (lab_name, prefix, today_iso()),
        )
        conn.commit()
        return jsonify({
            "lab": {
                "lab_id": cur.lastrowid,
                "lab_name": lab_name,
                "lab_code_prefix": prefix,
            },
            "message": f"Lab '{lab_name}' ({prefix}) added.",
        }), 201
    except Exception as exc:
        if is_unique_violation(exc):
            return jsonify({"error": f"Lab '{lab_name}' already exists."}), 409
        return jsonify({"error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/labs/<int:lab_id>", methods=["DELETE"])
@admin_required
def delete_lab(lab_id):
    force = request.args.get("force", "0") == "1"
    conn = get_connection()
    try:
        lab = conn.execute("SELECT * FROM labs WHERE lab_id = ?", (lab_id,)).fetchone()
        if not lab:
            return jsonify({"error": "Lab not found."}), 404

        lab_name = lab["lab_name"]
        item_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE lab_name = ?", (lab_name,)
        ).fetchone()[0]

        if item_count > 0 and not force:
            return jsonify({
                "error": f"Lab '{lab_name}' still has {item_count} item(s). Confirm to delete the lab and all its items.",
                "requires_force": True,
                "item_count": item_count,
            }), 409

        if item_count > 0:
            conn.execute("DELETE FROM items WHERE lab_name = ?", (lab_name,))
        conn.execute("DELETE FROM issue_register WHERE lab_name = ?", (lab_name,))
        conn.execute("DELETE FROM labs WHERE lab_id = ?", (lab_id,))
        conn.commit()
        return jsonify({"message": f"Deleted lab '{lab_name}'."})
    finally:
        conn.close()


@app.route("/api/admin/tutors", methods=["GET"])
@admin_required
def list_tutors():
    conn = get_connection()
    try:
        users = conn.execute(
            "SELECT user_id, username, full_name, role, is_active, created_at FROM users WHERE role = 'tutor' ORDER BY full_name ASC"
        ).fetchall()
        result = []
        for u in users:
            ud = dict(u)
            lab_rows = conn.execute(
                """
                SELECT l.lab_id, l.lab_name
                FROM tutor_labs tl
                JOIN labs l ON l.lab_id = tl.lab_id
                WHERE tl.user_id = ?
                ORDER BY l.lab_name ASC
                """,
                (u["user_id"],),
            ).fetchall()
            ud["assigned_labs"] = [r["lab_name"] for r in lab_rows]
            result.append(ud)

        labs = get_all_labs(conn)
        for l in labs:
            l["item_count"] = conn.execute(
                "SELECT COUNT(*) FROM items WHERE lab_name = ?", (l["lab_name"],)
            ).fetchone()[0]
        return jsonify({"tutors": result, "labs": labs})
    finally:
        conn.close()


@app.route("/api/admin/tutors", methods=["POST"])
@admin_required
def create_tutor():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    username = (data.get("username") or "").strip().lower()
    password = (data.get("password") or "").strip()
    assigned_labs = data.get("assigned_labs") or []

    if not full_name or not username:
        return jsonify({"error": "Tutor Name and Login ID are required."}), 400
    if not re.match(r"^[a-z0-9._-]{3,32}$", username):
        return jsonify({"error": "Login ID must be 3-32 lowercase letters, numbers, dots, _ or -."}), 400
    if not password:
        password = f"lab{secrets.randbelow(9000) + 1000}"

    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
            VALUES (?, ?, ?, 'tutor', 1, ?)
            """,
            (username, generate_password_hash(password), full_name, today_iso()),
        )
        uid = cur.lastrowid
        for lname in assigned_labs:
            lab_row = conn.execute("SELECT lab_id FROM labs WHERE lab_name = ?", (lname,)).fetchone()
            if lab_row:
                conn.execute(
                    "INSERT INTO tutor_labs (user_id, lab_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
                    (uid, lab_row["lab_id"]),
                )
        conn.commit()
        return jsonify({
            "user_id": uid,
            "username": username,
            "password": password,
            "full_name": full_name,
            "assigned_labs": assigned_labs,
            "message": f"Tutor '{full_name}' added.",
        }), 201
    except Exception as exc:
        if is_unique_violation(exc):
            return jsonify({"error": f"Login ID '{username}' already exists."}), 409
        return jsonify({"error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/admin/tutors/<int:user_id>", methods=["PUT"])
@admin_required
def update_tutor(user_id):
    data = request.get_json(silent=True) or {}
    conn = get_connection()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE user_id = ? AND role = 'tutor'", (user_id,)
        ).fetchone()
        if not user:
            return jsonify({"error": "Tutor not found."}), 404

        full_name = (data.get("full_name") or user["full_name"]).strip()
        is_active = 1 if data.get("is_active", user["is_active"]) else 0
        new_password = (data.get("password") or "").strip()

        if new_password:
            conn.execute(
                "UPDATE users SET full_name = ?, is_active = ?, password_hash = ? WHERE user_id = ?",
                (full_name, is_active, generate_password_hash(new_password), user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET full_name = ?, is_active = ? WHERE user_id = ?",
                (full_name, is_active, user_id),
            )

        if "assigned_labs" in data:
            conn.execute("DELETE FROM tutor_labs WHERE user_id = ?", (user_id,))
            for lname in data["assigned_labs"] or []:
                lab_row = conn.execute("SELECT lab_id FROM labs WHERE lab_name = ?", (lname,)).fetchone()
                if lab_row:
                    conn.execute(
                        "INSERT INTO tutor_labs (user_id, lab_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
                        (user_id, lab_row["lab_id"]),
                    )

        conn.commit()
        return jsonify({"message": f"Updated tutor '{full_name}'."})
    finally:
        conn.close()


# ==================== ITEMS & AUTO CODE GENERATION ====================


@app.route("/api/items/next_code", methods=["GET"])
@login_required(api=True)
def api_next_code():
    lab_name = request.args.get("lab_name", "").strip()
    conn = get_connection()
    try:
        user = get_current_user(conn)
        if not lab_name and user["assigned_labs"]:
            lab_name = user["assigned_labs"][0]
        if lab_name not in user["assigned_labs"]:
            return jsonify({"error": "Lab not accessible."}), 403
        return jsonify({"item_code": generate_next_item_code(conn, lab_name)})
    finally:
        conn.close()


@app.route("/api/items", methods=["GET"])
@login_required(api=True)
def list_items():
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    alert_only = request.args.get("alert_only", "0") == "1"

    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403

        sql, params = build_items_query(allowed_labs, status=status, q=q)
        rows = conn.execute(sql, params).fetchall()
        items = [enrich_item_row(r) for r in rows]
        if alert_only:
            items = [it for it in items if it["alert_level"] != "none"]
        summary = get_summary_metrics(conn, user["assigned_labs"])
        return jsonify({"items": items, "summary": summary})
    finally:
        conn.close()


@app.route("/api/items", methods=["POST"])
@login_required(api=True)
def create_item():
    data = request.get_json(silent=True) or {}
    item_code = (data.get("item_code") or "").strip().upper()
    item_name = (data.get("item_name") or "").strip()
    lab_name = (data.get("lab_name") or "").strip()
    is_dummy = 1 if data.get("is_dummy_or_asset") else 0
    available_qty = parse_int(data.get("available_qty"), 0)
    min_qty = parse_int(data.get("min_qty"), 0)
    status = (data.get("status") or "Available").strip()
    notes = (data.get("notes") or "").strip()

    if not item_name:
        return jsonify({"error": "Item Name is required."}), 400
    if status not in ITEM_STATUSES:
        return jsonify({"error": "Invalid Item Status."}), 400
    if available_qty < 0 or min_qty < 0:
        return jsonify({"error": "Quantities cannot be negative."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        if lab_name not in user["assigned_labs"]:
            return jsonify({"error": "You can only add items to your assigned lab(s)."}), 403
        lab_exists = conn.execute("SELECT 1 FROM labs WHERE lab_name = ?", (lab_name,)).fetchone()
        if not lab_exists:
            return jsonify({"error": "Invalid Lab Name."}), 400

        if not item_code:
            item_code = generate_next_item_code(conn, lab_name)

        cur = conn.execute(
            """
            INSERT INTO items (item_code, item_name, lab_name, is_dummy_or_asset, available_qty, min_qty, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_code, item_name, lab_name, is_dummy, available_qty, min_qty, status, notes),
        )
        conn.commit()
        return jsonify({
            "item_id": cur.lastrowid,
            "item_code": item_code,
            "message": f"Item {item_code} added successfully.",
        }), 201
    except Exception as exc:
        if is_unique_violation(exc):
            return jsonify({"error": f"Item code '{item_code}' already exists."}), 409
        return jsonify({"error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/items/<int:item_id>", methods=["PUT"])
@login_required(api=True)
def update_item(item_id):
    data = request.get_json(silent=True) or {}
    item_code = (data.get("item_code") or "").strip().upper()
    item_name = (data.get("item_name") or "").strip()
    lab_name = (data.get("lab_name") or "").strip()
    is_dummy = 1 if data.get("is_dummy_or_asset") else 0
    available_qty = parse_int(data.get("available_qty"), 0)
    min_qty = parse_int(data.get("min_qty"), 0)
    status = (data.get("status") or "Available").strip()
    notes = (data.get("notes") or "").strip()

    if not item_code or not item_name:
        return jsonify({"error": "Item Code and Item Name are required."}), 400
    if status not in ITEM_STATUSES or available_qty < 0 or min_qty < 0:
        return jsonify({"error": "Invalid Status or negative quantity."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        existing = conn.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Item not found."}), 404
        if existing["lab_name"] not in user["assigned_labs"] or lab_name not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to selected lab."}), 403

        conn.execute(
            """
            UPDATE items
            SET item_code = ?, item_name = ?, lab_name = ?, is_dummy_or_asset = ?,
                available_qty = ?, min_qty = ?, status = ?, notes = ?
            WHERE item_id = ?
            """,
            (item_code, item_name, lab_name, is_dummy, available_qty, min_qty, status, notes, item_id),
        )
        conn.commit()
        return jsonify({"message": "Item updated."})
    except Exception as exc:
        if is_unique_violation(exc):
            return jsonify({"error": f"Item code '{item_code}' already exists."}), 409
        return jsonify({"error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/items/<int:item_id>", methods=["DELETE"])
@login_required(api=True)
def delete_item(item_id):
    conn = get_connection()
    try:
        user = get_current_user(conn)
        existing = conn.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Item not found."}), 404
        if existing["lab_name"] not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to this item's lab."}), 403

        conn.execute("DELETE FROM items WHERE item_id = ?", (item_id,))
        conn.commit()
        return jsonify({"message": f"Deleted item {existing['item_code']} ({existing['item_name']})."})
    finally:
        conn.close()


# ==================== STOCK IN ====================


def query_stock_in(conn, allowed_labs, from_date="", to_date="", q=""):
    if not allowed_labs:
        return []
    placeholders = ",".join("?" for _ in allowed_labs)
    sql = f"""
        SELECT s.*, i.item_code, i.item_name, i.lab_name, i.is_dummy_or_asset
        FROM stock_in s
        JOIN items i ON i.item_id = s.item_id
        WHERE i.lab_name IN ({placeholders})
    """
    params = list(allowed_labs)
    if from_date:
        sql += " AND s.date_received >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND s.date_received <= ?"
        params.append(to_date)
    if q:
        like = f"%{q.strip()}%"
        sql += " AND (UPPER(i.item_code) LIKE UPPER(?) OR LOWER(i.item_name) LIKE LOWER(?) OR LOWER(s.invoice_or_po) LIKE LOWER(?) OR LOWER(s.entered_by) LIKE LOWER(?))"
        params.extend([like, like, like, like])
    sql += " ORDER BY s.date_received DESC, s.stock_in_id DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


@app.route("/api/stock_in", methods=["GET"])
@login_required(api=True)
def list_stock_in():
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    lab = request.args.get("lab", "").strip()
    q = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        return jsonify({"entries": query_stock_in(conn, allowed_labs, from_date, to_date, q)})
    finally:
        conn.close()


@app.route("/api/stock_in", methods=["POST"])
@login_required(api=True)
def create_stock_in():
    data = request.get_json(silent=True) or {}
    item_id = parse_int(data.get("item_id"), 0)
    date_received = (data.get("date_received") or today_iso()).strip()
    invoice_or_po = (data.get("invoice_or_po") or "").strip()
    qty_added = parse_int(data.get("qty_added"), 0)
    expiry_date = (data.get("expiry_date") or "").strip() or None
    entered_by = (data.get("entered_by") or "").strip()

    if item_id <= 0 or qty_added <= 0 or not entered_by:
        return jsonify({"error": "Item, Quantity Added (>0), and Entered By are required."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        item = conn.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()
        if not item:
            return jsonify({"error": "Selected item not found."}), 404
        if item["lab_name"] not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to this item's lab."}), 403

        conn.execute(
            """
            INSERT INTO stock_in (item_id, date_received, invoice_or_po, qty_added, expiry_date, entered_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item_id, date_received, invoice_or_po, qty_added, expiry_date, entered_by),
        )
        new_qty = item["available_qty"] + qty_added
        new_status = "Available" if item["status"] == "In_Use" and new_qty > 0 else item["status"]
        conn.execute(
            "UPDATE items SET available_qty = ?, status = ? WHERE item_id = ?",
            (new_qty, new_status, item_id),
        )
        conn.commit()
        return jsonify({"message": f"Added {qty_added} units to {item['item_code']}.", "new_qty": new_qty}), 201
    finally:
        conn.close()


# ==================== ISSUE & RETURN ====================


def query_issues(conn, allowed_labs, from_date="", to_date="", status="", q=""):
    if not allowed_labs:
        return []
    placeholders = ",".join("?" for _ in allowed_labs)
    sql = f"""
        SELECT r.*, i.item_code, i.item_name, i.is_dummy_or_asset, i.status AS item_status
        FROM issue_register r
        JOIN items i ON i.item_id = r.item_id
        WHERE (r.lab_name IN ({placeholders}) OR i.lab_name IN ({placeholders}))
    """
    params = list(allowed_labs) + list(allowed_labs)
    if from_date:
        sql += " AND r.issue_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND r.issue_date <= ?"
        params.append(to_date)
    if status:
        sql += " AND r.return_status = ?"
        params.append(status)
    if q:
        like = f"%{q.strip()}%"
        sql += """ AND (
            UPPER(i.item_code) LIKE UPPER(?) OR
            LOWER(i.item_name) LIKE LOWER(?) OR
            LOWER(r.course_batch) LIKE LOWER(?) OR
            LOWER(r.faculty_or_group) LIKE LOWER(?) OR
            LOWER(r.coordinator_name) LIKE LOWER(?)
        )"""
        params.extend([like, like, like, like, like])
    sql += " ORDER BY CASE WHEN r.return_status = 'Issued' THEN 0 ELSE 1 END, r.issue_date DESC, r.issue_id DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


@app.route("/api/issues", methods=["GET"])
@login_required(api=True)
def list_issues():
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        return jsonify({"issues": query_issues(conn, allowed_labs, from_date, to_date, status, q)})
    finally:
        conn.close()


@app.route("/api/issues", methods=["POST"])
@login_required(api=True)
def create_issue():
    data = request.get_json(silent=True) or {}
    issue_date = (data.get("issue_date") or today_iso()).strip()
    lab_name = (data.get("lab_name") or "").strip()
    course_batch = (data.get("course_batch") or "").strip()
    faculty_or_group = (data.get("faculty_or_group") or "").strip()
    item_id = parse_int(data.get("item_id"), 0)
    qty_issued = parse_int(data.get("qty_issued"), 0)
    coordinator_name = (data.get("coordinator_name") or "").strip()

    if item_id <= 0 or qty_issued <= 0 or not course_batch or not faculty_or_group or not coordinator_name:
        return jsonify({"error": "Lab, Course/Batch, Faculty/Group, Item, Qty Issued (>0), and Coordinator are required."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        item = conn.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()
        if not item:
            return jsonify({"error": "Item not found."}), 404
        if item["lab_name"] not in user["assigned_labs"] or lab_name not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to selected lab."}), 403
        if item["status"] == "Condemned":
            return jsonify({"error": f"{item['item_code']} is Condemned and cannot be issued."}), 400
        if item["available_qty"] < qty_issued:
            return jsonify({"error": f"Insufficient stock for {item['item_code']}. Available: {item['available_qty']}."}), 400

        new_qty = item["available_qty"] - qty_issued
        new_status = item["status"]
        if item["is_dummy_or_asset"] and new_qty == 0:
            new_status = "In_Use"

        cur = conn.execute(
            """
            INSERT INTO issue_register (
                issue_date, lab_name, course_batch, faculty_or_group,
                item_id, qty_issued, qty_returned, qty_used, return_status, coordinator_name
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, 'Issued', ?)
            """,
            (issue_date, lab_name, course_batch, faculty_or_group, item_id, qty_issued, coordinator_name),
        )
        conn.execute(
            "UPDATE items SET available_qty = ?, status = ? WHERE item_id = ?",
            (new_qty, new_status, item_id),
        )
        conn.commit()
        return jsonify({"issue_id": cur.lastrowid, "message": f"Issued {qty_issued} x {item['item_code']}."}), 201
    finally:
        conn.close()


@app.route("/api/issues/<int:issue_id>/return", methods=["POST"])
@login_required(api=True)
def return_issue(issue_id):
    data = request.get_json(silent=True) or {}
    qty_returned = parse_int(data.get("qty_returned"), 0)
    qty_used = parse_int(data.get("qty_used"), 0)
    force_damaged_missing = bool(data.get("damaged_or_missing"))

    if qty_returned < 0 or qty_used < 0:
        return jsonify({"error": "Quantities cannot be negative."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        issue = conn.execute("SELECT * FROM issue_register WHERE issue_id = ?", (issue_id,)).fetchone()
        if not issue:
            return jsonify({"error": "Issue record not found."}), 404
        item = conn.execute("SELECT * FROM items WHERE item_id = ?", (issue["item_id"],)).fetchone()
        if item["lab_name"] not in user["assigned_labs"] and issue["lab_name"] not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to this lab's issue record."}), 403
        if issue["return_status"] != "Issued":
            return jsonify({"error": "This issue record is already closed."}), 400
        if qty_returned + qty_used > issue["qty_issued"]:
            return jsonify({"error": f"Returned ({qty_returned}) + Used ({qty_used}) cannot exceed Issued ({issue['qty_issued']})."}), 400

        is_short = (qty_returned + qty_used) < issue["qty_issued"]
        return_status = "Damaged/Missing" if (force_damaged_missing or is_short) else "Returned"

        new_qty = item["available_qty"] + qty_returned
        new_status = item["status"]
        if item["is_dummy_or_asset"] and qty_returned > 0 and item["status"] == "In_Use":
            new_status = "Available"

        conn.execute(
            """
            UPDATE issue_register
            SET qty_returned = ?, qty_used = ?, return_status = ?
            WHERE issue_id = ?
            """,
            (qty_returned, qty_used, return_status, issue_id),
        )
        conn.execute(
            "UPDATE items SET available_qty = ?, status = ? WHERE item_id = ?",
            (new_qty, new_status, item["item_id"]),
        )
        conn.commit()
        return jsonify({"message": f"Closed issue #{issue_id} as {return_status}.", "return_status": return_status})
    finally:
        conn.close()


# ==================== DAMAGE & BI-ANNUAL AUDIT (MAY / NOVEMBER) ====================


def query_damage_audit(conn, allowed_labs, from_date="", to_date="", log_type="", audit_cycle="", q=""):
    if not allowed_labs:
        return []
    placeholders = ",".join("?" for _ in allowed_labs)
    sql = f"""
        SELECT d.*, i.item_code, i.item_name, i.lab_name, i.status AS item_status, i.is_dummy_or_asset
        FROM damage_audit d
        JOIN items i ON i.item_id = d.item_id
        WHERE i.lab_name IN ({placeholders})
    """
    params = list(allowed_labs)
    if from_date:
        sql += " AND d.log_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND d.log_date <= ?"
        params.append(to_date)
    if log_type:
        sql += " AND d.log_type = ?"
        params.append(log_type)
    if audit_cycle:
        sql += " AND d.audit_cycle = ?"
        params.append(audit_cycle)
    if q:
        like = f"%{q.strip()}%"
        sql += " AND (UPPER(i.item_code) LIKE UPPER(?) OR LOWER(i.item_name) LIKE LOWER(?) OR LOWER(d.remarks) LIKE LOWER(?) OR LOWER(d.logged_by) LIKE LOWER(?))"
        params.extend([like, like, like, like])
    sql += " ORDER BY d.log_date DESC, d.log_id DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


@app.route("/api/damage_audit", methods=["GET"])
@login_required(api=True)
def list_damage_audit():
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    lab = request.args.get("lab", "").strip()
    log_type = request.args.get("log_type", "").strip()
    audit_cycle = request.args.get("audit_cycle", "").strip()
    q = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        return jsonify({
            "logs": query_damage_audit(conn, allowed_labs, from_date, to_date, log_type, audit_cycle, q)
        })
    finally:
        conn.close()


@app.route("/api/damage_audit", methods=["POST"])
@login_required(api=True)
def create_damage_audit():
    data = request.get_json(silent=True) or {}
    log_date = (data.get("log_date") or today_iso()).strip()
    log_type = (data.get("log_type") or "").strip()
    item_id = parse_int(data.get("item_id"), 0)
    qty_affected = parse_int(data.get("qty_affected"), 0)
    cost = parse_float(data.get("cost"), 0.0)
    remarks = (data.get("remarks") or "").strip()
    logged_by = (data.get("logged_by") or "").strip()
    audit_cycle = (data.get("audit_cycle") or "").strip() if log_type == "Audit_Check" else ""
    restore_qty_on_repair = bool(data.get("restore_qty_on_repair", True))

    if log_type not in LOG_TYPES:
        return jsonify({"error": "Invalid Log Type."}), 400
    if item_id <= 0 or qty_affected < 0 or cost < 0 or not logged_by:
        return jsonify({"error": "Item, valid Qty Affected, Cost (>=0), and Logged By are required."}), 400
    if log_type in ("Damage", "Condemn", "Repair") and qty_affected <= 0:
        return jsonify({"error": "Qty Affected must be greater than 0."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        item = conn.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()
        if not item:
            return jsonify({"error": "Item not found."}), 404
        if item["lab_name"] not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to this item's lab."}), 403

        new_qty = item["available_qty"]
        new_status = item["status"]

        if log_type in ("Damage", "Condemn"):
            if item["available_qty"] >= qty_affected:
                new_qty = item["available_qty"] - qty_affected
            elif log_type == "Condemn" and item["status"] == "Damaged" and item["available_qty"] == 0:
                new_qty = 0
            else:
                return jsonify({
                    "error": f"Qty affected ({qty_affected}) exceeds available stock ({item['available_qty']}). Return issued units first if applicable."
                }), 400

            if new_qty == 0:
                new_status = "Damaged" if log_type == "Damage" else "Condemned"

        elif log_type == "Repair":
            new_status = "Available"
            if restore_qty_on_repair:
                new_qty = item["available_qty"] + qty_affected

        cur = conn.execute(
            """
            INSERT INTO damage_audit (log_date, log_type, item_id, qty_affected, cost, remarks, logged_by, audit_cycle)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (log_date, log_type, item_id, qty_affected, cost, remarks, logged_by, audit_cycle),
        )
        conn.execute(
            "UPDATE items SET available_qty = ?, status = ? WHERE item_id = ?",
            (new_qty, new_status, item_id),
        )
        conn.commit()
        return jsonify({"log_id": cur.lastrowid, "message": f"Logged {log_type} for {item['item_code']}."}), 201
    finally:
        conn.close()


@app.route("/api/audit_schedule", methods=["GET"])
@login_required(api=True)
def get_audit_schedule():
    today = date.today()
    year = parse_int(request.args.get("year"), today.year)
    may_cycle = f"{year}-05"
    nov_cycle = f"{year}-11"

    conn = get_connection()
    try:
        user = get_current_user(conn)
        labs = user["assigned_labs"]
        schedule = []
        pending_current = 0

        for lab in labs:
            item_count = conn.execute(
                "SELECT COUNT(*) FROM items WHERE lab_name = ?", (lab,)
            ).fetchone()[0]

            def cycle_info(cycle_str, target_month):
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt, MAX(d.log_date) AS last_date, MAX(d.logged_by) AS auditor
                    FROM damage_audit d
                    JOIN items i ON i.item_id = d.item_id
                    WHERE i.lab_name = ? AND d.log_type = 'Audit_Check' AND d.audit_cycle = ?
                    """,
                    (lab, cycle_str),
                ).fetchone()
                cnt = row["cnt"] or 0
                if cnt > 0:
                    st = "Completed"
                elif year < today.year or (year == today.year and today.month > target_month):
                    st = "Overdue"
                elif year == today.year and today.month == target_month:
                    st = "Due Now"
                else:
                    st = "Upcoming"
                return {
                    "cycle": cycle_str,
                    "status": st,
                    "entries": cnt,
                    "last_date": row["last_date"],
                    "auditor": row["auditor"],
                }

            may_info = cycle_info(may_cycle, 5)
            nov_info = cycle_info(nov_cycle, 11)
            if may_info["status"] in ("Due Now", "Overdue"):
                pending_current += 1
            if nov_info["status"] in ("Due Now", "Overdue"):
                pending_current += 1

            schedule.append({
                "lab_name": lab,
                "item_count": item_count,
                "may": may_info,
                "november": nov_info,
            })

        return jsonify({
            "year": year,
            "may_cycle": may_cycle,
            "nov_cycle": nov_cycle,
            "pending_current": pending_current,
            "schedule": schedule,
        })
    finally:
        conn.close()


@app.route("/api/audit_schedule/complete_lab", methods=["POST"])
@login_required(api=True)
def complete_lab_audit():
    data = request.get_json(silent=True) or {}
    lab_name = (data.get("lab_name") or "").strip()
    audit_cycle = (data.get("audit_cycle") or "").strip()
    remarks = (data.get("remarks") or "").strip()
    logged_by = (data.get("logged_by") or "").strip()

    if not lab_name or not audit_cycle:
        return jsonify({"error": "Lab name and Audit Cycle (May/November) are required."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        if lab_name not in user["assigned_labs"]:
            return jsonify({"error": "Access denied to selected lab."}), 403
        auditor = logged_by or user["full_name"]
        items = conn.execute(
            "SELECT item_id, available_qty FROM items WHERE lab_name = ?", (lab_name,)
        ).fetchall()
        if not items:
            return jsonify({"error": f"No items found in {lab_name} to audit."}), 400

        note = remarks or f"Bi-annual physical audit ({audit_cycle}) verified for {lab_name}"
        today_str = today_iso()
        for it in items:
            conn.execute(
                """
                INSERT INTO damage_audit (log_date, log_type, item_id, qty_affected, cost, remarks, logged_by, audit_cycle)
                VALUES (?, 'Audit_Check', ?, ?, 0, ?, ?, ?)
                """,
                (today_str, it["item_id"], it["available_qty"], note, auditor, audit_cycle),
            )
        conn.commit()
        return jsonify({"message": f"Completed {audit_cycle} audit for {lab_name} ({len(items)} items verified)."}), 201
    finally:
        conn.close()


# ==================== CONSOLIDATED QTY-ONLY & CUSTOMIZABLE REPORTS ====================


def query_consolidated_qty(conn, allowed_labs, status="", q=""):
    if not allowed_labs:
        return []
    placeholders = ",".join("?" for _ in allowed_labs)
    sql = f"""
        SELECT i.item_name, i.available_qty, i.lab_name, i.item_code
        FROM items i
        WHERE i.lab_name IN ({placeholders})
    """
    params = list(allowed_labs)
    if status:
        sql += " AND i.status = ?"
        params.append(status)
    if q:
        like = f"%{q.strip()}%"
        sql += " AND (LOWER(i.item_name) LIKE LOWER(?) OR UPPER(i.item_code) LIKE UPPER(?))"
        params.extend([like, like])
    rows = conn.execute(sql, params).fetchall()

    grouped = {}
    for r in rows:
        key = (r["item_name"] or "").strip().lower()
        if key not in grouped:
            grouped[key] = {
                "item_name": r["item_name"].strip(),
                "total_qty": 0,
                "record_count": 0,
                "labs_set": set(),
                "codes_list": [],
            }
        g = grouped[key]
        g["total_qty"] += int(r["available_qty"] or 0)
        g["record_count"] += 1
        g["labs_set"].add(r["lab_name"])
        g["codes_list"].append(r["item_code"])

    result = []
    for g in sorted(grouped.values(), key=lambda x: x["item_name"].lower()):
        result.append({
            "item_name": g["item_name"],
            "total_qty": g["total_qty"],
            "record_count": g["record_count"],
            "labs": ", ".join(sorted(g["labs_set"])),
            "item_codes": ", ".join(g["codes_list"]),
        })
    return result


@app.route("/api/reports/consolidated_qty", methods=["GET"])
@login_required(api=True)
def api_consolidated_qty():
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        rows = query_consolidated_qty(conn, allowed_labs, status=status, q=q)
        return jsonify({"rows": rows})
    finally:
        conn.close()


@app.route("/api/reports/presets", methods=["GET"])
@login_required(api=True)
def list_report_presets():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM report_presets ORDER BY preset_name ASC").fetchall()
        presets = []
        for r in rows:
            d = dict(r)
            try:
                d["columns"] = json.loads(d["columns_json"])
            except Exception:
                d["columns"] = []
            presets.append(d)
        return jsonify({"presets": presets})
    finally:
        conn.close()


@app.route("/api/reports/presets", methods=["POST"])
@login_required(api=True)
def save_report_preset():
    data = request.get_json(silent=True) or {}
    preset_name = (data.get("preset_name") or "").strip()
    report_type = (data.get("report_type") or "").strip()
    columns = data.get("columns") or []
    if not preset_name or not report_type or not columns:
        return jsonify({"error": "Preset Name, Report Type, and at least 1 Column are required."}), 400

    conn = get_connection()
    try:
        user = get_current_user(conn)
        conn.execute(
            """
            INSERT INTO report_presets (preset_name, report_type, columns_json, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(preset_name) DO UPDATE SET
                report_type = excluded.report_type,
                columns_json = excluded.columns_json
            """,
            (preset_name, report_type, json.dumps(columns), user["full_name"], today_iso()),
        )
        conn.commit()
        return jsonify({"message": f"Saved custom report preset '{preset_name}'."}), 201
    finally:
        conn.close()


@app.route("/api/reports/presets/<int:preset_id>", methods=["DELETE"])
@login_required(api=True)
def delete_report_preset(preset_id):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM report_presets WHERE preset_id = ?", (preset_id,))
        conn.commit()
        return jsonify({"message": "Preset deleted."})
    finally:
        conn.close()


# ==================== CSV / EXCEL EXPORT ENDPOINTS ====================


@app.route("/api/export/stock.csv")
@login_required(api=True)
def export_stock_csv():
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    alert_only = request.args.get("alert_only", "0") == "1"

    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        sql, params = build_items_query(allowed_labs, status=status, q=q)
        items = [enrich_item_row(r) for r in conn.execute(sql, params).fetchall()]
        if alert_only:
            items = [it for it in items if it["alert_level"] != "none"]

        headers = [
            "Item ID", "Item Code", "Item Name", "Lab", "Type",
            "Available Qty", "Min Qty", "Status", "Nearest Expiry",
            "Alert Flag", "Notes",
        ]
        rows = [
            [
                it["item_id"], it["item_code"], it["item_name"], it["lab_name"],
                it["type_label"], it["available_qty"], it["min_qty"], it["status"],
                it["nearest_expiry"] or "-", it["alert_flag"], it["notes"],
            ]
            for it in items
        ]
        return csv_response(f"stock_alert_report_{today_iso()}.csv", headers, rows)
    finally:
        conn.close()


@app.route("/api/export/issues.csv")
@login_required(api=True)
def export_issues_csv():
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()

    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        issues = query_issues(conn, allowed_labs, from_date, to_date, status, q)
        headers = [
            "Issue ID", "Issue Date", "Lab", "Course/Batch", "Faculty/Group",
            "Item Code", "Item Name", "Qty Issued", "Qty Returned", "Qty Used",
            "Return Status", "Coordinator",
        ]
        rows = [
            [
                r["issue_id"], r["issue_date"], r["lab_name"], r["course_batch"],
                r["faculty_or_group"], r["item_code"], r["item_name"],
                r["qty_issued"], r["qty_returned"], r["qty_used"],
                r["return_status"], r["coordinator_name"],
            ]
            for r in issues
        ]
        return csv_response(f"issue_return_register_{today_iso()}.csv", headers, rows)
    finally:
        conn.close()


@app.route("/api/export/damage.csv")
@login_required(api=True)
def export_damage_csv():
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    lab = request.args.get("lab", "").strip()
    log_type = request.args.get("log_type", "").strip()
    audit_cycle = request.args.get("audit_cycle", "").strip()
    q = request.args.get("q", "").strip()

    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403
        logs = query_damage_audit(conn, allowed_labs, from_date, to_date, log_type, audit_cycle, q)
        headers = [
            "Log ID", "Date", "Log Type", "Audit Cycle", "Lab", "Item Code", "Item Name",
            "Qty Affected", "Cost", "Remarks", "Logged By",
        ]
        rows = [
            [
                d["log_id"], d["log_date"], d["log_type"], d.get("audit_cycle") or "-",
                d["lab_name"], d["item_code"], d["item_name"], d["qty_affected"],
                f"{d['cost']:.2f}", d["remarks"], d["logged_by"],
            ]
            for d in logs
        ]
        return csv_response(f"damage_maintenance_log_{today_iso()}.csv", headers, rows)
    finally:
        conn.close()


@app.route("/api/export/custom.csv")
@login_required(api=True)
def export_custom_csv():
    report_type = request.args.get("report_type", "consolidated_qty").strip()
    cols_raw = request.args.get("columns", "").strip()
    cols = [c.strip() for c in cols_raw.split(",") if c.strip()]
    lab = request.args.get("lab", "").strip()
    status = request.args.get("status", "").strip()
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    audit_cycle = request.args.get("audit_cycle", "").strip()
    q = request.args.get("q", "").strip()

    COLUMN_LABELS = {
        "item_code": "Item Code",
        "item_name": "Equipment / Item Name",
        "total_qty": "Total Qty",
        "record_count": "Entries Clubbed",
        "labs": "Labs",
        "item_codes": "Codes",
        "lab_name": "Lab",
        "type_label": "Type",
        "available_qty": "Available Qty",
        "min_qty": "Min Qty",
        "status": "Status",
        "nearest_expiry": "Nearest Expiry",
        "alert_flag": "Alert Flag",
        "notes": "Notes",
        "issue_date": "Issue Date",
        "course_batch": "Course / Batch",
        "faculty_or_group": "Faculty / Group",
        "qty_issued": "Qty Issued",
        "qty_returned": "Qty Returned",
        "qty_used": "Qty Used",
        "return_status": "Return Status",
        "coordinator_name": "Coordinator",
        "log_date": "Log Date",
        "log_type": "Log Type",
        "audit_cycle": "Audit Cycle",
        "qty_affected": "Qty Affected",
        "cost": "Cost",
        "remarks": "Remarks",
        "logged_by": "Logged By",
    }

    conn = get_connection()
    try:
        user = get_current_user(conn)
        allowed_labs, ok = enforce_lab_access(user, lab)
        if not ok:
            return jsonify({"error": "Access denied to selected lab."}), 403

        if report_type == "consolidated_qty":
            if not cols:
                cols = ["item_name", "total_qty"]
            data_rows = query_consolidated_qty(conn, allowed_labs, status=status, q=q)
        elif report_type == "stock":
            if not cols:
                cols = ["item_code", "item_name", "lab_name", "available_qty", "min_qty", "status", "alert_flag"]
            sql, params = build_items_query(allowed_labs, status=status, q=q)
            data_rows = [enrich_item_row(r) for r in conn.execute(sql, params).fetchall()]
        elif report_type == "issues":
            if not cols:
                cols = ["issue_date", "lab_name", "course_batch", "item_code", "item_name", "qty_issued", "qty_returned", "return_status", "coordinator_name"]
            data_rows = query_issues(conn, allowed_labs, from_date, to_date, status, q)
        elif report_type == "damage_audit":
            if not cols:
                cols = ["log_date", "log_type", "audit_cycle", "lab_name", "item_code", "item_name", "qty_affected", "cost", "remarks", "logged_by"]
            data_rows = query_damage_audit(conn, allowed_labs, from_date, to_date, status, audit_cycle, q)
        else:
            return jsonify({"error": "Unsupported report type for CSV export."}), 400

        headers = [COLUMN_LABELS.get(c, c) for c in cols]
        rows = [[r.get(c, "") if r.get(c, "") is not None else "" for c in cols] for r in data_rows]
        return csv_response(f"{report_type}_report_{today_iso()}.csv", headers, rows)
    finally:
        conn.close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
