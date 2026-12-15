import json
import os
import re
import sqlite3
import ssl
from datetime import date, timedelta
from urllib.parse import parse_qs, unquote, urlparse
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "nursing_lab_inventory.db")


def _load_dotenv():
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


_load_dotenv()

DEFAULT_LABS = [
    ("Foundation", "FND"),
    ("OBG/Pedia", "OBG"),
    ("Community", "COM"),
    ("Central Store", "STR"),
]
ITEM_STATUSES = ["Available", "In_Use", "Damaged", "Condemned"]
RETURN_STATUSES = ["Issued", "Returned", "Damaged/Missing"]
LOG_TYPES = ["Damage", "Repair", "Condemn", "Audit_Check"]

PK_MAP = {
    "labs": "lab_id",
    "users": "user_id",
    "items": "item_id",
    "stock_in": "stock_in_id",
    "issue_register": "issue_id",
    "damage_audit": "log_id",
    "report_presets": "preset_id",
}


def get_database_url():
    return (
        os.environ.get("DATABASE_URL")
        or os.environ.get("POSTGRES_URL")
        or os.environ.get("POSTGRES_PRISMA_URL")
        or ""
    ).strip()


def is_postgres():
    url = get_database_url().lower()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def _replace_qmarks_with_percent_s(sql: str) -> str:
    """Convert SQLite '?' placeholders to Postgres '%s' outside quoted strings."""
    out = []
    in_single = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < len(sql) and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class CompatRow(dict):
    """Dict row supporting both dict['key'] and tuple-like row[0] indexing."""

    def __init__(self, cols, values):
        super().__init__(zip(cols, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class CompatCursor:
    def __init__(self, raw_cursor, backend: str):
        self._cur = raw_cursor
        self.backend = backend
        self.lastrowid = getattr(raw_cursor, "lastrowid", None)
        self.rowcount = getattr(raw_cursor, "rowcount", -1)

    def _wrap_row(self, row):
        if row is None:
            return None
        if self.backend == "sqlite":
            return row
        cols = [d[0] for d in (self._cur.description or [])]
        return CompatRow(cols, row)

    def fetchone(self):
        return self._wrap_row(self._cur.fetchone())

    def fetchall(self):
        rows = self._cur.fetchall()
        if self.backend == "sqlite":
            return rows
        cols = [d[0] for d in (self._cur.description or [])]
        return [CompatRow(cols, r) for r in rows]


class CompatConnection:
    def __init__(self, raw_conn, backend: str):
        self._conn = raw_conn
        self.backend = backend

    def execute(self, sql: str, params=None):
        params = tuple(params) if params is not None else ()
        if self.backend == "sqlite":
            cur = self._conn.execute(sql, params)
            return CompatCursor(cur, "sqlite")

        pg_sql = _replace_qmarks_with_percent_s(sql).strip()
        returning_pk = None
        m = re.match(r"^INSERT\s+INTO\s+([a-zA-Z0-9_]+)\b", pg_sql, re.IGNORECASE)
        if m and "RETURNING" not in pg_sql.upper() and "ON CONFLICT" not in pg_sql.upper():
            pk = PK_MAP.get(m.group(1).lower())
            if pk:
                pg_sql = f"{pg_sql.rstrip(';')} RETURNING {pk}"
                returning_pk = pk

        cur = self._conn.cursor()
        cur.execute(pg_sql, params)
        wrapped = CompatCursor(cur, "postgres")
        wrapped.rowcount = cur.rowcount
        if returning_pk:
            row = cur.fetchone()
            wrapped.lastrowid = row[0] if row else None
        return wrapped

    def executemany(self, sql: str, seq_of_params):
        if self.backend == "sqlite":
            cur = self._conn.executemany(sql, seq_of_params)
            return CompatCursor(cur, "sqlite")
        pg_sql = _replace_qmarks_with_percent_s(sql)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, seq_of_params)
        return CompatCursor(cur, "postgres")

    def executescript(self, script: str):
        if self.backend == "sqlite":
            self._conn.executescript(script)
            return
        cur = self._conn.cursor()
        for stmt in script.split(";"):
            s = stmt.strip()
            if s:
                cur.execute(s)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def _connect_postgres(db_url: str):
    import pg8000.dbapi

    parsed = urlparse(db_url)
    qs = parse_qs(parsed.query)
    sslmode = (qs.get("sslmode", [""])[0] or "").lower()
    host = parsed.hostname or "localhost"
    use_ssl = sslmode in ("require", "verify-ca", "verify-full") or host not in ("localhost", "127.0.0.1")
    kwargs = {
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "host": host,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/") or "neondb",
    }
    if use_ssl:
        kwargs["ssl_context"] = ssl.create_default_context()
    raw = pg8000.dbapi.connect(**kwargs)
    return CompatConnection(raw, "postgres")


def get_connection():
    db_url = get_database_url()
    if db_url.lower().startswith(("postgres://", "postgresql://")):
        return _connect_postgres(db_url)

    os.makedirs(DATA_DIR, exist_ok=True)
    raw = sqlite3.connect(DB_PATH)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON;")
    return CompatConnection(raw, "sqlite")


def derive_lab_prefix(lab_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 ]+", " ", lab_name).upper().strip()
    words = [w for w in cleaned.split() if w]
    if not words:
        return "LAB"
    if len(words) == 1:
        return words[0][:3].ljust(3, "X")
    if len(words) == 2:
        return (words[0][:2] + words[1][:1]).ljust(3, "X")
    return "".join(w[0] for w in words[:3])


def _migrate_items_remove_lab_check(conn):
    if conn.backend != "sqlite":
        return
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='items'"
    ).fetchone()
    if not row or not row["sql"]:
        return
    if "CHECK(lab_name IN" not in row["sql"]:
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executescript(
        """
        CREATE TABLE items_new (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_code TEXT NOT NULL UNIQUE,
            item_name TEXT NOT NULL,
            lab_name TEXT NOT NULL,
            is_dummy_or_asset INTEGER NOT NULL DEFAULT 0,
            available_qty INTEGER NOT NULL DEFAULT 0,
            min_qty INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Available' CHECK(status IN ('Available', 'In_Use', 'Damaged', 'Condemned')),
            notes TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO items_new (item_id, item_code, item_name, lab_name, is_dummy_or_asset, available_qty, min_qty, status, notes)
        SELECT item_id, item_code, item_name, lab_name, is_dummy_or_asset, available_qty, min_qty, status, notes FROM items;
        DROP TABLE items;
        ALTER TABLE items_new RENAME TO items;
        CREATE INDEX IF NOT EXISTS idx_items_code ON items(item_code);
        CREATE INDEX IF NOT EXISTS idx_items_lab ON items(lab_name);
        """
    )
    conn.execute("PRAGMA foreign_keys = ON;")


