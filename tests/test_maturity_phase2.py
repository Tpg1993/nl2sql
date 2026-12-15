import os
import sys
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from sqlalchemy import create_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.governance_daemon import KPIMonitorService, dispatch_alert_webhook
from backend.lakehouse_monitor import LakehouseMonitor
from backend.app import agent


class TestMaturityPhase2(unittest.TestCase):
    def test_kpi_monitor_dispatches_webhook_on_alert(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            kpi = KPIMonitorService(db_path=os.path.join(tmpdir, "kpi_wh.db"))
            kpi.create_monitor("Patient Alert", "Count patients", "SELECT COUNT(*) FROM patients", ">", 0)

            os.environ["ALERT_WEBHOOK_URL"] = "https://hooks.example.com/services/test"
            try:
                with patch("urllib.request.urlopen") as mock_open:
                    mock_open.return_value.__enter__.return_value = None
                    evals = kpi.evaluate_all(agent.engine)
                    self.assertEqual(len(evals), 1)
                    self.assertTrue(evals[0]["alert_triggered"])
                    self.assertTrue(evals[0]["webhook_dispatched"])
                    self.assertEqual(mock_open.call_count, 1)
            finally:
                os.environ.pop("ALERT_WEBHOOK_URL", None)

    def test_schema_drift_dispatches_webhook(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "drift_wh.db")
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE patients (patient_id INTEGER PRIMARY KEY)")
            conn.commit()
            conn.close()

            eng = create_engine(f"sqlite:///{db_path}")
            os.environ["ALERT_WEBHOOK_URL"] = "https://hooks.example.com/services/drift"
            try:
                with patch("urllib.request.urlopen") as mock_open:
                    mock_open.return_value.__enter__.return_value = None
                    res = LakehouseMonitor(eng, agent.semantic_layer).detect_schema_drift()
                    self.assertTrue(res["drift_detected"])
                    self.assertTrue(res["webhook_dispatched"])
                    self.assertEqual(mock_open.call_count, 1)
            finally:
                os.environ.pop("ALERT_WEBHOOK_URL", None)
                eng.dispose()


if __name__ == "__main__":
    unittest.main()
