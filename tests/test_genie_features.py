import os
import sys
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.genie_agents import GenieCapabilities
from backend.benchmarks import GenieBenchmarkRunner
from backend.app import app, agent


class TestGenieFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_ambiguity_detection_and_clear_query(self):
        amb = GenieCapabilities.detect_ambiguity("top departments")
        self.assertTrue(amb["needs_clarification"])
        self.assertGreaterEqual(len(amb["clarification_options"]), 2)

        clear = GenieCapabilities.detect_ambiguity("Show top departments by total charges")
        self.assertFalse(clear["needs_clarification"])

    def test_assumptions_and_followups(self):
        assumptions = GenieCapabilities.extract_assumptions(
            question="Show ER visit total charges",
            sql_query="SELECT SUM(total_charges) FROM encounters WHERE encounter_type = 'Emergency' LIMIT 100",
            ontology_res={
                "matched_concepts": [{"concept": "EmergencyEncounter", "table": "encounters", "filter": "encounters.encounter_type = 'Emergency'"}],
                "matched_axioms": [],
                "matched_value_filters": [],
            },
            value_matches=[{"table": "encounters", "column": "encounter_type", "value": "Emergency"}],
        )
        self.assertTrue(any("EmergencyEncounter" in a for a in assumptions))
        self.assertTrue(any("LIMIT 100" in a for a in assumptions))

        followups = GenieCapabilities.generate_followups(
            "Show total charges by department",
            "SELECT d.department_name, SUM(e.total_charges) FROM encounters e JOIN departments d ON e.department_id = d.department_id",
            ["encounters", "departments"],
        )
        self.assertEqual(len(followups), 3)

    def test_deep_research_decomposition_fallback(self):
        steps = GenieCapabilities.plan_deep_research("Why did emergency charges spike?", llm=None)
        self.assertEqual(len(steps), 3)
        self.assertTrue(all("sub_question" in s for s in steps))

    def test_ontology_and_benchmark_endpoints(self):
        onto_resp = self.client.get("/api/config/ontology", headers=self.headers)
        self.assertEqual(onto_resp.status_code, 200)
        onto_data = onto_resp.json()
        self.assertGreater(onto_data["stats"]["concept_count"], 0)
        self.assertIn("value_index_stats", onto_data)

        bench_run = self.client.post("/api/config/benchmarks/run", headers=self.headers)
        self.assertEqual(bench_run.status_code, 200)
        bench_data = bench_run.json()
        self.assertGreaterEqual(bench_data["total"], 5)
        self.assertEqual(bench_data["passed"], bench_data["total"])
        self.assertEqual(bench_data["accuracy_pct"], 100.0)

    def test_api_clarification_flow(self):
        resp = self.client.post(
            "/api/query",
            json={"question": "top departments", "thread_id": "test_clarify_thread"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertTrue(data["needs_clarification"])
        self.assertGreaterEqual(len(data["clarification_options"]), 2)


if __name__ == "__main__":
    unittest.main()
