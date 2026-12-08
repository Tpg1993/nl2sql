import os
import sys
import time
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.connectors import ConnectorRegistry
from backend.federated_engine import FederatedComputeEngine
from backend.worker import DistributedTaskQueue
from backend.app import app


class TestPhase3FederationAndConnectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_connector_registry_and_api(self):
        reg = ConnectorRegistry()
        self.assertIn("snowflake", reg.get_supported_types())
        self.assertIn("postgresql", reg.get_supported_types())
        self.assertIn("bigquery", reg.get_supported_types())

        entry = reg.register("warehouse_pg", "postgresql", "postgresql://user:pass@localhost:5432/ehr")
        self.assertEqual(entry["dialect"], "postgres")

        resp = self.client.get("/api/config/connectors", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("federated_compute_engine", data)
        self.assertGreaterEqual(len(data["connectors"]), 2)

        post_resp = self.client.post(
            "/api/config/connectors",
            json={"name": "test_sf", "conn_type": "snowflake", "uri": "snowflake://acct/db"},
            headers=self.headers,
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertEqual(post_resp.json()["dialect"], "snowflake")

    def test_federated_compute_engine_relational_join(self):
        engine = FederatedComputeEngine()
        tables = {
            "patients": (["patient_id", "full_name"], [(1, "Alice"), (2, "Bob")]),
            "encounters": (["encounter_id", "patient_id", "charges"], [(10, 1, 200), (11, 1, 300), (12, 2, 150)]),
        }
        rows = engine.execute_relational_join(
            tables,
            "SELECT p.full_name, COUNT(e.encounter_id) AS cnt FROM patients p JOIN encounters e ON p.patient_id = e.patient_id GROUP BY p.full_name ORDER BY cnt DESC",
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "Alice")
        self.assertEqual(int(rows[0][1]), 2)

    def test_distributed_task_queue_and_job_api(self):
        q = DistributedTaskQueue(max_workers=2)
        job = q.submit("sample_job", lambda x: x * 2, 21)
        for _ in range(20):
            cur = q.get_job(job["job_id"])
            if cur["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(q.get_job(job["job_id"])["status"], "completed")
        self.assertEqual(q.get_job(job["job_id"])["result"], 42)


if __name__ == "__main__":
    unittest.main()
