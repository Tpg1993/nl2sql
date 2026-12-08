import os
import sys
import shutil
import sqlite3
import tempfile
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.few_shot_library import FewShotLibrary
from backend.semantic_discovery import SemanticDiscoveryEngine
from backend.app import app


class TestSemanticIntelligence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_persistent_vector_few_shot_library(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            yaml_src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend", "semantic_layer.yaml"))
            temp_yaml = os.path.join(tmpdir, "semantic_layer.yaml")
            shutil.copy2(yaml_src, temp_yaml)
            vec_db = os.path.join(tmpdir, "vec.db")

            lib = FewShotLibrary(semantic_layer_path=temp_yaml, vector_db_path=vec_db)
            stats_before = lib.get_stats()
            self.assertGreater(stats_before["total_examples"], 0)
            self.assertGreater(stats_before["vector_store_count"], 0)

            lib.add_example("Show average BMI for all patients", "SELECT AVG(bmi) FROM vitals;")
            stats_after = lib.get_stats()
            self.assertEqual(stats_after["total_examples"], stats_before["total_examples"] + 1)
            self.assertEqual(stats_after["vector_store_count"], stats_before["vector_store_count"] + 1)

    def test_semantic_discovery_and_promotion(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            yaml_src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend", "semantic_layer.yaml"))
            temp_yaml = os.path.join(tmpdir, "semantic_layer.yaml")
            shutil.copy2(yaml_src, temp_yaml)

            audit_db = os.path.join(tmpdir, "audit.db")
            conn_a = sqlite3.connect(audit_db)
            conn_a.execute("CREATE TABLE audit_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT, sql_query TEXT)")
            conn_a.execute(
                "INSERT INTO audit_ledger (prompt, sql_query) VALUES (?, ?)",
                ("What is the average BMI of patients?", "SELECT AVG(bmi) FROM vitals LIMIT 100"),
            )
            conn_a.execute(
                "INSERT INTO audit_ledger (prompt, sql_query) VALUES (?, ?)",
                ("Show hospital stays for members", "SELECT encounter_id FROM encounters"),
            )
            conn_a.execute(
                "INSERT INTO audit_ledger (prompt, sql_query) VALUES (?, ?)",
                ("Count hospital stays for members", "SELECT COUNT(*) FROM encounters"),
            )
            conn_a.commit()
            conn_a.close()

            fb_db = os.path.join(tmpdir, "cache.db")
            conn_f = sqlite3.connect(fb_db)
            conn_f.execute("CREATE TABLE query_feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, sql_query TEXT, rating INTEGER)")
            conn_f.execute(
                "INSERT INTO query_feedback (question, sql_query, rating) VALUES (?, ?, ?)",
                ("Average systolic blood pressure", "SELECT AVG(sbp) FROM vitals", 1),
            )
            conn_f.commit()
            conn_f.close()

            engine = SemanticDiscoveryEngine(yaml_path=temp_yaml, audit_db_path=audit_db, feedback_db_path=fb_db)
            disc = engine.discover()

            self.assertGreaterEqual(len(disc["candidate_metrics"]), 1)
            self.assertGreaterEqual(len(disc["candidate_few_shots"]), 1)
            self.assertTrue(any(s["synonym"] == "hospital" for s in disc["candidate_synonyms"]))

            # Promote first candidate metric
            m0 = disc["candidate_metrics"][0]
            promo = engine.promote_candidate("metric", m0)
            self.assertTrue(promo["success"])

            # Re-discover: promoted metric should no longer appear as a candidate
            disc2 = engine.discover()
            self.assertFalse(any(m["name"] == m0["name"] for m in disc2["candidate_metrics"]))

    def test_discover_intelligence_endpoint(self):
        resp = self.client.get("/api/config/discover-intelligence", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("vector_library_stats", data)
        self.assertIn("candidate_metrics", data)
        self.assertIn("candidate_few_shots", data)
        self.assertIn("candidate_synonyms", data)


if __name__ == "__main__":
    unittest.main()
