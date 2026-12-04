import os
import sys
import unittest
from sqlalchemy import create_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.ontology import OntologyLayer
from backend.metadata_rag import MetadataRAG


class TestOntologyAndValueIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
        cls.yaml_path = os.path.join(base_dir, "semantic_layer.yaml")
        cls.db_path = os.path.join(base_dir, "ehr_data.db")
        cls.engine = create_engine(f"sqlite:///{cls.db_path}")
        cls.ontology = OntologyLayer(cls.yaml_path)
        cls.rag = MetadataRAG(cls.engine, cls.yaml_path)

    def test_concept_is_a_hierarchy(self):
        hierarchy = self.ontology.get_concept_hierarchy("EmergencyEncounter")
        self.assertEqual(hierarchy, ["EmergencyEncounter", "Encounter"])
        self.assertEqual(self.ontology.get_concept_table("EmergencyEncounter"), "encounters")

    def test_synonym_and_axiom_resolution(self):
        res = self.ontology.resolve_concepts("Show doctors treating patients with high blood pressure")
        syn_targets = [s["target"] for s in res["matched_synonyms"]]
        axiom_names = [a["name"] for a in res["matched_axioms"]]
        self.assertIn("Provider", syn_targets)
        self.assertIn("High_Blood_Pressure", axiom_names)
        self.assertIn("providers", res["resolved_tables"])
        self.assertIn("vitals", res["resolved_tables"])

    def test_value_mapping_and_prompt_context(self):
        ctx = self.ontology.get_ontology_context("Find ER visit with unpaid balance")
        self.assertIn("EmergencyEncounter", ctx)
        self.assertIn("encounters.encounter_type = 'Emergency'", ctx)
        self.assertIn("encounters.payment_status != 'Paid'", ctx)

    def test_value_index_grounding_and_pii_exclusion(self):
        stats = self.rag.get_value_index_stats()
        self.assertGreater(stats["distinct_values"], 0)
        self.assertIn("departments", stats["indexed_tables"])

        # Ensure PII columns like full_name / email are not indexed
        for entries in self.rag.value_index.values():
            for e in entries:
                self.assertNotIn(e["column"], {"full_name", "email", "phone", "dob", "mrn"})

        matches = self.rag.match_values("List providers in Cardiology")
        self.assertTrue(any(m["value"].lower() == "cardiology" for m in matches))

    def test_ontology_boosted_table_retrieval(self):
        tables = self.rag.retrieve_tables("Show ER visits with unpaid balance", top_k=3)
        self.assertIn("encounters", tables)


if __name__ == "__main__":
    unittest.main()
