import os
import json
import sqlite3
from typing import List, Dict, Any, Optional
from sqlalchemy import text


class DashboardManager:
    """Manages Lakeview-style persistent multi-widget Dashboards."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(base_dir, "dashboards.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dashboards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                visibility TEXT NOT NULL DEFAULT 'private',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(dashboards)").fetchall()]
        if "visibility" not in cols:
            conn.execute("ALTER TABLE dashboards ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dashboard_widgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dashboard_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                question TEXT,
                sql_query TEXT NOT NULL,
                widget_type TEXT NOT NULL DEFAULT 'table',
                last_result_json TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (dashboard_id) REFERENCES dashboards(id) ON DELETE CASCADE
            )
        """)
        count = conn.execute("SELECT COUNT(*) FROM dashboards").fetchone()[0]
        if count == 0:
            conn.execute(
                "INSERT INTO dashboards (name, description) VALUES (?, ?)",
                ("Executive Clinical Overview", "Default Lakeview-style dashboard for pinned EHR insights."),
            )
        conn.commit()
        conn.close()

    def list_dashboards(self) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        dash_rows = conn.execute(
            "SELECT id, name, description, visibility, created_at FROM dashboards ORDER BY id ASC"
        ).fetchall()
        dashboards = []
        for d in dash_rows:
            w_rows = conn.execute(
                "SELECT id, title, question, sql_query, widget_type, last_result_json, created_at FROM dashboard_widgets WHERE dashboard_id = ? ORDER BY id ASC",
                (d[0],),
            ).fetchall()
            widgets = [
                {
                    "id": w[0],
                    "dashboard_id": d[0],
                    "title": w[1],
                    "question": w[2] or "",
                    "sql_query": w[3],
                    "widget_type": w[4],
                    "last_result": json.loads(w[5]) if w[5] else [],
                    "created_at": w[6],
                }
                for w in w_rows
            ]
            dashboards.append({
                "id": d[0],
                "name": d[1],
                "description": d[2] or "",
                "visibility": d[3] or "private",
                "created_at": d[4],
                "widgets": widgets,
            })
        conn.close()
        return dashboards

    def set_visibility(self, dashboard_id: int, visibility: str) -> Dict[str, Any]:
        if visibility not in ("private", "shared", "public"):
            raise ValueError("Visibility must be 'private', 'shared', or 'public'.")
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE dashboards SET visibility = ? WHERE id = ?", (visibility, dashboard_id))
        conn.commit()
        conn.close()
        return {"dashboard_id": dashboard_id, "visibility": visibility}

    def create_dashboard(self, name: str, description: str = "") -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute("INSERT INTO dashboards (name, description) VALUES (?, ?)", (name, description))
        dash_id = cur.lastrowid
        conn.commit()
        conn.close()
        return {"id": dash_id, "name": name, "description": description, "widgets": []}

    def add_widget(
        self,
        dashboard_id: int,
        title: str,
        sql_query: str,
        question: str = "",
        widget_type: str = "table",
        last_result: Optional[Any] = None,
    ) -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute(
            """
            INSERT INTO dashboard_widgets (dashboard_id, title, question, sql_query, widget_type, last_result_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (dashboard_id, title, question, sql_query, widget_type, json.dumps(last_result or [], default=str)),
        )
        widget_id = cur.lastrowid
        conn.commit()
        conn.close()
        return {
            "id": widget_id,
            "dashboard_id": dashboard_id,
            "title": title,
            "question": question,
            "sql_query": sql_query,
            "widget_type": widget_type,
            "last_result": last_result or [],
        }

    def delete_widget(self, dashboard_id: int, widget_id: int) -> bool:
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute(
            "DELETE FROM dashboard_widgets WHERE id = ? AND dashboard_id = ?",
            (widget_id, dashboard_id),
        )
        conn.commit()
        deleted = cur.rowcount > 0
        conn.close()
        return deleted

    def refresh_dashboard(self, dashboard_id: int, engine: Any) -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path)
        w_rows = conn.execute(
            "SELECT id, title, sql_query, widget_type FROM dashboard_widgets WHERE dashboard_id = ?",
            (dashboard_id,),
        ).fetchall()
        refreshed = []
        for w_id, title, sql_q, w_type in w_rows:
            rows_data = []
            error = None
            try:
                with engine.connect() as db_conn:
                    res = db_conn.execute(text(sql_q)).fetchall()
                    rows_data = [list(r) for r in res[:50]]
            except Exception as e:
                error = str(e)
            conn.execute(
                "UPDATE dashboard_widgets SET last_result_json = ? WHERE id = ?",
                (json.dumps(rows_data, default=str), w_id),
            )
            refreshed.append({
                "id": w_id,
                "title": title,
                "widget_type": w_type,
                "row_count": len(rows_data),
                "last_result": rows_data,
                "error": error,
            })
        conn.commit()
        conn.close()
        return {"dashboard_id": dashboard_id, "refreshed_count": len(refreshed), "widgets": refreshed}
