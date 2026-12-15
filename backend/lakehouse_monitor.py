from typing import Dict, Any, List
from sqlalchemy import inspect, text


class LakehouseMonitor:
    """Databricks Lakehouse Monitoring-style Schema Drift & Data Quality Detector."""

    def __init__(self, engine: Any, semantic_layer: Any) -> None:
        self.engine = engine
        self.semantic_layer = semantic_layer

    def detect_schema_drift(self) -> Dict[str, Any]:
        """Diffs live database tables/columns against semantic_layer.yaml."""
        inspector = inspect(self.engine)
        live_tables = {t.lower(): t for t in inspector.get_table_names()}
        live_cols: Dict[str, set] = {}
        for t_lower, t_orig in live_tables.items():
            live_cols[t_lower] = {c["name"].lower() for c in inspector.get_columns(t_orig)}

        missing_tables: List[str] = []
        missing_columns: List[Dict[str, str]] = []
        mapped_tables = set()

        for ent_name, ent_val in (self.semantic_layer.entities or {}).items():
            tbl = (ent_val.get("table_name") or "").lower()
            if not tbl:
                continue
            mapped_tables.add(tbl)
            if tbl not in live_tables:
                missing_tables.append(tbl)
                continue

            for logical, phys in (ent_val.get("fields", {}) or {}).items():
                col_name = (phys.get("column_name") if isinstance(phys, dict) else phys) or ""
                if col_name and col_name.lower() not in live_cols[tbl]:
                    missing_columns.append({
                        "entity": ent_name,
                        "table": tbl,
                        "logical_field": logical,
                        "expected_column": col_name,
                    })

        unmapped_tables = sorted(t for t in live_tables.keys() if t not in mapped_tables)
        drift_detected = bool(missing_tables or missing_columns)
        webhook_sent = False
        if drift_detected:
            from .governance_daemon import dispatch_alert_webhook
            webhook_sent = dispatch_alert_webhook({
                "event": "lakehouse_schema_drift",
                "missing_tables": missing_tables,
                "missing_columns": missing_columns,
            })

        return {
            "drift_detected": drift_detected,
            "missing_tables": missing_tables,
            "missing_columns": missing_columns,
            "unmapped_tables": unmapped_tables,
            "checked_entities": len(self.semantic_layer.entities or {}),
            "webhook_dispatched": webhook_sent,
        }

    def check_data_quality(self, null_threshold_pct: float = 50.0) -> Dict[str, Any]:
        """Computes row counts and NULL-rate alerts across semantic layer tables."""
        inspector = inspect(self.engine)
        live_tables = {t.lower(): t for t in inspector.get_table_names()}
        profiles: List[Dict[str, Any]] = []
        alerts: List[Dict[str, Any]] = []

        with self.engine.connect() as conn:
            for ent_name, ent_val in (self.semantic_layer.entities or {}).items():
                tbl = (ent_val.get("table_name") or "").lower()
                if tbl not in live_tables:
                    continue
                orig_tbl = live_tables[tbl]
                row_count = int(conn.execute(text(f'SELECT COUNT(*) FROM "{orig_tbl}"')).scalar() or 0)
                pk = ent_val.get("primary_key")
                null_rate = 0.0
                if pk and row_count > 0:
                    null_cnt = int(
                        conn.execute(text(f'SELECT COUNT(*) FROM "{orig_tbl}" WHERE "{pk}" IS NULL')).scalar() or 0
                    )
                    null_rate = round((null_cnt / row_count) * 100.0, 2)

                status = "OK"
                if row_count == 0 or null_rate > null_threshold_pct:
                    status = "ALERT"
                    alerts.append({
                        "entity": ent_name,
                        "table": orig_tbl,
                        "row_count": row_count,
                        "pk_null_rate_pct": null_rate,
                    })

                profiles.append({
                    "entity": ent_name,
                    "table": orig_tbl,
                    "row_count": row_count,
                    "pk_null_rate_pct": null_rate,
                    "status": status,
                })

        return {
            "tables_profiled": len(profiles),
            "alert_count": len(alerts),
            "alerts": alerts,
            "profiles": profiles,
        }
