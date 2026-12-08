import os
import sys
import sqlite3
import tempfile
import unittest
from sqlalchemy import create_engine
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.lakehouse_monitor import LakehouseMonitor
from backend.app import app, agent


class TestPhase5LakehouseMonitoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_schema_drift_detection_and_simulated_drift(self):
        # 1. Live DB should have zero drift against semantic_layer.yaml
        mon = LakehouseMonitor(agent.engine, agent.semantic_layer)
        res = mon.detect_schema_drift()
        self.assertFalse(res["drift_detected"])
        self.assertEqual(res["missing_tables"], [])
        self.assertEqual(res["missing_columns"], [])

        # 2. Simulate schema drift (a table missing an expected column)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "drift.db")
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE patients (patient_id INTEGER PRIMARY KEY)")
            conn.commit()
            conn.close()

            drift_engine = create_engine(f"sqlite:///{db_path}")
            try:
                drift_mon = LakehouseMonitor(drift_engine, agent.semantic_layer)
                drift_res = drift_mon.detect_schema_drift()
                self.assertTrue(drift_res["drift_detected"])
                self.assertGreater(len(drift_res["missing_tables"]), 0)
                self.assertGreater(len(drift_res["missing_columns"]), 0)
            finally:
                drift_engine.dispose()

    def test_data_quality_and_monitoring_endpoints(self):
        drift_resp = self.client.get("/api/config/schema-drift", headers=self.headers)
        self.assertEqual(drift_resp.status_code, 200)
        self.assertFalse(drift_resp.json()["drift_detected"])

        qual_resp = self.client.get("/api/config/data-quality", headers=self.headers)
        self.assertEqual(qual_resp.status_code, 200)
        q_data = qual_resp.json()
        self.assertGreaterEqual(q_data["tables_profiled"], 8)
        self.assertEqual(q_data["alert_count"], 0)


if __name__ == "__main__":
    unittest.main()
