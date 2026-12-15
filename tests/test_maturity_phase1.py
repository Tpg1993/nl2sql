import os
import sys
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from unittest.mock import MagicMock
from langchain_core.messages import AIMessage
from backend.app import app, agent, model_gateway


class TestMaturityPhase1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_live_query_records_model_gateway_telemetry(self):
        before = model_gateway.get_telemetry()["usage_by_tenant"].get("default", {}).get("requests", 0)
        orig_llm = agent.llm
        mock_llm = MagicMock()
        mock_llm.model_name = "mock-ehr-llm"
        mock_llm.invoke.side_effect = [
            AIMessage(content="SELECT COUNT(*) FROM patients;"),
            AIMessage(content="There are 1000 patients in the database."),
        ]
        agent.llm = mock_llm
        try:
            q_resp = self.client.post(
                "/api/query",
                json={"question": "How many total patients are registered?", "skip_clarification": True},
                headers=self.headers,
            )
            self.assertEqual(q_resp.status_code, 200)
            self.assertTrue(q_resp.json()["success"])
        finally:
            agent.llm = orig_llm

        gw_resp = self.client.get("/api/config/ai-gateway", headers=self.headers)
        self.assertEqual(gw_resp.status_code, 200)
        after = gw_resp.json()["usage_by_tenant"].get("default", {}).get("requests", 0)
        self.assertGreaterEqual(after, before + 1)


if __name__ == "__main__":
    unittest.main()
