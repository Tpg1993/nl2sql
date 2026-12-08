import os
import sys
import jwt
import unittest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.sql_governance import SQLGovernanceRewriter
from backend.auth import map_oidc_groups_to_role, validate_oidc_token
from backend.app import app, agent


class TestPhase1UCGovernance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_sql_ast_abac_pushdown(self):
        orig_policies = agent.semantic_layer.security_policies
        agent.semantic_layer.security_policies = {
            "roles": {
                "admin": {"clearance": "unrestricted"},
                "doctor": {
                    "abac_policies": [
                        {
                            "entity_context": "Encounter",
                            "attribute_match": {"user_attribute": "department_id", "db_column": "department_id"},
                        }
                    ]
                },
            }
        }
        try:
            # Doctor aggregate query on encounters should receive WHERE encounters.department_id = 2
            rewritten, applied = SQLGovernanceRewriter.rewrite_for_abac(
                "SELECT COUNT(*) FROM encounters",
                {"role": "doctor", "attributes": {"department_id": 2}},
                agent.semantic_layer,
            )
            self.assertEqual(len(applied), 1)
            self.assertIn("department_id = 2", rewritten)

            # Admin should remain unrestricted
            admin_sql, admin_applied = SQLGovernanceRewriter.rewrite_for_abac(
                "SELECT COUNT(*) FROM encounters",
                {"role": "admin", "attributes": {}},
                agent.semantic_layer,
            )
            self.assertEqual(admin_applied, [])
            self.assertEqual(admin_sql, "SELECT COUNT(*) FROM encounters")
        finally:
            agent.semantic_layer.security_policies = orig_policies

    def test_oidc_token_validation_and_sso_config(self):
        self.assertEqual(map_oidc_groups_to_role(["ehr-admins"]), "admin")
        self.assertEqual(map_oidc_groups_to_role(["clinicians"]), "doctor")
        self.assertEqual(map_oidc_groups_to_role(["guests"]), "researcher")

        os.environ["OIDC_ISSUER"] = "https://idp.example.com"
        os.environ["OIDC_AUDIENCE"] = "nl2sql-api"
        os.environ["OIDC_SHARED_SECRET"] = "test_oidc_hs256_secret_key_1234567890"
        try:
            oidc_jwt = jwt.encode(
                {
                    "sub": "oidc_user_1",
                    "preferred_username": "dr_jane",
                    "groups": ["ehr-doctors"],
                    "department_id": 3,
                    "iss": "https://idp.example.com",
                    "aud": "nl2sql-api",
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
                },
                "test_oidc_hs256_secret_key_1234567890",
                algorithm="HS256",
            )
            user_ctx = validate_oidc_token(oidc_jwt)
            self.assertEqual(user_ctx["username"], "dr_jane")
            self.assertEqual(user_ctx["role"], "doctor")
            self.assertEqual(user_ctx["attributes"]["department_id"], 3)

            sso_resp = self.client.get("/api/auth/sso-config")
            self.assertEqual(sso_resp.status_code, 200)
            self.assertTrue(sso_resp.json()["oidc_enabled"])
        finally:
            os.environ.pop("OIDC_ISSUER", None)
            os.environ.pop("OIDC_AUDIENCE", None)
            os.environ.pop("OIDC_SHARED_SECRET", None)

    def test_catalog_lineage_graph_endpoint(self):
        resp = self.client.get("/api/config/lineage-graph", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreater(data["stats"]["tables"], 0)
        self.assertGreater(data["stats"]["metrics"], 0)
        self.assertGreater(data["stats"]["edges"], 0)
        patient_node = next(n for n in data["nodes"] if n["id"] == "table:patients")
        self.assertIn("PHI", patient_node["tags"])
        self.assertIn("PII", patient_node["tags"])


if __name__ == "__main__":
    unittest.main()