def _ensure_damage_audit_columns(conn):
    if conn.backend == "sqlite":
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(damage_audit)").fetchall()}
        if "audit_cycle" not in cols:
            conn.execute("ALTER TABLE damage_audit ADD COLUMN audit_cycle TEXT NOT NULL DEFAULT ''")
    else:
        conn.execute("ALTER TABLE damage_audit ADD COLUMN IF NOT EXISTS audit_cycle TEXT NOT NULL DEFAULT ''")


def init_db():
    conn = get_connection()
    try:
        pk_type = "SERIAL PRIMARY KEY" if conn.backend == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        real_type = "DOUBLE PRECISION" if conn.backend == "postgres" else "REAL"

        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS labs (
                lab_id {pk_type},
                lab_name TEXT NOT NULL UNIQUE,
                lab_code_prefix TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id {pk_type},
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'tutor')),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tutor_labs (
                user_id INTEGER NOT NULL,
                lab_id INTEGER NOT NULL,
                PRIMARY KEY (user_id, lab_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                FOREIGN KEY (lab_id) REFERENCES labs(lab_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS items (
                item_id {pk_type},
                item_code TEXT NOT NULL UNIQUE,
                item_name TEXT NOT NULL,
                lab_name TEXT NOT NULL,
                is_dummy_or_asset INTEGER NOT NULL DEFAULT 0,
                available_qty INTEGER NOT NULL DEFAULT 0,
                min_qty INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Available' CHECK(status IN ('Available', 'In_Use', 'Damaged', 'Condemned')),
                notes TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS stock_in (
                stock_in_id {pk_type},
                item_id INTEGER NOT NULL,
                date_received TEXT NOT NULL,
                invoice_or_po TEXT NOT NULL DEFAULT '',
                qty_added INTEGER NOT NULL,
                expiry_date TEXT,
                entered_by TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items(item_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS issue_register (
                issue_id {pk_type},
                issue_date TEXT NOT NULL,
                lab_name TEXT NOT NULL,
                course_batch TEXT NOT NULL,
                faculty_or_group TEXT NOT NULL,
                item_id INTEGER NOT NULL,
                qty_issued INTEGER NOT NULL,
                qty_returned INTEGER NOT NULL DEFAULT 0,
                qty_used INTEGER NOT NULL DEFAULT 0,
                return_status TEXT NOT NULL DEFAULT 'Issued' CHECK(return_status IN ('Issued', 'Returned', 'Damaged/Missing')),
                coordinator_name TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items(item_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS damage_audit (
                log_id {pk_type},
                log_date TEXT NOT NULL,
                log_type TEXT NOT NULL CHECK(log_type IN ('Damage', 'Repair', 'Condemn', 'Audit_Check')),
                item_id INTEGER NOT NULL,
                qty_affected INTEGER NOT NULL,
                cost {real_type} NOT NULL DEFAULT 0,
                remarks TEXT NOT NULL DEFAULT '',
                logged_by TEXT NOT NULL,
                audit_cycle TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (item_id) REFERENCES items(item_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS report_presets (
                preset_id {pk_type},
                preset_name TEXT NOT NULL UNIQUE,
                report_type TEXT NOT NULL,
                columns_json TEXT NOT NULL,
                created_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_items_code ON items(item_code);
            CREATE INDEX IF NOT EXISTS idx_items_lab ON items(lab_name);
            CREATE INDEX IF NOT EXISTS idx_stock_in_item ON stock_in(item_id);
            CREATE INDEX IF NOT EXISTS idx_issue_status ON issue_register(return_status);
            CREATE INDEX IF NOT EXISTS idx_issue_date ON issue_register(issue_date);
            CREATE INDEX IF NOT EXISTS idx_damage_date ON damage_audit(log_date);
            """
        )
        _migrate_items_remove_lab_check(conn)
        _ensure_damage_audit_columns(conn)
        conn.commit()
    finally:
        conn.close()


def seed_db():
    """Seed labs, admin & sample tutors, sample items, logs, and default report presets."""
    conn = get_connection()
    try:
        today = date.today()
        today_str = today.isoformat()

        if conn.execute("SELECT COUNT(*) FROM labs").fetchone()[0] == 0:
            for lab_name, prefix in DEFAULT_LABS:
                conn.execute(
                    "INSERT INTO labs (lab_name, lab_code_prefix, created_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                    (lab_name, prefix, today_str),
                )

        existing_item_labs = conn.execute("SELECT DISTINCT lab_name FROM items").fetchall()
        for r in existing_item_labs:
            lname = r["lab_name"]
            conn.execute(
                "INSERT INTO labs (lab_name, lab_code_prefix, created_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                (lname, derive_lab_prefix(lname), today_str),
            )

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            lab_rows = conn.execute("SELECT lab_id, lab_name FROM labs").fetchall()
            lab_id_map = {r["lab_name"]: r["lab_id"] for r in lab_rows}

            seed_users = [
                ("admin", "admin123", "Lab Administrator", "admin", []),
                ("neha", "tutor123", "Neha Sharma", "tutor", ["Foundation"]),
                ("meera", "tutor123", "Meera Patel", "tutor", ["OBG/Pedia"]),
                ("kavita", "tutor123", "Dr. Kavita Rao", "tutor", ["Community"]),
                ("rakesh", "tutor123", "Rakesh Shah", "tutor", ["Central Store"]),
            ]
            for uname, pwd, fname, role, assigned_labs in seed_users:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (uname, generate_password_hash(pwd), fname, role, today_str),
                )
                uid = cur.lastrowid
                for lname in assigned_labs:
                    lid = lab_id_map.get(lname)
                    if lid:
                        conn.execute(
                            "INSERT INTO tutor_labs (user_id, lab_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
                            (uid, lid),
                        )

        if conn.execute("SELECT COUNT(*) FROM report_presets").fetchone()[0] == 0:
            default_presets = [
                (
                    "Equipment Qty-Only Summary",
                    "consolidated_qty",
                    json.dumps(["item_name", "total_qty"]),
                    "System",
                ),
                (
                    "Low Stock & Expiry Audit Sheet",
                    "stock",
                    json.dumps(["item_code", "item_name", "lab_name", "available_qty", "min_qty", "nearest_expiry", "alert_flag"]),
                    "System",
                ),
                (
                    "Daily Issuing Summary",
                    "issues",
                    json.dumps(["issue_date", "lab_name", "course_batch", "item_code", "item_name", "qty_issued", "qty_returned", "return_status", "coordinator_name"]),
                    "System",
                ),
            ]
            for pname, rtype, cols, cby in default_presets:
                conn.execute(
                    """
                    INSERT INTO report_presets (preset_name, report_type, columns_json, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                    """,
                    (pname, rtype, cols, cby, today_str),
                )

        if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
            exp_soon = (today + timedelta(days=28)).isoformat()
            exp_later = (today + timedelta(days=240)).isoformat()
            exp_mid = (today + timedelta(days=45)).isoformat()
            yesterday = (today - timedelta(days=1)).isoformat()
            last_week = (today - timedelta(days=6)).isoformat()

            sample_items = [
                ("FND-001", "Adult CPR Manikin (Full Body)", "Foundation", 1, 3, 1, "Available", "Laerdal Resusci Anne with feedback"),
                ("FND-002", "IV Cannulation & Venipuncture Arm", "Foundation", 1, 2, 1, "Available", "Includes spare skin sleeve & veins"),
                ("OBG-001", "Birthing Simulator (Noelle)", "OBG/Pedia", 1, 0, 1, "In_Use", "Issued to OBG Practical Demonstration"),
                ("FND-003", "Artery Forceps (Stainless Steel 6\")", "Foundation", 1, 14, 5, "Available", "Autoclaved tray set"),
                ("STR-001", "Disposable Syringes 5ml (Box/Unit)", "Central Store", 0, 45, 50, "Available", "Low stock threshold: 50 units"),
                ("STR-002", "Sterile Surgical Gloves Size 7.0", "Central Store", 0, 80, 30, "Available", "Batch expiring within 60 days"),
                ("OBG-002", "Neonatal Resuscitation Manikin", "OBG/Pedia", 1, 0, 1, "Damaged", "Airway valve leak - sent for repair"),
                ("COM-001", "Digital Hemoglobinometer & Kit", "Community", 1, 4, 2, "Available", "Used for rural community health camp"),
                ("FND-004", "Foley Catheter 16Fr Sterile", "Foundation", 0, 18, 20, "Available", "Expiring batch alert + low stock"),
                ("COM-002", "Digital Sphygmomanometer", "Community", 1, 5, 2, "Available", "Calibrated every 6 months"),
                ("OBG-003", "Adult CPR Manikin (Full Body)", "OBG/Pedia", 1, 2, 1, "Available", "Pediatric/OBG ward resuscitation unit"),
            ]

            conn.executemany(
                """
                INSERT INTO items (item_code, item_name, lab_name, is_dummy_or_asset, available_qty, min_qty, status, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_items,
            )

            rows = conn.execute("SELECT item_id, item_code FROM items").fetchall()
            id_map = {r["item_code"]: r["item_id"] for r in rows}

            sample_stock_in = [
                (id_map["FND-001"], last_week, "PO-2026-041", 3, None, "Neha Sharma"),
                (id_map["STR-001"], last_week, "INV-8832", 100, exp_later, "Rakesh Shah"),
                (id_map["STR-002"], yesterday, "INV-8910", 80, exp_soon, "Rakesh Shah"),
                (id_map["FND-004"], last_week, "PO-2026-039", 25, exp_mid, "Neha Sharma"),
            ]
            conn.executemany(
                """
                INSERT INTO stock_in (item_id, date_received, invoice_or_po, qty_added, expiry_date, entered_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                sample_stock_in,
            )

            sample_issues = [
                (today_str, "OBG/Pedia", "B.Sc 3rd Yr", "Dr. Kavita Rao / Batch A", id_map["OBG-001"], 1, 0, 0, "Issued", "Meera Patel"),
                (today_str, "Central Store", "GNM 1st Yr", "Ms. Priya Nair / Group 2", id_map["STR-001"], 15, 0, 0, "Issued", "Rakesh Shah"),
                (yesterday, "Foundation", "B.Sc 1st Yr", "Mr. Suresh Joshi / Group 1", id_map["FND-003"], 6, 6, 0, "Returned", "Neha Sharma"),
            ]
            conn.executemany(
                """
                INSERT INTO issue_register (issue_date, lab_name, course_batch, faculty_or_group, item_id, qty_issued, qty_returned, qty_used, return_status, coordinator_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_issues,
            )

            may_cycle = f"{today.year}-05"
            nov_cycle = f"{today.year}-11"
            sample_damage_audit = [
                (yesterday, "Damage", id_map["OBG-002"], 1, 2400.0, "Airway valve leak during demo; vendor pickup scheduled", "Meera Patel", ""),
                (f"{today.year}-05-15", "Audit_Check", id_map["FND-001"], 3, 0.0, "May bi-annual physical verification matched register (3/3 intact)", "Neha Sharma", may_cycle),
                (f"{today.year}-11-18", "Audit_Check", id_map["COM-001"], 4, 0.0, "November bi-annual physical verification completed", "Dr. Kavita Rao", nov_cycle),
            ]
            conn.executemany(
                """
                INSERT INTO damage_audit (log_date, log_type, item_id, qty_affected, cost, remarks, logged_by, audit_cycle)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_damage_audit,
            )

        conn.commit()
    finally:
        conn.close()
