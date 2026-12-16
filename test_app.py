import os
import tempfile
import unittest
from datetime import date, timedelta

import db
import app as flask_app


class NursingLabInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.orig_db_path = db.DB_PATH
        self.orig_data_dir = db.DATA_DIR
        self.orig_db_url = os.environ.pop("DATABASE_URL", None)
        self.orig_pg_url = os.environ.pop("POSTGRES_URL", None)
        db.DATA_DIR = self.tmp_dir.name
        db.DB_PATH = os.path.join(self.tmp_dir.name, "test.db")
        db.init_db()
        db.seed_db()
        self.client = flask_app.app.test_client()

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.DATA_DIR = self.orig_data_dir
        if self.orig_db_url is not None:
            os.environ["DATABASE_URL"] = self.orig_db_url
        if self.orig_pg_url is not None:
            os.environ["POSTGRES_URL"] = self.orig_pg_url
        self.tmp_dir.cleanup()

    def login_as(self, username, password):
        res = self.client.post("/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200)
        return res.get_json()

    def test_auth_required_and_tutor_lab_scoping(self):
        # Unauthenticated API call returns 401
        self.assertEqual(self.client.get("/api/items").status_code, 401)
        # Unauthenticated root redirects to /login
        self.assertEqual(self.client.get("/").status_code, 302)

        # Login as Foundation tutor 'neha'
        self.login_as("neha", "tutor123")
        items = self.client.get("/api/items").get_json()["items"]
        self.assertTrue(len(items) > 0)
        self.assertTrue(all(it["lab_name"] == "Foundation" for it in items))

        # Tutor cannot access OBG/Pedia or Admin endpoints
        self.assertEqual(self.client.get("/api/items?lab=OBG/Pedia").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/tutors").status_code, 403)

        # Dashboard is also scoped strictly to Foundation
        dash = self.client.get("/api/dashboard")
        self.assertEqual(dash.status_code, 200)
        djson = dash.get_json()
        self.assertEqual([l["lab_name"] for l in djson["lab_breakdown"]], ["Foundation"])

    def test_admin_add_lab_and_tutor_assignment(self):
        self.login_as("admin", "admin123")

        # Add new lab via (+) endpoint
        lab_res = self.client.post("/api/labs", json={"lab_name": "Anatomy Lab", "lab_code_prefix": "ANA"})
        self.assertEqual(lab_res.status_code, 201)

        # Add tutor assigned to Anatomy Lab
        tut_res = self.client.post(
            "/api/admin/tutors",
            json={
                "full_name": "Ms. Sneha Mehta",
                "username": "sneha",
                "password": "pass123",
                "assigned_labs": ["Anatomy Lab"],
            },
        )
        self.assertEqual(tut_res.status_code, 201)

        # Add an item to Anatomy Lab with auto-generated code
        item_res = self.client.post(
            "/api/items",
            json={
                "item_name": "Human Skeleton Model",
                "lab_name": "Anatomy Lab",
                "is_dummy_or_asset": True,
                "available_qty": 2,
                "min_qty": 1,
            },
        )
        self.assertEqual(item_res.status_code, 201)
        self.assertEqual(item_res.get_json()["item_code"], "ANA-001")

        # Login as the new tutor and verify they see only Anatomy Lab items
        self.client.get("/logout")
        self.login_as("sneha", "pass123")
        items = self.client.get("/api/items").get_json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["item_code"], "ANA-001")
        self.assertEqual(items[0]["lab_name"], "Anatomy Lab")

    def test_auto_generated_item_code_sequence(self):
        self.login_as("admin", "admin123")
        nxt = self.client.get("/api/items/next_code?lab_name=Foundation").get_json()["item_code"]
        self.assertEqual(nxt, "FND-005")

    def test_consolidated_qty_only_report_and_custom_presets(self):
        self.login_as("admin", "admin123")
        res = self.client.get("/api/reports/consolidated_qty")
        self.assertEqual(res.status_code, 200)
        rows = res.get_json()["rows"]
        cpr = next(r for r in rows if "Adult CPR Manikin" in r["item_name"])
        # 3 in Foundation + 2 in OBG/Pedia = 5 clubbed into 1 line
        self.assertEqual(cpr["total_qty"], 5)
        self.assertEqual(cpr["record_count"], 2)

        # Save custom preset
        p_res = self.client.post(
            "/api/reports/presets",
            json={
                "preset_name": "Test Custom Preset",
                "report_type": "consolidated_qty",
                "columns": ["item_name", "total_qty"],
            },
        )
        self.assertEqual(p_res.status_code, 201)

        # Export custom CSV with selected columns
        csv_res = self.client.get("/api/export/custom.csv?report_type=consolidated_qty&columns=item_name,total_qty")
        self.assertEqual(csv_res.status_code, 200)
        text = csv_res.data.decode("utf-8-sig")
        self.assertIn("Equipment / Item Name,Total Qty", text)
        self.assertIn("Adult CPR Manikin (Full Body),5", text)

    def test_biannual_may_november_audit_schedule(self):
        self.login_as("admin", "admin123")
        yr = date.today().year
        sched = self.client.get(f"/api/audit_schedule?year={yr}").get_json()
        fnd = next(s for s in sched["schedule"] if s["lab_name"] == "Foundation")
        self.assertEqual(fnd["may"]["status"], "Completed")
        self.assertNotEqual(fnd["november"]["status"], "Completed")

        # Complete November audit for Foundation
        comp = self.client.post(
            "/api/audit_schedule/complete_lab",
            json={"lab_name": "Foundation", "audit_cycle": f"{yr}-11"},
        )
        self.assertEqual(comp.status_code, 201)
        sched2 = self.client.get(f"/api/audit_schedule?year={yr}").get_json()
        fnd2 = next(s for s in sched2["schedule"] if s["lab_name"] == "Foundation")
        self.assertEqual(fnd2["november"]["status"], "Completed")

    def test_core_workflows_stock_in_issue_return_damage(self):
        self.login_as("admin", "admin123")
        items = self.client.get("/api/items").get_json()["items"]
        syr = next(it for it in items if it["item_code"] == "STR-001")
        arm = next(it for it in items if it["item_code"] == "FND-002")

        # Stock In
        si = self.client.post(
            "/api/stock_in",
            json={"item_id": syr["item_id"], "qty_added": 25, "entered_by": "Admin"},
        )
        self.assertEqual(si.status_code, 201)

        # Issue dummy to 0 -> In_Use, then Return -> Available
        iss = self.client.post(
            "/api/issues",
            json={
                "lab_name": "Foundation",
                "course_batch": "B.Sc 1st Yr",
                "faculty_or_group": "Group A",
                "item_id": arm["item_id"],
                "qty_issued": arm["available_qty"],
                "coordinator_name": "Admin",
            },
        )
        self.assertEqual(iss.status_code, 201)
        iid = iss.get_json()["issue_id"]
        arm_mid = next(it for it in self.client.get("/api/items").get_json()["items"] if it["item_code"] == "FND-002")
        self.assertEqual(arm_mid["status"], "In_Use")

        ret = self.client.post(f"/api/issues/{iid}/return", json={"qty_returned": arm["available_qty"], "qty_used": 0})
        self.assertEqual(ret.status_code, 200)
        arm_end = next(it for it in self.client.get("/api/items").get_json()["items"] if it["item_code"] == "FND-002")
        self.assertEqual(arm_end["status"], "Available")

    def test_cloud_postgres_compat_and_vercel_entrypoint(self):
        # Verify placeholder conversion ignores '?' inside string literals
        sql = "SELECT * FROM items WHERE lab_name = ? AND notes != 'why?'"
        self.assertEqual(
            db._replace_qmarks_with_percent_s(sql),
            "SELECT * FROM items WHERE lab_name = %s AND notes != 'why?'",
        )
        # Verify Postgres & SQLite unique violation detection
        self.assertTrue(flask_app.is_unique_violation(Exception("UNIQUE constraint failed: items.item_code")))
        self.assertTrue(flask_app.is_unique_violation(Exception("duplicate key value violates unique constraint")))

        # Verify Vercel serverless WSGI entrypoint loads cleanly
        import api.index as vercel_entry
        self.assertIs(vercel_entry.app, flask_app.app)

    def test_delete_item_and_delete_lab(self):
        self.login_as("admin", "admin123")

        # Create a new lab and an item in it
        lab_res = self.client.post("/api/labs", json={"lab_name": "Temp Demo Lab", "lab_code_prefix": "TMP"})
        self.assertEqual(lab_res.status_code, 201)
        lab_id = lab_res.get_json()["lab"]["lab_id"]

        item_res = self.client.post(
            "/api/items",
            json={"item_name": "Temp Item", "lab_name": "Temp Demo Lab", "available_qty": 3, "min_qty": 1},
        )
        self.assertEqual(item_res.status_code, 201)
        item_id = item_res.get_json()["item_id"]

        # Deleting non-empty lab without force=1 returns 409
        del_lab_block = self.client.delete(f"/api/labs/{lab_id}")
        self.assertEqual(del_lab_block.status_code, 409)

        # Tutor cannot delete items in other labs or delete labs
        self.client.get("/logout")
        self.login_as("neha", "tutor123")
        self.assertEqual(self.client.delete(f"/api/items/{item_id}").status_code, 403)
        self.assertEqual(self.client.delete(f"/api/labs/{lab_id}").status_code, 403)

        # Admin deletes item then empty lab
        self.client.get("/logout")
        self.login_as("admin", "admin123")
        del_item = self.client.delete(f"/api/items/{item_id}")
        self.assertEqual(del_item.status_code, 200)
        del_lab_ok = self.client.delete(f"/api/labs/{lab_id}")
        self.assertEqual(del_lab_ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
