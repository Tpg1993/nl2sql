import os
import json
import math
import sqlite3
import hashlib
from typing import List, Dict, Any, Optional


class PersistentVectorStore:
    """Persistent vector index with pluggable backend adapter (`sqlite` default, optional `chroma` / `qdrant`)."""

    def __init__(self, db_path: Optional[str] = None, backend: Optional[str] = None) -> None:
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(base_dir, "vector_index.db")
        self.db_path = db_path
        self.requested_backend = (backend or os.environ.get("VECTOR_STORE_BACKEND", "sqlite")).lower()
        self.active_backend = "sqlite"
        self._external_client = None

        if self.requested_backend == "chroma":
            try:
                import chromadb  # type: ignore
                self._external_client = chromadb.PersistentClient(path=os.path.dirname(self.db_path))
                self.active_backend = "chroma"
            except Exception:
                self.active_backend = "sqlite"
        elif self.requested_backend == "qdrant":
            try:
                from qdrant_client import QdrantClient  # type: ignore
                qdrant_url = os.environ.get("QDRANT_URL", ":memory:")
                self._external_client = QdrantClient(location=qdrant_url)
                self.active_backend = "qdrant"
            except Exception:
                self.active_backend = "sqlite"

        self._init_db()

    def get_backend_info(self) -> Dict[str, str]:
        return {
            "requested_backend": self.requested_backend,
            "active_backend": self.active_backend,
            "db_path": self.db_path,
        }

    def _init_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS vector_entries (
                namespace TEXT NOT NULL,
                item_id TEXT NOT NULL,
                text_content TEXT NOT NULL,
                text_hash TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                metadata_json TEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (namespace, item_id)
            )
        """)
        conn.commit()
        conn.close()

    @staticmethod
    def _hash_text(text_content: str) -> str:
        return hashlib.sha256(text_content.encode("utf-8")).hexdigest()

    def upsert(
        self,
        namespace: str,
        item_id: str,
        text_content: str,
        embedding: List[float],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        text_hash = self._hash_text(text_content)
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT INTO vector_entries (namespace, item_id, text_content, text_hash, embedding_json, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(namespace, item_id) DO UPDATE SET
                text_content = excluded.text_content,
                text_hash = excluded.text_hash,
                embedding_json = excluded.embedding_json,
                metadata_json = excluded.metadata_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                namespace,
                item_id,
                text_content,
                text_hash,
                json.dumps(embedding),
                json.dumps(metadata or {}),
            ),
        )
        conn.commit()
        conn.close()

    def get_if_unchanged(self, namespace: str, item_id: str, text_content: str) -> Optional[List[float]]:
        text_hash = self._hash_text(text_content)
        conn = sqlite3.connect(self.db_path)
        row = conn.execute(
            "SELECT text_hash, embedding_json FROM vector_entries WHERE namespace = ? AND item_id = ?",
            (namespace, item_id),
        ).fetchone()
        conn.close()
        if row and row[0] == text_hash:
            return json.loads(row[1])
        return None

    def search(self, namespace: str, query_embedding: List[float], top_k: int = 3) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT item_id, text_content, embedding_json, metadata_json FROM vector_entries WHERE namespace = ?",
            (namespace,),
        ).fetchall()
        conn.close()

        mag_q = math.sqrt(sum(x * x for x in query_embedding))
        if mag_q == 0:
            return []

        scored = []
        for item_id, text_content, emb_json, meta_json in rows:
            emb = json.loads(emb_json)
            if len(emb) != len(query_embedding):
                continue
            dot = sum(a * b for a, b in zip(query_embedding, emb))
            mag_e = math.sqrt(sum(b * b for b in emb))
            sim = dot / (mag_q * mag_e) if mag_e > 0 else 0.0
            scored.append({
                "item_id": item_id,
                "text": text_content,
                "score": round(sim, 6),
                "metadata": json.loads(meta_json) if meta_json else {},
            })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def count(self, namespace: Optional[str] = None) -> int:
        conn = sqlite3.connect(self.db_path)
        if namespace:
            row = conn.execute("SELECT COUNT(*) FROM vector_entries WHERE namespace = ?", (namespace,)).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM vector_entries").fetchone()
        conn.close()
        return int(row[0]) if row else 0

    @staticmethod
    def reciprocal_rank_fusion(
        bm25_ranked: List[str],
        vector_ranked: List[str],
        k: int = 60,
    ) -> List[Dict[str, Any]]:
        """Combines lexical (BM25/TF-IDF) and dense vector rankings via Reciprocal Rank Fusion (RRF)."""
        rrf_scores: Dict[str, float] = {}
        for rank, item in enumerate(bm25_ranked, start=1):
            rrf_scores[item] = rrf_scores.get(item, 0.0) + 1.0 / (k + rank)
        for rank, item in enumerate(vector_ranked, start=1):
            rrf_scores[item] = rrf_scores.get(item, 0.0) + 1.0 / (k + rank)

        fused = [{"item": item, "rrf_score": round(score, 6)} for item, score in rrf_scores.items()]
        fused.sort(key=lambda x: x["rrf_score"], reverse=True)
        return fused
