import os
import json
import sqlite3
from typing import List, Dict, Any, Optional


DEFAULT_SPACES = [
    {
        "id": "default",
        "name": "All Domains (Default)",
        "description": "Full EHR workspace with access to all tables and ontology concepts.",
        "allowed_tables": [],
        "instructions": "Use all clinical and billing entities as appropriate.",
    },
    {
        "id": "clinical_ops",
        "name": "Clinical Operations",
        "description": "Scoped to patients, providers, departments, encounters, diagnoses, and vitals.",
        "allowed_tables": ["patients", "providers", "departments", "encounters", "diagnoses", "vitals"],
        "instructions": "Prioritize encounter volume, department utilization, and clinical vitals/diagnoses.",
    },
    {
        "id": "pharmacy_safety",
        "name": "Pharmacy & Safety",
        "description": "Scoped to patients, medications, allergies, and encounters.",
        "allowed_tables": ["patients", "medications", "allergies", "encounters"],
        "instructions": "Focus on active medications, drug classes, and patient allergy safety.",
    },
]


class GenieSpaceManager:
    """Manages Databricks AI/BI Genie-style scoped domain workspaces (Spaces)."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(base_dir, "spaces.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS genie_spaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                allowed_tables_json TEXT NOT NULL,
                instructions TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        count = conn.execute("SELECT COUNT(*) FROM genie_spaces").fetchone()[0]
        if count == 0:
            for sp in DEFAULT_SPACES:
                conn.execute(
                    "INSERT INTO genie_spaces (id, name, description, allowed_tables_json, instructions) VALUES (?, ?, ?, ?, ?)",
                    (sp["id"], sp["name"], sp["description"], json.dumps(sp["allowed_tables"]), sp["instructions"]),
                )
        conn.commit()
        conn.close()

    def list_spaces(self) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT id, name, description, allowed_tables_json, instructions FROM genie_spaces ORDER BY rowid ASC"
        ).fetchall()
        conn.close()
        return [
            {
                "id": r[0],
                "name": r[1],
                "description": r[2] or "",
                "allowed_tables": json.loads(r[3]) if r[3] else [],
                "instructions": r[4] or "",
            }
            for r in rows
        ]

    def get_space(self, space_id: str) -> Optional[Dict[str, Any]]:
        for sp in self.list_spaces():
            if sp["id"] == space_id:
                return sp
        return None

    def create_space(
        self,
        space_id: str,
        name: str,
        description: str = "",
        allowed_tables: Optional[List[str]] = None,
        instructions: str = "",
    ) -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT INTO genie_spaces (id, name, description, allowed_tables_json, instructions)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                allowed_tables_json = excluded.allowed_tables_json,
                instructions = excluded.instructions
            """,
            (space_id, name, description, json.dumps(allowed_tables or []), instructions),
        )
        conn.commit()
        conn.close()
        return self.get_space(space_id)

    def delete_space(self, space_id: str) -> bool:
        if space_id == "default":
            return False
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute("DELETE FROM genie_spaces WHERE id = ?", (space_id,))
        conn.commit()
        deleted = cur.rowcount > 0
        conn.close()
        return deleted
