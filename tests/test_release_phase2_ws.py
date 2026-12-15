import os
import sys
import unittest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app


class TestReleasePhase2CollaborativeWS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        token_resp = cls.client.post(
            "/api/auth/token",
            json={"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "admin123")},
        )
        cls.token = token_resp.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def test_dashboard_visibility_and_websocket_broadcast(self):
        dash_resp = self.client.get("/api/dashboards", headers=self.headers)
        self.assertEqual(dash_resp.status_code, 200)
        dash_id = dash_resp.json()["dashboards"][0]["id"]

        # 1. Update visibility
        vis_resp = self.client.patch(
            f"/api/dashboards/{dash_id}/visibility",
            json={"visibility": "shared"},
            headers=self.headers,
        )
        self.assertEqual(vis_resp.status_code, 200)
        self.assertEqual(vis_resp.json()["visibility"], "shared")

        bad_vis = self.client.patch(
            f"/api/dashboards/{dash_id}/visibility",
            json={"visibility": "invalid_mode"},
            headers=self.headers,
        )
        self.assertEqual(bad_vis.status_code, 400)

        # 2. Connect WebSocket & verify connected + ping/pong + live widget broadcast
        with self.client.websocket_connect(f"/ws/dashboards/{dash_id}") as ws:
            conn_msg = ws.receive_json()
            self.assertEqual(conn_msg["event"], "connected")
            self.assertEqual(conn_msg["dashboard_id"], dash_id)

            ws.send_text("ping")
            pong = ws.receive_json()
            self.assertEqual(pong["event"], "pong")

            w_resp = self.client.post(
                f"/api/dashboards/{dash_id}/widgets",
                json={"title": "WS Test Widget", "sql_query": "SELECT COUNT(*) FROM patients"},
                headers=self.headers,
            )
            self.assertEqual(w_resp.status_code, 200)
            w_id = w_resp.json()["id"]

            bcast = ws.receive_json()
            self.assertEqual(bcast["event"], "widget_added")

            self.client.delete(f"/api/dashboards/{dash_id}/widgets/{w_id}", headers=self.headers)
            bcast_del = ws.receive_json()
            self.assertEqual(bcast_del["event"], "widget_removed")


if __name__ == "__main__":
    unittest.main()
