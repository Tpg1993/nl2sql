import os
import sys
import shutil
import tempfile
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app, agent, apply_policy_masking
from backend.governance_daemon import AuditVerificationDaemon, KPIMonitorService
from backend.vector_store import PersistentVectorStore
from backend.audit_ledger import AuditLedger


class TestNextStages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_stage1_ontology_update_and_benchmark_history(self):
        yaml_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend", "semantic_layer.yaml"))
        backup_path = yaml_path + ".stage_test_bak"
        shutil.copy2(yaml_path, backup_path)
        try:
            onto_get = self.client.get("/api/config/ontology", headers=self.headers)
            self.assertEqual(onto_get.status_code, 200)
            data = onto_get.json()
            concepts_dict = {
                c["name"]: {
                    "is_a": c["is_a"],
                    "description": c["description"],
                    "keywords": c["keywords"],
                    "filter": c["filter"],
                }
                for c in data["concepts"]
            }
            post_resp = self.client.post(
                "/api/config/ontology",
                json={
                    "concepts": concepts_dict,
                    "synonyms": data["synonyms"],
                    "value_mappings": data["value_mappings"],
                    "axioms": data["axioms"],
                },
                headers=self.headers,
            )
            self.assertEqual(post_resp.status_code, 200)
            self.assertTrue(post_resp.json()["success"])

            run_resp = self.client.post(
                "/api/config/benchmarks/run",
                json={"run_live_llm": False},
                headers=self.headers,
            )
            self.assertEqual(run_resp.status_code, 200)
            self.assertGreaterEqual(len(run_resp.json().get("history", [])), 1)
        finally:
            shutil.copy2(backup_path, yaml_path)
            os.remove(backup_path)

    def test_stage2_salted_hashing_and_multi_attribute_abac(self):
        # Temporarily inject a test role policy on semantic_layer
        orig_policies = agent.semantic_layer.security_policies
        agent.semantic_layer.security_policies = {
            "roles": {
                "hashed_analyst": {
                    "masking_rules": {"pii_name": "hash_sha256"},
                    "abac_policies": [
                        {
                            "entity_context": "Encounter",
                            "attribute_matches": [
                                {"user_attribute": "department_id", "db_column": "department_id"},
                                {"user_attribute": "payment_status", "db_column": "payment_status"},
                            ],
                            "fallback_action": "redact",
                        }
                    ],
                }
            }
        }
        try:
            rows = [
                {"full_name": "Alice Smith", "department_id": 1, "payment_status": "Paid"},
                {"full_name": "Alice Smith", "department_id": 1, "payment_status": "Paid"},
            ]
            res = apply_policy_masking(
                rows,
                "SELECT p.full_name, e.department_id, e.payment_status FROM patients p JOIN encounters e ON p.patient_id = e.patient_id",
                {"role": "hashed_analyst", "attributes": {"department_id": 1, "payment_status": "Paid"}},
                agent,
            )
            self.assertTrue(res[0]["full_name"].startswith("HASH_"))
            # Deterministic hash for identical input
            self.assertEqual(res[0]["full_name"], res[1]["full_name"])
            self.assertNotEqual(res[0]["full_name"], "Alice Smith")
        finally:
            agent.semantic_layer.security_policies = orig_policies

    def test_stage3_audit_daemon_and_kpi_monitors(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_db = os.path.join(tmpdir, "test_ledger.db")
            ledger = AuditLedger(db_path=ledger_db)
            ledger.write_audit_log("admin", "admin", "SELECT 1", "SELECT 1", 10.0, [{"c": 1}])

            daemon = AuditVerificationDaemon(ledger)
            scan = daemon.scan_once()
            self.assertTrue(scan["verified"])
            self.assertFalse(scan["tamper_detected"])

            # API check for audit daemon
            status_resp = self.client.get("/api/config/audit-daemon/status", headers=self.headers)
            self.assertEqual(status_resp.status_code, 200)
            scan_resp = self.client.post("/api/config/audit-daemon/scan", headers=self.headers)
            self.assertEqual(scan_resp.status_code, 200)

            # KPI Monitor CRUD + evaluation
            kpi_db = os.path.join(tmpdir, "test_kpi.db")
            kpi = KPIMonitorService(db_path=kpi_db)
            created = kpi.create_monitor(
                name="Total Patients Check",
                question="Count patients",
                sql_query="SELECT COUNT(*) FROM patients",
                threshold_op=">",
                threshold_value=0,
            )
            self.assertIn("id", created)
            evals = kpi.evaluate_all(agent.engine)
            self.assertEqual(len(evals), 1)
            self.assertTrue(evals[0]["alert_triggered"])
            self.assertTrue(kpi.delete_monitor(created["id"]))

    def test_stage4_persistent_vector_store_and_sse_stream(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vs = PersistentVectorStore(db_path=os.path.join(tmpdir, "vs.db"))
            vs.upsert("few_shots", "fs_1", "count patients", [1.0, 0.0, 0.0], {"sql": "SELECT COUNT(*) FROM patients"})
            vs.upsert("few_shots", "fs_2", "total charges", [0.0, 1.0, 0.0], {"sql": "SELECT SUM(total_charges) FROM encounters"})
            self.assertEqual(vs.count("few_shots"), 2)
            cached_vec = vs.get_if_unchanged("few_shots", "fs_1", "count patients")
            self.assertEqual(cached_vec, [1.0, 0.0, 0.0])

            hits = vs.search("few_shots", [0.9, 0.1, 0.0], top_k=1)
            self.assertEqual(hits[0]["item_id"], "fs_1")

        # SSE stream endpoint test (using ambiguous query for fast deterministic completion)
        stream_resp = self.client.post(
            "/api/query/stream",
            json={"question": "top departments", "thread_id": "sse_test_thread"},
            headers=self.headers,
        )
        self.assertEqual(stream_resp.status_code, 200)
        body = stream_resp.text
        self.assertIn("event: stage", body)
        self.assertIn("event: complete", body)


if __name__ == "__main__":
    unittest.main()
