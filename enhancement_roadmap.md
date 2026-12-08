# Roadmap: Proposed Enterprise Enhancements

This document outlines the planned future enhancements and next-generation features for the NL2SQL Agentic Platform.

---

## 1. UI/UX & Interactive Analytics [Completed]

### 1.1 Sidebar Session Categorization & Search
* [x] **Date-based Grouping**: Categorize chat history cards in the left sidebar under logical groups (e.g., "Today", "Yesterday", "Previous 7 Days") similar to Gemini/ChatGPT.
* [x] **Search History**: Implement a client-side search bar at the top of the "Chats" panel to filter saved sessions by title or timestamp.

### 1.2 Enhanced Charting & Analytics Panel
* [x] **Advanced Chart Types**: Extend Chart.js integration to support Scatter plots, Heatmaps, and Radar charts for complex medical/demographic datasets.
* [x] **Direct Exporting**: Add buttons inside the query result cards to download datasets as **CSV** or formatted **Excel** sheets directly from the frontend.

### 1.3 Interactive RLHF Feedback Widget
* [x] **Analyst Annotations**: Let non-admin users flag generated SQL queries with thumbs-up/down feedback and attach comments.
* [x] **Correction Pipeline**: Flagged queries are routed to an admin dashboard for quick verification and conversion into Expert SQL overrides.

---

## 2. Security, Role & Compliance Hardening [Completed]

### 2.1 Dynamic Row-Level ABAC Policies
* [x] **Dynamic Scoping**: Multi-attribute `attribute_matches` row-level ABAC criteria supported in `apply_policy_masking`.
* [x] **Dynamic Column Hashing**: Added `hash_sha256` salted SHA-256 column anonymization for privacy-preserving distinct counts/aggregations.

### 2.2 Tamper-Alert Audit Daemon
* [x] **Verification Agent**: Implemented `AuditVerificationDaemon` in `backend/governance_daemon.py` with `/api/config/audit-daemon/scan` and webhook alerting.

---

## 3. Database Routing & Federated Optimization [Completed]

### 3.1 Advanced Join Pushdowns
* [x] **Parallel Execution**: Execute local SQLite subqueries and remote Databricks queries in parallel threads to reduce round-trip latency on federated queries.
* [x] **Adaptive Semi-Join Pushdowns**: Automatically choose between standard pushdown constrains and hash-joins based on the cardinality of the candidate join key dataset.

### 3.2 Dynamic Database Engine Routing
* [x] **Multi-tenant Routing**: Dynamically switch the target database connection URL based on the authenticated user's organization or tenant ID decoded from the JWT token.

---

## 4. LLM & Semantic Layer Intelligence [Completed]

### 4.1 Vector Database Few-Shot Library & Auto-Discovery
* [x] **Scalable RAG**: Integrated `FewShotLibrary` (`backend/few_shot_library.py`) with `PersistentVectorStore` (`backend/vector_store.py`) for persistent vector indexing and incremental ingestion.
* [x] **Auto-Discovery of Metrics, Few-Shots & Synonyms**: Implemented `SemanticDiscoveryEngine` (`backend/semantic_discovery.py`) mining `audit_ledger.db` and `query_feedback` via SQLGlot AST parsing, exposed via `/api/config/discover-intelligence` and `/api/config/approve-candidate` with Admin UI approval workflow.
