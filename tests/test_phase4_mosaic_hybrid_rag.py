import os
import sys
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.vector_store import PersistentVectorStore
from backend.llm_gateway import ModelGateway
from backend.benchmarks import GenieBenchmarkRunner
from backend.app import app, agent


class TestPhase4MosaicHybridRAG(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_reciprocal_rank_fusion_and_hybrid_rag(self):
        fused = PersistentVectorStore.reciprocal_rank_fusion(
            ["encounters", "patients", "vitals"],
            ["departments", "encounters", "providers"],
        )
        self.assertEqual(fused[0]["item"], "encounters")

        tables = agent.metadata_rag.retrieve_tables_hybrid("Show emergency room visits with charges", top_k=3)
        self.assertIn("encounters", tables)

    def test_model_gateway_failover_and_telemetry(self):
        gw = ModelGateway(provider_chain=["sarvam", "openai", "mock"])

        def fail_fn(_):
            raise RuntimeError("Simulated 429 rate limit")

        res = gw.invoke_with_failover(
            "SELECT 1",
            {"sarvam": fail_fn, "openai": fail_fn, "mock": lambda p: "SELECT COUNT(*) FROM patients"},
        )
        self.assertEqual(res["provider"], "mock")
        self.assertEqual(res["failovers"], 2)

        gw.record_usage("tenant_b", "mock", 250)
        tel = gw.get_telemetry()
        self.assertEqual(tel["failover_count"], 2)
        self.assertEqual(tel["usage_by_tenant"]["tenant_b"]["total_tokens"], 250)

        api_resp = self.client.get("/api/config/ai-gateway", headers=self.headers)
        self.assertEqual(api_resp.status_code, 200)
        self.assertIn("providers", api_resp.json())

    def test_benchmark_eval_trends(self):
        runner = GenieBenchmarkRunner(agent)
        runner.run_benchmarks(run_live_llm=False)
        trends = runner.get_eval_trends()
        self.assertGreaterEqual(trends["runs"], 1)
        self.assertEqual(trends["latest_accuracy_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
