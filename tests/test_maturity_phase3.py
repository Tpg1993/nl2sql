import os
import sys
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app, model_gateway


class TestMaturityPhase3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_health_and_readiness_probes(self):
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")

        r = self.client.get("/api/ready")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["db_ok"])
        self.assertTrue(r.json()["audit_ok"])

    def test_tenant_daily_token_quota_enforcement(self):
        model_gateway.record_usage("default", "mock", 500)
        os.environ["TENANT_DAILY_TOKEN_QUOTA"] = "100"
        try:
            q_resp = self.client.post(
                "/api/query",
                json={"question": "Show patients", "skip_clarification": True},
                headers=self.headers,
            )
            self.assertEqual(q_resp.status_code, 429)
            self.assertIn("quota exceeded", q_resp.json()["detail"].lower())
        finally:
            os.environ.pop("TENANT_DAILY_TOKEN_QUOTA", None)

    def test_docker_packaging_files(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        self.assertTrue(os.path.exists(os.path.join(root, "Dockerfile")))
        self.assertTrue(os.path.exists(os.path.join(root, "docker-compose.yml")))
        self.assertTrue(os.path.exists(os.path.join(root, ".dockerignore")))


if __name__ == "__main__":
    unittest.main()
