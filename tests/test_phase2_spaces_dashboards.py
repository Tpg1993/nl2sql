import os
import sys
import tempfile
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.spaces import GenieSpaceManager
from backend.dashboards import DashboardManager
from backend.app import app, agent


class TestPhase2SpacesAndDashboards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_genie_spaces_crud_and_scoping(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = GenieSpaceManager(db_path=os.path.join(tmpdir, "spaces.db"))
            spaces = mgr.list_spaces()
            self.assertGreaterEqual(len(spaces), 3)
            self.assertTrue(any(s["id"] == "clinical_ops" for s in spaces))

            mgr.create_space("custom_fin", "Finance", "Billing only", ["encounters", "departments"])
            self.assertEqual(mgr.get_space("custom_fin")["allowed_tables"], ["encounters", "departments"])
            self.assertTrue(mgr.delete_space("custom_fin"))
            self.assertFalse(mgr.delete_space("default"))

        resp = self.client.get("/api/spaces", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(len(resp.json()["spaces"]), 3)

        # Verify space_id scoping on /api/query
        q_resp = self.client.post(
            "/api/query",
            json={"question": "Show active medications", "space_id": "pharmacy_safety", "skip_clarification": True},
            headers=self.headers,
        )
        self.assertEqual(q_resp.status_code, 200)
        for tbl in q_resp.json().get("retrieved_tables", []):
            self.assertIn(tbl, ["patients", "medications", "allergies", "encounters"])

    def test_lakeview_dashboards_crud_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dm = DashboardManager(db_path=os.path.join(tmpdir, "dash.db"))
            dashes = dm.list_dashboards()
            self.assertGreaterEqual(len(dashes), 1)
            d = dm.create_dashboard("Test Ops Board", "Daily KPIs")
            w = dm.add_widget(d["id"], "Patient Count", "SELECT COUNT(*) FROM patients", "Count patients", "kpi")
            ref = dm.refresh_dashboard(d["id"], agent.engine)
            self.assertEqual(ref["refreshed_count"], 1)
            self.assertEqual(ref["widgets"][0]["last_result"][0][0], 1000)
            self.assertTrue(dm.delete_widget(d["id"], w["id"]))

        dash_resp = self.client.get("/api/dashboards", headers=self.headers)
        self.assertEqual(dash_resp.status_code, 200)
        self.assertGreaterEqual(len(dash_resp.json()["dashboards"]), 1)


if __name__ == "__main__":
    unittest.main()
