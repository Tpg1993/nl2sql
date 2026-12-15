import os
import sqlite3
import threading
import time
import urllib.request
import json
from typing import Dict, Any, List, Optional
from sqlalchemy import text


def dispatch_alert_webhook(alert_payload: Dict[str, Any], webhook_url: Optional[str] = None) -> bool:
    """Dispatches a JSON alert payload to Slack/Teams/Webhook if configured."""
    url = webhook_url or os.environ.get("ALERT_WEBHOOK_URL") or os.environ.get("AUDIT_ALERT_WEBHOOK_URL", "")
    if not url:
        return False
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(alert_payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=3)
        return True
    except Exception as e:
        print(f"[AlertWebhook] Dispatch failed: {e}")
        return False


class AuditVerificationDaemon:
    """Periodic cryptographic hash-chain verifier for audit_ledger.db with tamper alerting."""

    def __init__(self, audit_ledger: Any, webhook_url: Optional[str] = None) -> None:
        self.audit_ledger = audit_ledger
        self.webhook_url = webhook_url or os.environ.get("AUDIT_ALERT_WEBHOOK_URL", "")
        self.last_scan: Optional[Dict[str, Any]] = None
        self.alerts: List[Dict[str, Any]] = []
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def scan_once(self) -> Dict[str, Any]:
        """Verifies the audit ledger hash chain and records an alert if tampering is found."""
        if not self.audit_ledger:
            res = {"verified": False, "error": "AuditLedger not initialized", "tamper_detected": False}
            self.last_scan = res
            return res

        is_valid, broken_links = self.audit_ledger.verify_ledger_integrity()
        total_records = len(self.audit_ledger.get_all_logs())
        scan_result = {
            "verified": bool(is_valid),
            "tamper_detected": not bool(is_valid),
            "total_records": total_records,
            "broken_links": broken_links,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.last_scan = scan_result

        if not is_valid:
            alert = {
                "severity": "CRITICAL",
                "message": f"Audit ledger cryptographic chain tampering detected ({len(scan_result['broken_links'])} broken links).",
                "broken_links": scan_result["broken_links"],
                "timestamp": scan_result["timestamp"],
            }
            self.alerts.append(alert)
            if self.webhook_url:
                try:
                    req = urllib.request.Request(
                        self.webhook_url,
                        data=json.dumps(alert).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(req, timeout=3)
                except Exception as e:
                    print(f"[AuditDaemon] Webhook dispatch failed: {e}")

        return scan_result

    def start_background(self, interval_seconds: int = 300) -> None:
        if self._thread and self._thread.is_alive():
            return

        def _loop():
            while not self._stop_event.is_set():
                try:
                    self.scan_once()
                except Exception as e:
                    print(f"[AuditDaemon] Scan error: {e}")
                self._stop_event.wait(interval_seconds)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_status(self) -> Dict[str, Any]:
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "last_scan": self.last_scan,
            "alerts_count": len(self.alerts),
            "alerts": self.alerts[-10:],
        }


class KPIMonitorService:
    """Manages scheduled KPI monitors and evaluates threshold alerts against the DB."""

    OPS = {
        ">": lambda v, t: v > t,
        ">=": lambda v, t: v >= t,
        "<": lambda v, t: v < t,
        "<=": lambda v, t: v <= t,
        "==": lambda v, t: v == t,
    }

    def __init__(self, db_path: Optional[str] = None) -> None:
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(base_dir, "kpi_monitors.db")
        self.db_path = db_path
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_run_at: Optional[str] = None
        self._init_db()

    def start_background(self, engine: Any, interval_seconds: int = 300) -> None:
        if self._thread and self._thread.is_alive():
            return

        def _loop():
            while not self._stop_event.is_set():
                try:
                    self.evaluate_all(engine)
                    self.last_run_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                except Exception as e:
                    print(f"[KPIMonitorService] Background evaluation error: {e}")
                self._stop_event.wait(interval_seconds)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_scheduler_status(self) -> Dict[str, Any]:
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "last_run_at": self.last_run_at,
            "monitor_count": len(self.list_monitors()),
        }

    def _init_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS kpi_monitors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                question TEXT NOT NULL,
                sql_query TEXT NOT NULL,
                threshold_op TEXT NOT NULL DEFAULT '>',
                threshold_value REAL NOT NULL DEFAULT 0.0,
                schedule_cron TEXT NOT NULL DEFAULT '0 8 * * *',
                last_value REAL,
                alert_triggered INTEGER DEFAULT 0,
                last_run_at DATETIME
            )
        """)
        conn.commit()
        conn.close()

    def create_monitor(
        self,
        name: str,
        question: str,
        sql_query: str,
        threshold_op: str = ">",
        threshold_value: float = 0.0,
        schedule_cron: str = "0 8 * * *",
    ) -> Dict[str, Any]:
        if threshold_op not in self.OPS:
            raise ValueError(f"Unsupported threshold_op: {threshold_op}")
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute(
            """
            INSERT INTO kpi_monitors (name, question, sql_query, threshold_op, threshold_value, schedule_cron)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, question, sql_query, threshold_op, float(threshold_value), schedule_cron),
        )
        monitor_id = cur.lastrowid
        conn.commit()
        conn.close()
        return {"id": monitor_id, "name": name, "status": "created"}

    def list_monitors(self) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT id, name, question, sql_query, threshold_op, threshold_value, schedule_cron, last_value, alert_triggered, last_run_at FROM kpi_monitors ORDER BY id DESC"
        ).fetchall()
        conn.close()
        return [
            {
                "id": r[0],
                "name": r[1],
                "question": r[2],
                "sql_query": r[3],
                "threshold_op": r[4],
                "threshold_value": r[5],
                "schedule_cron": r[6],
                "last_value": r[7],
                "alert_triggered": bool(r[8]),
                "last_run_at": r[9],
            }
            for r in rows
        ]

    def delete_monitor(self, monitor_id: int) -> bool:
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute("DELETE FROM kpi_monitors WHERE id = ?", (monitor_id,))
        conn.commit()
        deleted = cur.rowcount > 0
        conn.close()
        return deleted

    def evaluate_all(self, engine: Any) -> List[Dict[str, Any]]:
        monitors = self.list_monitors()
        results = []
        conn_sqlite = sqlite3.connect(self.db_path)

        for m in monitors:
            val = None
            triggered = False
            error = None
            try:
                with engine.connect() as db_conn:
                    row = db_conn.execute(text(m["sql_query"])).fetchone()
                    if row and row[0] is not None:
                        val = float(row[0])
                        op_fn = self.OPS.get(m["threshold_op"])
                        if op_fn:
                            triggered = bool(op_fn(val, float(m["threshold_value"])))
            except Exception as e:
                error = str(e)

            now_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
            conn_sqlite.execute(
                "UPDATE kpi_monitors SET last_value = ?, alert_triggered = ?, last_run_at = ? WHERE id = ?",
                (val, 1 if triggered else 0, now_ts, m["id"]),
            )
            webhook_sent = False
            if triggered:
                webhook_sent = dispatch_alert_webhook({
                    "event": "kpi_threshold_alert",
                    "monitor_id": m["id"],
                    "name": m["name"],
                    "value": val,
                    "threshold": f"{m['threshold_op']} {m['threshold_value']}",
                    "timestamp": now_ts,
                })
            results.append({
                "id": m["id"],
                "name": m["name"],
                "last_value": val,
                "threshold": f"{m['threshold_op']} {m['threshold_value']}",
                "alert_triggered": triggered,
                "webhook_dispatched": webhook_sent,
                "error": error,
                "last_run_at": now_ts,
            })

        conn_sqlite.commit()
        conn_sqlite.close()
        return results
