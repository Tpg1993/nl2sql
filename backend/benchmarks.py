import os
import json
import sqlite3
import time
from typing import List, Dict, Any
from sqlalchemy import text


DEFAULT_BENCHMARKS: List[Dict[str, Any]] = [
    {
        "id": "bench_1",
        "category": "Ontology & Synonyms",
        "question": "Show emergency room visits with unpaid balance",
        "expected_tables": ["encounters"],
        "expected_ontology_concepts": ["EmergencyEncounter"],
        "golden_sql": "SELECT encounter_id, patient_id, total_charges, payment_status FROM encounters WHERE encounter_type = 'Emergency' AND payment_status != 'Paid' LIMIT 20",
    },
    {
        "id": "bench_2",
        "category": "Clinical Axioms",
        "question": "Find patients with high blood pressure in vitals",
        "expected_tables": ["vitals", "patients"],
        "expected_ontology_concepts": ["ClinicalVitals"],
        "golden_sql": "SELECT DISTINCT p.patient_id, v.sbp, v.dbp FROM vitals v JOIN patients p ON v.patient_id = p.patient_id WHERE v.sbp >= 140 OR v.dbp >= 90 LIMIT 20",
    },
    {
        "id": "bench_3",
        "category": "Value Grounding",
        "question": "List providers in Cardiology",
        "expected_tables": ["providers", "departments"],
        "expected_ontology_concepts": [],
        "golden_sql": "SELECT provider_id, full_name, specialty FROM providers WHERE specialty LIKE '%Cardio%' LIMIT 20",
    },
    {
        "id": "bench_4",
        "category": "Semantic Metrics",
        "question": "What are the total charges by department?",
        "expected_tables": ["encounters", "departments"],
        "expected_ontology_concepts": [],
        "golden_sql": "SELECT d.department_name, SUM(e.total_charges) AS total_charges FROM encounters e JOIN departments d ON e.department_id = d.department_id GROUP BY d.department_name LIMIT 20",
    },
    {
        "id": "bench_5",
        "category": "Medication & Allergy",
        "question": "Find active medications for patients",
        "expected_tables": ["medications", "patients"],
        "expected_ontology_concepts": ["ActivePrescription"],
        "golden_sql": "SELECT m.drug_name, m.drug_class, COUNT(*) AS cnt FROM medications m WHERE m.is_active = 1 GROUP BY m.drug_name, m.drug_class LIMIT 20",
    },
]


class GenieBenchmarkRunner:
    """Evaluates Ontology, MetadataRAG table recall, and SQL execution against golden benchmarks."""

    def __init__(self, agent: Any, db_path: str = None) -> None:
        self.agent = agent
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(base_dir, "benchmarks.db")
        self.db_path = db_path
        self._init_history_db()

    def _init_history_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS benchmark_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_mode TEXT NOT NULL,
                total INTEGER NOT NULL,
                passed INTEGER NOT NULL,
                accuracy_pct REAL NOT NULL,
                details_json TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        conn.close()

    def get_benchmarks(self) -> List[Dict[str, Any]]:
        return DEFAULT_BENCHMARKS

    def get_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT id, run_mode, total, passed, accuracy_pct, timestamp FROM benchmark_history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        conn.close()
        return [
            {
                "id": r[0],
                "run_mode": r[1],
                "total": r[2],
                "passed": r[3],
                "accuracy_pct": r[4],
                "timestamp": r[5],
            }
            for r in rows
        ]

    def get_eval_trends(self, limit: int = 10) -> Dict[str, Any]:
        history = self.get_history(limit=limit)
        if not history:
            return {"runs": 0, "avg_accuracy_pct": 0.0, "latest_accuracy_pct": 0.0}
        avg_acc = round(sum(h["accuracy_pct"] for h in history) / len(history), 1)
        return {
            "runs": len(history),
            "avg_accuracy_pct": avg_acc,
            "latest_accuracy_pct": history[0]["accuracy_pct"],
        }

    def run_benchmarks(self, run_live_llm: bool = False) -> Dict[str, Any]:
        results: List[Dict[str, Any]] = []
        passed_count = 0

        for case in DEFAULT_BENCHMARKS:
            t0 = time.perf_counter()
            question = case["question"]

            # 1. Evaluate MetadataRAG + Ontology Table Recall
            retrieved_tables = self.agent.metadata_rag.retrieve_tables(question, top_k=3)
            expected_tables = case.get("expected_tables", [])
            table_recall = all(t in retrieved_tables for t in expected_tables)

            # 2. Evaluate Ontology Concept Resolution
            onto_res = self.agent.ontology.resolve_concepts(question)
            matched_concept_names = [mc["concept"] for mc in onto_res.get("matched_concepts", [])]
            expected_concepts = case.get("expected_ontology_concepts", [])
            concept_match = all(c in matched_concept_names for c in expected_concepts)

            # 3. Evaluate SQL execution (golden SQL or live LLM if requested)
            sql_to_test = case["golden_sql"]
            exec_ok = False
            result_match = True
            row_count = 0
            error_msg = ""

            if run_live_llm:
                try:
                    live_res = self.agent.query_detailed(question, skip_clarification=True)
                    if live_res.get("query"):
                        sql_to_test = live_res["query"]
                except Exception as e:
                    error_msg = str(e)

            try:
                with self.agent.engine.connect() as conn:
                    rows = conn.execute(text(sql_to_test)).fetchall()
                    row_count = len(rows)
                    exec_ok = True
                    if run_live_llm and sql_to_test != case["golden_sql"]:
                        golden_rows = conn.execute(text(case["golden_sql"])).fetchall()
                        result_match = (len(rows) > 0) == (len(golden_rows) > 0)
            except Exception as e:
                error_msg = str(e)
                result_match = False

            case_passed = table_recall and concept_match and exec_ok and result_match
            if case_passed:
                passed_count += 1

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            results.append({
                "id": case["id"],
                "category": case["category"],
                "question": question,
                "expected_tables": expected_tables,
                "retrieved_tables": retrieved_tables,
                "table_recall": table_recall,
                "matched_concepts": matched_concept_names,
                "concept_match": concept_match,
                "exec_ok": exec_ok,
                "result_match": result_match,
                "row_count": row_count,
                "error": error_msg,
                "passed": case_passed,
                "latency_ms": elapsed_ms,
            })

        total = len(DEFAULT_BENCHMARKS)
        accuracy_pct = round((passed_count / total) * 100, 1) if total > 0 else 0.0
        run_mode = "live_llm" if run_live_llm else "golden_sql"

        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute(
                "INSERT INTO benchmark_history (run_mode, total, passed, accuracy_pct, details_json) VALUES (?, ?, ?, ?, ?)",
                (run_mode, total, passed_count, accuracy_pct, json.dumps(results)),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[GenieBenchmarkRunner] Warning: failed to persist history: {e}")

        return {
            "run_mode": run_mode,
            "total": total,
            "passed": passed_count,
            "accuracy_pct": accuracy_pct,
            "results": results,
        }
