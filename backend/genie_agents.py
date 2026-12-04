import re
import json
from typing import Dict, Any, List, Optional


class GenieCapabilities:
    """Encapsulates Databricks AI/BI Genie-style agent capabilities:
    - Ambiguity detection & interactive clarification options
    - Plain-English assumption extraction ('How I interpreted this')
    - Proactive context-aware follow-up question suggestions
    - Multi-step analytical planning ('Deep Research' decomposition)
    """

    AMBIGUOUS_PATTERNS = [
        (
            r"^\s*(show|list|get|what are the)?\s*(top|best)\s+(departments?|units?)\s*\??\s*$",
            "How would you like to rank the departments?",
            [
                {"label": "By total charges", "refined_question": "Show top departments by total charges"},
                {"label": "By admission count", "refined_question": "Show top departments by admission count"},
                {"label": "By unique patients", "refined_question": "Show top departments by unique patient count"},
            ],
        ),
        (
            r"^\s*(show|list|get|what are the)?\s*(top|best)\s+(providers?|doctors?|physicians?)\s*\??\s*$",
            "What metric should be used to rank providers?",
            [
                {"label": "By total encounters", "refined_question": "Show top providers by total encounters"},
                {"label": "By years of experience", "refined_question": "Show top providers by years of experience"},
                {"label": "By total charges", "refined_question": "Show top providers by total charges"},
            ],
        ),
        (
            r"^\s*(show|list|get)?\s*recent\s+(encounters?|visits?|admissions?)\s*\??\s*$",
            "Which timeframe or encounter type would you like to inspect?",
            [
                {"label": "Latest 20 encounters", "refined_question": "Show the 20 most recent encounters ordered by admission_dt DESC"},
                {"label": "Recent emergency visits", "refined_question": "Show recent emergency encounters ordered by admission_dt DESC"},
                {"label": "Recent inpatient admissions", "refined_question": "Show recent inpatient encounters ordered by admission_dt DESC"},
            ],
        ),
    ]

    @classmethod
    def detect_ambiguity(cls, question: str) -> Dict[str, Any]:
        """Detects genuinely underspecified queries and returns clarification options."""
        q = (question or "").strip()
        for pattern, prompt_text, options in cls.AMBIGUOUS_PATTERNS:
            if re.match(pattern, q, re.IGNORECASE):
                return {
                    "needs_clarification": True,
                    "clarification_question": prompt_text,
                    "clarification_options": options,
                }
        return {
            "needs_clarification": False,
            "clarification_question": "",
            "clarification_options": [],
        }

    @staticmethod
    def extract_assumptions(
        question: str,
        sql_query: str,
        ontology_res: Optional[Dict[str, Any]] = None,
        value_matches: Optional[List[Dict[str, str]]] = None,
        semantic_layer: Any = None,
    ) -> List[str]:
        """Builds plain-English assumptions explaining how the agent interpreted the query."""
        assumptions: List[str] = []
        sql_upper = (sql_query or "").upper()

        if ontology_res:
            for mc in ontology_res.get("matched_concepts", []):
                assumptions.append(
                    f"Ontology concept '{mc['concept']}' mapped to table '{mc['table']}'"
                    + (f" ({mc['filter']})" if mc.get("filter") else "")
                )
            for ax in ontology_res.get("matched_axioms", []):
                assumptions.append(f"Applied clinical rule '{ax['name']}': {ax['sql_rule']}")
            for vf in ontology_res.get("matched_value_filters", []):
                assumptions.append(f"Value filter '{vf['label']}': {vf['condition']}")

        if value_matches:
            for vm in value_matches[:3]:
                assumptions.append(
                    f"Grounded value '{vm['value']}' to {vm['table']}.{vm['column']}"
                )

        if semantic_layer and hasattr(semantic_layer, "metrics"):
            q_lower = (question or "").lower()
            for metric_name in semantic_layer.metrics.keys():
                if metric_name.lower() in q_lower:
                    assumptions.append(f"Used semantic metric '{metric_name}'")

        if "LIMIT 100" in sql_upper:
            assumptions.append("Applied safety row limit (LIMIT 100)")
        elif "LIMIT " in sql_upper:
            m = re.search(r"LIMIT\s+(\d+)", sql_upper)
            if m:
                assumptions.append(f"Applied explicit row limit (LIMIT {m.group(1)})")

        if "IS_ACTIVE = 1" in sql_upper:
            assumptions.append("Restricted to active records (is_active = 1)")
        if "IS_CHRONIC = 1" in sql_upper:
            assumptions.append("Restricted to chronic conditions (is_chronic = 1)")

        # Deduplicate while preserving order
        seen = set()
        unique = []
        for a in assumptions:
            if a not in seen:
                seen.add(a)
                unique.append(a)
        return unique

    @staticmethod
    def generate_followups(
        question: str,
        sql_query: str,
        retrieved_tables: Optional[List[str]] = None,
    ) -> List[str]:
        """Generates 3 context-aware follow-up questions based on queried tables."""
        tables = {t.lower() for t in (retrieved_tables or [])}
        q_lower = (question or "").lower()
        suggestions: List[str] = []

        if "encounters" in tables or "departments" in tables:
            if "encounter_type" not in q_lower and "type" not in q_lower:
                suggestions.append("Break down these results by encounter type")
            if "payment" not in q_lower:
                suggestions.append("Show unpaid encounters and total outstanding charges")
            if "provider" not in q_lower:
                suggestions.append("Which providers handled the most encounters?")

        if "patients" in tables:
            if "gender" not in q_lower:
                suggestions.append("Break down patient counts by gender")
            if "chronic" not in q_lower:
                suggestions.append("Show chronic diagnoses for these patients")

        if "vitals" in tables:
            suggestions.append("Find patients with high blood pressure (sbp >= 140 or dbp >= 90)")
            suggestions.append("Compare average BMI across departments")

        if "medications" in tables or "allergies" in tables:
            suggestions.append("List active medications grouped by drug class")
            suggestions.append("Show patients with severe active allergies")

        if not suggestions:
            suggestions = [
                "Show total charges by department",
                "Count active medications by drug class",
                "Find patients with chronic diagnoses",
            ]

        return suggestions[:3]

    @staticmethod
    def plan_deep_research(question: str, llm: Any = None) -> List[Dict[str, str]]:
        """Decomposes a complex analytical question into 2-3 focused sub-questions."""
        if llm is not None:
            try:
                plan_prompt = (
                    "You are a clinical data analyst planner. Break the following analytical question into "
                    "2 to 3 focused, independent SQL-answerable sub-questions against an EHR database "
                    "(tables: patients, providers, departments, encounters, diagnoses, medications, allergies, vitals). "
                    "Return ONLY a JSON array of objects with keys 'title' and 'sub_question'.\n\n"
                    f"Question: {question}"
                )
                resp = llm.invoke(plan_prompt)
                raw = resp.content.strip()
                match = re.search(r"\[.*\]", raw, re.DOTALL)
                if match:
                    parsed = json.loads(match.group(0))
                    valid = [
                        {"title": str(item.get("title", f"Step {i+1}")), "sub_question": str(item["sub_question"])}
                        for i, item in enumerate(parsed)
                        if isinstance(item, dict) and item.get("sub_question")
                    ]
                    if len(valid) >= 2:
                        return valid[:3]
            except Exception as e:
                print(f"[GenieCapabilities] LLM deep research planning fallback: {e}")

        # Deterministic domain-aware decomposition fallback
        q_clean = (question or "").strip().rstrip("?")
        return [
            {
                "title": "Overall Summary",
                "sub_question": f"Provide overall totals and counts for: {q_clean}",
            },
            {
                "title": "Department Breakdown",
                "sub_question": f"Break down by department_name: {q_clean}",
            },
            {
                "title": "Encounter Type & Status",
                "sub_question": f"Break down by encounter_type and payment_status: {q_clean}",
            },
        ]
