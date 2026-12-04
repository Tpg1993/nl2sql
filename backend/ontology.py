import os
import re
import yaml
from typing import Dict, Any, List, Set, Optional


class OntologyLayer:
    """Domain Ontology Layer built on top of semantic_layer.yaml.

    Provides:
    - Concept taxonomy with `is_a` inheritance (e.g., EmergencyEncounter -> Encounter)
    - Clinical & business synonym resolution
    - Value-level semantic mappings (e.g., 'ER visit' -> encounter_type = 'Emergency')
    - Reusable multi-hop/derived clinical axioms (e.g., High Blood Pressure, 30-day Readmission)
    - Focused ontology subgraph retrieval for NL2SQL prompt injection
    """

    def __init__(self, config_path: Optional[str] = None, config_data: Optional[Dict[str, Any]] = None) -> None:
        if config_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            config_path = os.path.join(base_dir, "semantic_layer.yaml")

        self.config_path = config_path
        if config_data is not None:
            self.config = config_data
        elif os.path.exists(self.config_path):
            with open(self.config_path, "r", encoding="utf-8") as f:
                self.config = yaml.safe_load(f) or {}
        else:
            self.config = {}

        self.entities: Dict[str, Any] = self.config.get("entities", {})
        self.relationships: List[Dict[str, Any]] = self.config.get("relationships", [])
        self.ontology: Dict[str, Any] = self.config.get("ontology", {})
        self.concepts: Dict[str, Any] = self.ontology.get("concepts", {})
        self.synonyms: Dict[str, List[str]] = self.ontology.get("synonyms", {})
        self.value_mappings: Dict[str, Any] = self.ontology.get("value_mappings", {})
        self.axioms: Dict[str, Any] = self.ontology.get("axioms", {})

    def get_concept_hierarchy(self, concept_name: str) -> List[str]:
        """Walks `is_a` parents from a concept up to its root entity."""
        chain: List[str] = []
        visited: Set[str] = set()
        current = concept_name
        while current and current not in visited:
            visited.add(current)
            chain.append(current)
            concept_def = self.concepts.get(current, {})
            parent = concept_def.get("is_a")
            if parent:
                current = parent
            else:
                break
        return chain

    def get_concept_table(self, concept_name: str) -> Optional[str]:
        """Resolves the physical table for a concept, walking `is_a` parents if needed."""
        for node in self.get_concept_hierarchy(concept_name):
            c_def = self.concepts.get(node, {})
            if c_def.get("table_name"):
                return c_def["table_name"]
            if node in self.entities:
                return self.entities[node].get("table_name")
        return None

    def resolve_concepts(self, question: str) -> Dict[str, Any]:
        """Matches user question against ontology concepts, synonyms, value mappings, and axioms."""
        q_lower = (question or "").lower()
        matched_concepts: List[Dict[str, Any]] = []
        matched_synonyms: List[Dict[str, str]] = []
        matched_value_filters: List[Dict[str, str]] = []
        matched_axioms: List[Dict[str, str]] = []
        resolved_tables: List[str] = []
        seen_tables: Set[str] = set()
        seen_concepts: Set[str] = set()

        def _add_table(tbl: Optional[str]) -> None:
            if tbl and tbl not in seen_tables:
                seen_tables.add(tbl)
                resolved_tables.append(tbl)

        def _add_concept(cname: str, reason: str) -> None:
            if cname in seen_concepts:
                return
            seen_concepts.add(cname)
            hierarchy = self.get_concept_hierarchy(cname)
            tbl = self.get_concept_table(cname)
            c_def = self.concepts.get(cname, {})
            matched_concepts.append({
                "concept": cname,
                "hierarchy": hierarchy,
                "table": tbl,
                "filter": c_def.get("filter"),
                "description": c_def.get("description", ""),
                "matched_via": reason,
            })
            _add_table(tbl)

        # 1. Direct concept name & concept keyword matching
        for cname, c_def in self.concepts.items():
            terms = [cname.lower(), re.sub(r"([a-z])([A-Z])", r"\1 \2", cname).lower()]
            terms.extend([str(k).lower() for k in c_def.get("keywords", [])])
            for term in terms:
                if term and re.search(r"\b" + re.escape(term) + r"\b", q_lower):
                    _add_concept(cname, f"keyword '{term}'")
                    break

        # 2. Synonym resolution
        for target, syn_list in self.synonyms.items():
            for syn in syn_list:
                syn_l = str(syn).lower()
                if syn_l and re.search(r"\b" + re.escape(syn_l) + r"\b", q_lower):
                    matched_synonyms.append({"synonym": syn, "target": target})
                    if target in self.concepts or target in self.entities:
                        _add_concept(target, f"synonym '{syn}'")
                    elif "." in target:
                        tbl_part = target.split(".")[0]
                        _add_table(tbl_part)
                    break

        # 3. Value-level semantic mappings
        for label, vm in self.value_mappings.items():
            triggers = [label.lower()] + [str(t).lower() for t in vm.get("triggers", [])]
            for trig in triggers:
                if trig and re.search(r"\b" + re.escape(trig) + r"\b", q_lower):
                    matched_value_filters.append({
                        "label": label,
                        "table": vm.get("table", ""),
                        "condition": vm.get("condition", ""),
                        "trigger": trig,
                    })
                    _add_table(vm.get("table"))
                    break

        # 4. Clinical / business axioms
        for axiom_name, ax in self.axioms.items():
            triggers = [axiom_name.lower().replace("_", " ")] + [str(t).lower() for t in ax.get("triggers", [])]
            for trig in triggers:
                if trig and re.search(r"\b" + re.escape(trig) + r"\b", q_lower):
                    matched_axioms.append({
                        "name": axiom_name,
                        "description": ax.get("description", ""),
                        "sql_rule": ax.get("sql_rule", ""),
                        "tables": ax.get("tables", []),
                    })
                    for tbl in ax.get("tables", []):
                        _add_table(tbl)
                    break

        return {
            "matched_concepts": matched_concepts,
            "matched_synonyms": matched_synonyms,
            "matched_value_filters": matched_value_filters,
            "matched_axioms": matched_axioms,
            "resolved_tables": resolved_tables,
        }

    def get_ontology_context(self, question: str) -> str:
        """Builds a focused ontology prompt block for the given user question."""
        res = self.resolve_concepts(question)
        if not any([
            res["matched_concepts"],
            res["matched_synonyms"],
            res["matched_value_filters"],
            res["matched_axioms"],
        ]):
            return ""

        lines = ["ONTOLOGY REASONING CONTEXT (Apply these domain concepts, filters, and rules):"]
        if res["matched_concepts"]:
            lines.append("1. Matched Domain Concepts & Inheritance:")
            for mc in res["matched_concepts"]:
                chain = " -> ".join(mc["hierarchy"])
                line = f"  - {mc['concept']} (is_a: {chain}, Table: '{mc['table']}')"
                if mc.get("filter"):
                    line += f" | Required Filter: {mc['filter']}"
                lines.append(line)

        if res["matched_synonyms"]:
            lines.append("2. Clinical/Business Synonym Resolutions:")
            for ms in res["matched_synonyms"]:
                lines.append(f"  - '{ms['synonym']}' refers to '{ms['target']}'")

        if res["matched_value_filters"]:
            lines.append("3. Value-Level Semantic Filters:")
            for vf in res["matched_value_filters"]:
                lines.append(f"  - {vf['label']} (Table '{vf['table']}'): {vf['condition']}")

        if res["matched_axioms"]:
            lines.append("4. Applicable Domain Axioms / Rules:")
            for ax in res["matched_axioms"]:
                lines.append(f"  - {ax['name']}: {ax['description']} -> SQL Rule: {ax['sql_rule']}")

        return "\n".join(lines) + "\n"

    def get_ontology_summary(self) -> Dict[str, Any]:
        """Returns structured ontology metadata for API/UI inspection."""
        concept_list = []
        for cname, c_def in self.concepts.items():
            concept_list.append({
                "name": cname,
                "is_a": c_def.get("is_a"),
                "hierarchy": self.get_concept_hierarchy(cname),
                "table": self.get_concept_table(cname),
                "filter": c_def.get("filter"),
                "description": c_def.get("description", ""),
                "keywords": c_def.get("keywords", []),
            })
        return {
            "concepts": concept_list,
            "synonyms": self.synonyms,
            "value_mappings": self.value_mappings,
            "axioms": self.axioms,
            "stats": {
                "concept_count": len(concept_list),
                "synonym_group_count": len(self.synonyms),
                "value_mapping_count": len(self.value_mappings),
                "axiom_count": len(self.axioms),
            },
        }
