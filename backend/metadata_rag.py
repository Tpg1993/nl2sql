import os
import re
import math
import yaml
from typing import List, Dict, Any
from sqlalchemy import inspect, text
from .ontology import OntologyLayer

class MetadataRAG:
    def __init__(self, db_engine, semantic_layer_path: str = None) -> None:
        self.engine = db_engine
        
        # Load semantic layer if path is not provided
        if semantic_layer_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            semantic_layer_path = os.path.join(base_dir, "semantic_layer.yaml")
            
        self.semantic_data = {}
        if os.path.exists(semantic_layer_path):
            try:
                with open(semantic_layer_path, "r") as f:
                    self.semantic_data = yaml.safe_load(f) or {}
            except Exception as e:
                print(f"[MetadataRAG] Warning: failed to load semantic layer yaml: {e}")

        self.ontology = OntologyLayer(config_data=self.semantic_data)
        self.embeddings = None
        self.table_embeddings = {}
        self.index = self._build_index()
        self.value_index = self._build_value_index()
        self.init_embeddings()

    def _stem(self, word: str) -> str:
        word = word.lower()
        if word.endswith("ies"):
            return word[:-3] + "y"
        if word.endswith("sses"):
            return word[:-2]
        if word.endswith("ses"):
            return word[:-2] + "is"
        if word.endswith("s") and not word.endswith("ss") and not word.endswith("us") and len(word) > 3:
            return word[:-1]
        return word

    def _tokenize(self, text: str) -> List[str]:
        # Split on non-alphanumeric characters, convert to lowercase
        words = re.findall(r"\b\w+\b", text.lower())
        stopwords = {
            "a", "an", "the", "and", "or", "but", "in", "on", "at", "for", "with", 
            "of", "about", "to", "from", "by", "is", "are", "was", "were", "be", 
            "been", "being", "have", "has", "had", "do", "does", "did"
        }
        raw_tokens = [w for w in words if len(w) > 1 and w not in stopwords]
        # Apply custom stemming for singular/plural compatibility
        return [self._stem(token) for token in raw_tokens]

    def _build_index(self) -> Dict[str, Dict[str, Any]]:
        # Retrieve all tables and columns using SQLAlchemy reflection
        inspector = inspect(self.engine)
        table_names = inspector.get_table_names()
        
        table_docs = {}
        
        entities = self.semantic_data.get("entities", {})
        metrics = self.semantic_data.get("metrics", {})
        relationships = self.semantic_data.get("relationships", [])
        
        for table in table_names:
            terms = [table]
            
            # Fetch columns for this table
            cols = inspector.get_columns(table)
            col_names = [col["name"] for col in cols]
            terms.extend(col_names)
            
            # Add entity details from semantic layer matching table_name
            entity_found = None
            for ent_name, ent_val in entities.items():
                if ent_val.get("table_name") == table:
                    entity_found = ent_name
                    desc = ent_val.get("description", "")
                    terms.append(desc)
                    # Add fields keys and values
                    fields = ent_val.get("fields", {})
                    for field_key, field_val in fields.items():
                        terms.append(field_key)
                        if isinstance(field_val, str):
                            terms.append(field_val)
                        elif isinstance(field_val, dict):
                            terms.append(field_val.get("column_name", ""))
                            terms.append(field_val.get("classification", ""))
                    break
            
            # Add metrics referencing this table in formula/description
            for metric_name, metric_val in metrics.items():
                formula = metric_val.get("formula", "").lower()
                desc = metric_val.get("description", "")
                if f"from {table}" in formula or f"join {table}" in formula or table in formula:
                    terms.append(metric_name)
                    terms.append(desc)
            
            # Add relationship joins mapping to this table
            for rel in relationships:
                from_tbl = entities.get(rel.get("from_entity"), {}).get("table_name", "").lower()
                to_tbl = entities.get(rel.get("to_entity"), {}).get("table_name", "").lower()
                if from_tbl == table or to_tbl == table:
                    terms.append(f"joins with {from_tbl if from_tbl != table else to_tbl}")
            
            # Combine all strings, tokenize, and calculate Term Frequencies
            full_text = " ".join(terms)
            tokens = self._tokenize(full_text)
            
            tf = {}
            for token in tokens:
                tf[token] = tf.get(token, 0) + 1
                
            table_docs[table] = {
                "tokens": tokens,
                "tf": tf,
                "length": len(tokens),
                "full_text": full_text
            }
            
        # Compute Inverse Document Frequencies (IDF)
        num_docs = len(table_docs)
        df = {}
        for doc_info in table_docs.values():
            unique_tokens = set(doc_info["tf"].keys())
            for token in unique_tokens:
                df[token] = df.get(token, 0) + 1
                
        idf = {}
        for token, count in df.items():
            idf[token] = math.log((num_docs + 1) / (count + 1)) + 1
            
        return {
            "docs": table_docs,
            "idf": idf
        }

    def _build_value_index(self) -> Dict[str, List[Dict[str, str]]]:
        """Indexes distinct low-cardinality categorical values (excluding PII columns)
        for Genie-style entity/value grounding.
        """
        pii_cols = {"full_name", "email", "phone", "dob", "mrn", "patient_id", "provider_id", "encounter_id"}
        value_map: Dict[str, List[Dict[str, str]]] = {}
        try:
            inspector = inspect(self.engine)
            table_names = inspector.get_table_names()
            with self.engine.connect() as conn:
                for table in table_names:
                    cols = inspector.get_columns(table)
                    for col in cols:
                        col_name = col["name"]
                        col_type = str(col["type"]).upper()
                        if col_name.lower() in pii_cols or col_name.lower().endswith("_id"):
                            continue
                        if not any(t in col_type for t in ("CHAR", "TEXT", "VARCHAR", "STR")):
                            continue
                        try:
                            rows = conn.execute(
                                text(f'SELECT DISTINCT "{col_name}" FROM "{table}" WHERE "{col_name}" IS NOT NULL LIMIT 41')
                            ).fetchall()
                            if 0 < len(rows) <= 40:
                                for (val,) in rows:
                                    val_str = str(val).strip()
                                    if len(val_str) >= 2:
                                        key = val_str.lower()
                                        value_map.setdefault(key, []).append({
                                            "table": table,
                                            "column": col_name,
                                            "value": val_str,
                                        })
                        except Exception:
                            continue
        except Exception as e:
            print(f"[MetadataRAG] Warning: failed to build value index: {e}")
        return value_map

    def match_values(self, question: str) -> List[Dict[str, str]]:
        """Matches natural language phrases in the question to indexed categorical DB values."""
        generic_words = {"high", "low", "mild", "none", "open", "full", "good", "poor", "paid", "normal", "severe"}
        q_lower = (question or "").lower()
        matches: List[Dict[str, str]] = []
        seen = set()
        for val_lower, entries in self.value_index.items():
            if len(val_lower) < 3 or val_lower in generic_words:
                continue
            if re.search(r"\b" + re.escape(val_lower) + r"\b", q_lower):
                for entry in entries:
                    sig = (entry["table"], entry["column"], entry["value"])
                    if sig not in seen:
                        seen.add(sig)
                        matches.append(entry)
        return matches

    def get_value_index_stats(self) -> Dict[str, Any]:
        """Returns summary statistics of indexed categorical values."""
        total_entries = sum(len(v) for v in self.value_index.values())
        tables = sorted({e["table"] for entries in self.value_index.values() for e in entries})
        return {
            "distinct_values": len(self.value_index),
            "total_mappings": total_entries,
            "indexed_tables": tables,
        }

    _invalid_key_detected = False

    def init_embeddings(self) -> None:
        """Initializes LangChain OpenAIEmbeddings and pre-calculates table schema vector embeddings."""
        if MetadataRAG._invalid_key_detected:
            print("[MetadataRAG] Skipping embeddings initialization (previously detected invalid key).")
            return
            
        try:
            openai_key = os.environ.get("OPENAI_API_KEY")
            if openai_key and "your_openai_api_key" not in openai_key and not openai_key.startswith("sk-proj-***"):
                from langchain_openai import OpenAIEmbeddings
                self.embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
                
                # Precompute embeddings for all tables
                tables = list(self.index["docs"].keys())
                texts = [self.index["docs"][table].get("full_text", table) for table in tables]
                
                embs = self.embeddings.embed_documents(texts)
                self.table_embeddings = {}
                for table, emb in zip(tables, embs):
                    self.table_embeddings[table] = emb
                print(f"[MetadataRAG] Precomputed dense vector embeddings for {len(self.table_embeddings)} tables.")
            else:
                print("[MetadataRAG] No OPENAI_API_KEY found. Defaulting to local TF-IDF Cosine similarity.")
        except Exception as e:
            err_msg = str(e).lower()
            if "api key" in err_msg or "api_key" in err_msg or "401" in err_msg or "unauthorized" in err_msg:
                MetadataRAG._invalid_key_detected = True
            print(f"[MetadataRAG] Warning: Embeddings initialization failed: {e}. Defaulting to TF-IDF.")
            self.embeddings = None
            self.table_embeddings = {}

    def retrieve_tables(self, question: str, top_k: int = 3) -> List[str]:
        # Try dense vector search first
        base_scores = {}
        vector_search_successful = False
        
        if self.embeddings and self.table_embeddings:
            try:
                q_emb = self.embeddings.embed_query(question)
                
                # Compute cosine similarity with cached table vectors
                for table, emb in self.table_embeddings.items():
                    dot = sum(a * b for a, b in zip(q_emb, emb))
                    mag_a = math.sqrt(sum(a ** 2 for a in q_emb))
                    mag_b = math.sqrt(sum(b ** 2 for b in emb))
                    sim = dot / (mag_a * mag_b) if mag_a > 0 and mag_b > 0 else 0.0
                    base_scores[table] = sim
                vector_search_successful = True
                print(f"[MetadataRAG] Vector similarity scores: {base_scores}")
            except Exception as e:
                print(f"[MetadataRAG] Warning: Vector search failed: {e}. Falling back to TF-IDF.")
                base_scores = {}
                
        # If vector search is disabled or failed, fall back to TF-IDF
        if not vector_search_successful:
            q_tokens = self._tokenize(question)
            if not q_tokens:
                # Fallback to alphabetically sorted table subset
                return sorted(list(self.index["docs"].keys()))[:top_k]
                
            # Compute TF-IDF for query
            q_tf = {}
            for token in q_tokens:
                q_tf[token] = q_tf.get(token, 0) + 1
                
            q_tfidf = {}
            for token, tf_val in q_tf.items():
                if token in self.index["idf"]:
                    q_tfidf[token] = tf_val * self.index["idf"][token]
                    
            q_mag = math.sqrt(sum(val ** 2 for val in q_tfidf.values()))
            if q_mag == 0:
                return sorted(list(self.index["docs"].keys()))[:top_k]
                
            for table, doc in self.index["docs"].items():
                dot_product = 0
                doc_tfidf = {}
                
                for token, tf_val in doc["tf"].items():
                    doc_tfidf[token] = tf_val * self.index["idf"].get(token, 1.0)
                    
                doc_mag = math.sqrt(sum(val ** 2 for val in doc_tfidf.values()))
                
                for token in q_tfidf:
                    if token in doc_tfidf:
                        dot_product += q_tfidf[token] * doc_tfidf[token]
                        
                if doc_mag > 0:
                    base_scores[table] = dot_product / (q_mag * doc_mag)
                else:
                    base_scores[table] = 0.0

        # Apply Ontology & Value-Index Boosting before Relational Semantic Expansion
        scores = base_scores.copy()
        ontology_res = self.ontology.resolve_concepts(question)
        for tbl in ontology_res.get("resolved_tables", []):
            if tbl in scores:
                scores[tbl] = scores[tbl] + 0.35

        value_matches = self.match_values(question)
        for vm in value_matches:
            tbl = vm.get("table")
            if tbl in scores:
                scores[tbl] = scores[tbl] + 0.15

        # Apply Relational Semantic Expansion / Graph-based Metadata Boosting
        entities = self.semantic_data.get("entities", {})
        relationships = self.semantic_data.get("relationships", [])
        
        for rel in relationships:
            from_tbl = entities.get(rel.get("from_entity"), {}).get("table_name", "")
            to_tbl = entities.get(rel.get("to_entity"), {}).get("table_name", "")
            if from_tbl in base_scores and to_tbl in base_scores:
                # Boost parent/child context if either matches
                if base_scores[from_tbl] > 0.0:
                    scores[to_tbl] = max(scores[to_tbl], base_scores[to_tbl] + 0.5 * base_scores[from_tbl])
                if base_scores[to_tbl] > 0.0:
                    scores[from_tbl] = max(scores[from_tbl], base_scores[from_tbl] + 0.5 * base_scores[to_tbl])

        # Sort tables by boosted score descending
        sorted_tables = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        print(f"[MetadataRAG] Cosine matching scores (with boosting) for '{question}': {sorted_tables}")
        
        # Pick top_k tables
        retrieved = []
        for table, score in sorted_tables:
            if len(retrieved) < top_k or score > 0.0:
                retrieved.append(table)
            if len(retrieved) >= top_k:
                break
                
        # Pad with alphabetical or highest scoring if not reached top_k
        if len(retrieved) < top_k:
            for table, _ in sorted_tables:
                if table not in retrieved:
                    retrieved.append(table)
                if len(retrieved) >= top_k:
                    break
                    
        return retrieved

    def retrieve_tables_hybrid(self, question: str, top_k: int = 3) -> List[str]:
        """Combines lexical TF-IDF ranking and dense vector ranking via Reciprocal Rank Fusion (RRF)."""
        from .vector_store import PersistentVectorStore

        # Lexical TF-IDF ranking
        q_tokens = self._tokenize(question)
        lexical_scores = {}
        for table, doc in self.index["docs"].items():
            overlap = sum(doc["tf"].get(t, 0) * self.index["idf"].get(t, 1.0) for t in q_tokens)
            lexical_scores[table] = overlap
        bm25_ranked = [t for t, _ in sorted(lexical_scores.items(), key=lambda x: x[1], reverse=True)]

        # Vector ranking (or ontology-boosted ranking when embeddings inactive)
        vector_ranked = self.retrieve_tables(question, top_k=len(self.index["docs"]))
        fused = PersistentVectorStore.reciprocal_rank_fusion(bm25_ranked, vector_ranked)
        return [item["item"] for item in fused[:top_k]]
