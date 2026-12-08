import os
import re
import sqlite3
import yaml
import sqlglot
from sqlglot import exp
from typing import Dict, Any, List, Optional


class SemanticDiscoveryEngine:
    """Enterprise Semantic Intelligence Engine (Databricks Unity Catalog / Genie Insights parity).

    Mines query execution logs (audit_ledger.db) and analyst feedback (query_feedback in cache.db)
    using SQLGlot AST parsing to automatically discover:
    - Candidate Metrics (recurring aggregate SQL expressions)
    - Candidate Few-Shot Examples (positively rated or high-frequency queries)
    - Candidate Ontology Synonyms (co-occurring prompt terms and SQL tables)
    """

    def __init__(
        self,
        yaml_path: Optional[str] = None,
        audit_db_path: Optional[str] = None,
        feedback_db_path: Optional[str] = None,
    ) -> None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.yaml_path = yaml_path or os.path.join(base_dir, "semantic_layer.yaml")
        self.audit_db_path = audit_db_path or os.path.join(base_dir, "audit_ledger.db")
        self.feedback_db_path = feedback_db_path or os.path.join(base_dir, "cache.db")

    def _load_yaml(self) -> Dict[str, Any]:
        if os.path.exists(self.yaml_path):
            with open(self.yaml_path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}

    def _fetch_audit_queries(self, limit: int = 200) -> List[Dict[str, Any]]:
        if not os.path.exists(self.audit_db_path):
            return []
        try:
            conn = sqlite3.connect(self.audit_db_path)
            rows = conn.execute(
                "SELECT prompt, sql_query FROM audit_ledger ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            conn.close()
            return [{"prompt": r[0] or "", "sql": r[1] or ""} for r in rows if r[1]]
        except Exception:
            return []

    def _fetch_positive_feedback(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not os.path.exists(self.feedback_db_path):
            return []
        try:
            conn = sqlite3.connect(self.feedback_db_path)
            rows = conn.execute(
                "SELECT question, sql_query, rating FROM query_feedback WHERE rating >= 1 ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            conn.close()
            return [{"question": r[0] or "", "sql": r[1] or "", "rating": int(r[2])} for r in rows if r[1]]
        except Exception:
            return []

    @staticmethod
    def _extract_aggregate_signature(sql_query: str) -> Optional[Dict[str, Any]]:
        """Parses SQL with SQLGlot to detect aggregate queries suitable as Semantic Metrics."""
        try:
            parsed = sqlglot.parse_one(sql_query, read="sqlite")
        except Exception:
            return None

        aggs = list(parsed.find_all(exp.AggFunc))
        if not aggs:
            return None

        tables = sorted({t.name.lower() for t in parsed.find_all(exp.Table) if t.name})
        if not tables:
            return None

        agg_names = [a.sql().upper() for a in aggs]
        # Build a clean suggested metric formula
        clean_sql = " ".join(sql_query.strip().rstrip(";").split())
        clean_sql = re.sub(r"\s+LIMIT\s+\d+\s*$", "", clean_sql, flags=re.IGNORECASE)

        primary_agg = aggs[0]
        agg_type = primary_agg.key.upper()
        primary_table = tables[0]
        suggested_name = f"{agg_type.title()} {primary_table.title()}"
        if "total_charges" in clean_sql.lower():
            suggested_name = f"{agg_type.title()} Charges ({primary_table.title()})"
        elif "bmi" in clean_sql.lower():
            suggested_name = f"{agg_type.title()} BMI"
        elif "sbp" in clean_sql.lower():
            suggested_name = f"{agg_type.title()} Systolic BP"

        return {
            "suggested_name": suggested_name,
            "formula": clean_sql,
            "tables": tables,
            "aggregates": agg_names,
        }

    def discover(self) -> Dict[str, Any]:
        """Scans audit logs and feedback to propose Metrics, Few-Shots, and Synonyms."""
        config = self._load_yaml()
        existing_metrics = {
            " ".join(str(v.get("formula", "")).lower().split())
            for v in config.get("metrics", {}).values()
        }
        existing_metric_names = {k.lower() for k in config.get("metrics", {}).keys()}
        existing_few_shots = {
            str(ex.get("question", "")).strip().lower()
            for ex in config.get("few_shot_examples", [])
        }
        existing_synonyms = config.get("ontology", {}).get("synonyms", {})
        all_known_syns = {
            str(s).lower()
            for syn_list in existing_synonyms.values()
            for s in syn_list
        }

        audit_rows = self._fetch_audit_queries()
        feedback_rows = self._fetch_positive_feedback()

        metric_counts: Dict[str, Dict[str, Any]] = {}
        few_shot_candidates: List[Dict[str, Any]] = []
        seen_fs = set(existing_few_shots)

        # Combine feedback (higher weight) and audit logs
        combined = [
            {"prompt": r["question"], "sql": r["sql"], "source": "query_feedback", "rating": r["rating"]}
            for r in feedback_rows
        ] + [
            {"prompt": r["prompt"], "sql": r["sql"], "source": "audit_ledger", "rating": 0}
            for r in audit_rows
        ]

        table_term_freq: Dict[str, Dict[str, int]] = {}
        entities = config.get("entities", {})
        table_to_entity = {
            v.get("table_name", "").lower(): k
            for k, v in entities.items()
            if v.get("table_name")
        }

        for row in combined:
            sql_q = row["sql"].strip()
            prompt = row["prompt"].strip()
            if not sql_q or "SELECT" not in sql_q.upper():
                continue

            # 1. Candidate Metric discovery
            sig = self._extract_aggregate_signature(sql_q)
            if sig:
                norm_formula = " ".join(sig["formula"].lower().split())
                if norm_formula not in existing_metrics and sig["suggested_name"].lower() not in existing_metric_names:
                    entry = metric_counts.setdefault(norm_formula, {
                        "name": sig["suggested_name"],
                        "description": f"Auto-discovered from {row['source']}: '{prompt[:80]}'",
                        "formula": sig["formula"],
                        "tables": sig["tables"],
                        "frequency": 0,
                        "source": row["source"],
                    })
                    entry["frequency"] += 1

            # 2. Candidate Few-Shot discovery (from positive feedback or repeated valid queries)
            q_key = prompt.lower()
            if prompt and q_key not in seen_fs and row["source"] == "query_feedback":
                seen_fs.add(q_key)
                few_shot_candidates.append({
                    "question": prompt,
                    "sql": sql_q,
                    "rating": row["rating"],
                    "source": "query_feedback",
                })

            # 3. Candidate Synonym discovery
            if prompt:
                try:
                    parsed = sqlglot.parse_one(sql_q, read="sqlite")
                    tbls = [t.name.lower() for t in parsed.find_all(exp.Table) if t.name]
                    words = re.findall(r"\b[a-z]{4,}\b", prompt.lower())
                    stop = {"show", "list", "find", "what", "with", "from", "where", "total", "count", "average", "patients", "patient"}
                    for tbl in tbls:
                        ent_name = table_to_entity.get(tbl)
                        if not ent_name:
                            continue
                        for w in words:
                            if w not in stop and w != tbl and w not in all_known_syns:
                                table_term_freq.setdefault(ent_name, {})
                                table_term_freq[ent_name][w] = table_term_freq[ent_name].get(w, 0) + 1
                except Exception:
                    pass

        candidate_metrics = sorted(metric_counts.values(), key=lambda x: x["frequency"], reverse=True)[:10]

        candidate_synonyms = []
        for ent_name, freq_map in table_term_freq.items():
            for term, cnt in sorted(freq_map.items(), key=lambda x: x[1], reverse=True):
                if cnt >= 2:
                    candidate_synonyms.append({
                        "target": ent_name,
                        "synonym": term,
                        "frequency": cnt,
                        "reason": f"Appeared {cnt} times in queries targeting {ent_name}",
                    })

        return {
            "candidate_metrics": candidate_metrics,
            "candidate_few_shots": few_shot_candidates[:10],
            "candidate_synonyms": candidate_synonyms[:10],
            "scanned_audit_count": len(audit_rows),
            "scanned_feedback_count": len(feedback_rows),
        }

    def promote_candidate(self, candidate_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Promotes an approved candidate metric, few-shot example, or synonym into semantic_layer.yaml."""
        config = self._load_yaml()

        if candidate_type == "metric":
            name = str(payload.get("name", "")).strip()
            formula = str(payload.get("formula", "")).strip()
            desc = str(payload.get("description", "Auto-discovered metric")).strip()
            if not name or not formula:
                raise ValueError("Metric name and formula are required.")
            config.setdefault("metrics", {})[name] = {
                "description": desc,
                "formula": formula,
            }
        elif candidate_type == "few_shot":
            question = str(payload.get("question", "")).strip()
            sql = str(payload.get("sql", "")).strip()
            if not question or not sql:
                raise ValueError("Few-shot question and sql are required.")
            config.setdefault("few_shot_examples", []).append({
                "question": question,
                "sql": sql,
            })
        elif candidate_type == "synonym":
            target = str(payload.get("target", "")).strip()
            synonym = str(payload.get("synonym", "")).strip()
            if not target or not synonym:
                raise ValueError("Synonym target and synonym are required.")
            syns = config.setdefault("ontology", {}).setdefault("synonyms", {})
            target_list = syns.setdefault(target, [])
            if synonym not in target_list:
                target_list.append(synonym)
        else:
            raise ValueError(f"Unsupported candidate_type: {candidate_type}")

        with open(self.yaml_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(config, f, sort_keys=False, allow_unicode=True)

        return {"success": True, "promoted_type": candidate_type}
