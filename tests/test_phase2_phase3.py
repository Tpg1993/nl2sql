import os
import sys
import time
import tempfile
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app, agent
from backend.governance_daemon import KPIMonitorService
from backend.vector_store import PersistentVectorStore


class TestPhase2AndPhase3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_kpi_background_scheduler_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kpi = KPIMonitorService(db_path=os.path.join(tmpdir, "kpi_sched.db"))
            kpi.create_monitor("Patient Count", "Count patients", "SELECT COUNT(*) FROM patients", ">", 0)
            kpi.start_background(agent.engine, interval_seconds=60)
            time.sleep(0.3)
            status = kpi.get_scheduler_status()
            self.assertTrue(status["running"])
            self.assertEqual(status["monitor_count"], 1)
            kpi.stop()

    def test_vector_store_external_adapter_graceful_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vs_chroma = PersistentVectorStore(db_path=os.path.join(tmpdir, "vs_c.db"), backend="chroma")
            info_c = vs_chroma.get_backend_info()
            self.assertEqual(info_c["requested_backend"], "chroma")
            self.assertIn(info_c["active_backend"], {"chroma", "sqlite"})

            vs_qdrant = PersistentVectorStore(db_path=os.path.join(tmpdir, "vs_q.db"), backend="qdrant")
            info_q = vs_qdrant.get_backend_info()
            self.assertEqual(info_q["requested_backend"], "qdrant")
            self.assertIn(info_q["active_backend"], {"qdrant", "sqlite"})

    def test_scheduler_status_endpoint_and_ci_workflow(self):
        resp = self.client.get("/api/config/scheduler-status", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("audit_daemon", data)
        self.assertIn("kpi_scheduler", data)
        self.assertIn("vector_store", data)

        ci_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "ci.yml"))
        self.assertTrue(os.path.exists(ci_path))
        with open(ci_path, "r", encoding="utf-8") as f:
            ci_text = f.read()
        self.assertIn("GenieBenchmarkRunner", ci_text)
        self.assertIn("accuracy_pct", ci_text)


if __name__ == "__main__":
    unittest.main()
