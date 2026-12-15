# System Architecture & API Catalog

This document details the agentic architecture, compliance framework, and backend API endpoints of the NL2SQL Query System.

![System Architecture Diagram](screenshots/architecture_diagram.png)

---

## 1. Agentic Architecture (LangGraph Engine)

The core query engine is implemented as a multi-node agent state machine utilizing **LangGraph** (`backend/agent.py`), designed for natural language translation to SQL, validation, query optimization, safe execution, and compliance filtering.

```mermaid
graph TD
    START([User Query]) --> Node1[1. Input Sanitization & PII Extraction]
    Node1 --> Node2[2. Schema Retrieval via Metadata RAG]
    Node2 --> Node3[3. SQL Query Generation]
    Node3 --> Node4[4. Security & Cost Auditing]
    Node4 --> Node5{5. Federated Query?}
    
    Node5 -- Yes --> Node6[Decompose Query & Exec Sub-queries]
    Node5 -- No --> Node7[Standard SQL Engine Execution]
    
    Node6 --> Node8[Client-Side Hash Join & Order/Limit]
    Node7 --> Node9{6. Execution Succeeded?}
    Node8 --> Node9
    
    Node9 -- No, Error (Retry < 2) --> Node3
    Node9 -- No, Security/Cost Blocked --> Node10[7. Results Compliance Masking]
    Node9 -- Yes --> Node10
    
    Node10 --> Node11[8. Conversational Summary Generation]
    Node11 --> END([Response & Audit Logged])
```

### 1.1 State Machine Node Breakdown

#### 1. **Input Sanitization & PII Extraction**
*   **Purpose**: Intercepts sensitive data in the natural language question to protect user privacy.
*   **Logic**: RegEx rules extract emails, phone numbers, and SSNs. They are replaced by placeholders (`PII_PARAM_0`, etc.) in the question, and mapped inside the graph state (`pii_params`) to be restored *only* during physical execution.

#### 2. **Schema Retrieval (Metadata RAG & Ontology Grounding)**
*   **Purpose**: Dynamically selects relevant schema context to minimize prompt size and avoid context limit errors, while resolving clinical domain terminology.
*   **Logic**: `backend/ontology.py` resolves `is_a` concept hierarchies, clinical synonyms, value mappings, and domain axioms from `semantic_layer.yaml`. `backend/metadata_rag.py` combines dense/TF-IDF similarity, ontology concept boosting, low-cardinality categorical value grounding (excluding PII columns), and relationship graph expansion to select the top 3 matching tables.

#### 2.5 **Genie-Style Conversational Capabilities (`backend/genie_agents.py`)**
*   **Ambiguity Clarification**: Detects underspecified prompts (e.g., `"top departments"`) and returns interactive clarification options before SQL generation.
*   **Assumption Transparency & Follow-Ups**: Emits plain-English assumptions (`"How I interpreted this"`) and 3 context-aware follow-up suggestions.
*   **Multi-Step Deep Analysis**: When `deep_research=True`, decomposes complex analytical questions into 2–3 sub-queries and synthesizes a unified report.

#### 3. **SQL Query Generation**
*   **Purpose**: Translates the user's natural language request into a valid SQL query.
*   **Logic**:
    1.  **Expert Override Check**: First queries the RLHF override cache (`backend/expert_overrides.py`). If a matching question exists, returns the approved SQL query directly.
    2.  **Few-Shot Retrieval**: Pulls matching query examples from `FewShotLibrary` (`backend/few_shot_library.py`).
    3.  **Prompt Assembly**: Combines context (logical entities, relationships, metrics, schema DDL, few-shot examples, chat history, and any previous SQL execution errors) to generate the query using the LLM.

#### 4. **Security & Cost Auditing**
*   **Security AST Audit**: Parses the generated SQL with `sqlglot` to block write/alter commands (e.g., `INSERT`, `UPDATE`, `DROP`, `ALTER`, `PRAGMA`).
*   **Cost Planner Audit**: Explains the SQL plan (`backend/planner.py`) to count estimated scanned rows (blocked if $\ge 5000$) or identify dangerous Cartesian products/cross-joins. Administrators or users in the `HighPerformanceQueryGroup` bypass cost constraints.
*   **Query Wrapping**: Enforces a `LIMIT 100` clause dynamically if no query limit is provided.

#### 5. **Federated Query Engine**
*   **Decomposition**: Checks if the query references tables spanning multiple database environments (e.g., local SQLite EHR, local SQLite billing, and remote Databricks warehouse).
*   **Optimization**: Pushes query filters downstream. Performs **Semi-Join Pushdown** by selecting candidate keys from the local database first, injecting them inside an `IN` constraint into the remote query.
*   **Execution & Join**: Sub-queries are run independently. Results are cached and merged client-side via a client-side hash join, applying sorting/limits on the final unified dataset.

#### 6. **Self-Healing Error Correction (Retry Loop)**
*   If SQL execution fails with database engine errors, the error context is injected back into the prompt, routing back to Node 3 to generate a corrected query (maximum of 2 retry attempts). Security and Cost violations skip retries and fail immediately.

#### 7. **Results Compliance Masking**
*   Applies Role-Based Access Control (RBAC) and Attribute-Based Access Control (ABAC) filters onto the raw query dataset using policies configured in `backend/semantic_layer.yaml` (e.g., masking PII column fields for researchers, enforcing department matches for doctors).

#### 8. **Conversational Summary**
*   Prompts the LLM with the compliance-masked dataset and original question to output a user-friendly conversational summary.

### 1.2 Specialist Agents & Collaboration Flow

To achieve reliable database translation, security, and optimization, the system coordinates multiple specialized agent personas:

![Specialist Agents Flow Diagram](screenshots/agents_flow_diagram.png)

1. **Input Sanitizer Agent**: Strips names, phone numbers, and SSNs from natural language queries, swapping them with variables to preserve data privacy.
2. **Metadata RAG Agent**: Dynamically indexes the database catalog and pulls relevant tables/ddls to reduce prompt overhead.
3. **RLHF Override Cache**: Intercepts queries to check if an expert analyst has previously registered a manual SQL correction.
4. **SQL Generator LLM Agent**: Translates schema contexts, previous errors, and queries into syntactically valid SQL.
5. **AST Security Auditor**: Audits generated queries using Abstract Syntax Trees to reject any data manipulation commands (`DROP`, `ALTER`, `DELETE`, etc.).
6. **Query Cost Planner**: Explains SQL queries to block high-cost table scans or cartesian products.
7. **Federated Query Router**: Decomposes cross-boundary joins, performs semi-join pushdowns, and joins database datasets client-side.
8. **Compliance Data Masker**: Masks columns containing sensitive data (e.g. email, phone numbers) based on ABAC permissions (e.g. dynamic user roles).
9. **Conversational Summarizer Agent**: Distills masked raw tables into user-friendly natural language summaries.

---

## 2. Compliance & Security Framework

The compliance layer (`backend/semantic_layer.py`) governs data redaction based on user authentication contexts:

1.  **Clearance Roles**:
    *   `admin`: Unrestricted database access and configuration privileges.
    *   `Restricted Role`: Field-level masking rules (e.g., financial columns redacted). Applies **ABAC (Attribute-Based Access Control)** matching organizational metadata to the user's specific access attributes (unmatched fields are masked).
    *   `Analyst Role`: Column-level masking rules (e.g., identity names masked with initials, dates of birth masked, phone and email masked, financial fields redacted).
2.  **Audit Ledger**:
    *   `backend/audit_ledger.py` records every executed query in `backend/audit_ledger.db` with columns for username, role, latency, prompt, SQL statement, and result hashes.
    *   The ledger maintains an **immutable cryptographic hash chain** (similar to a blockchain block registry) to prevent tampering.

---

## 3. Backend API Catalog (FastAPI)

Implemented in [backend/app.py](backend/app.py), the backend exposes APIs categorized into Authentication, Query Engine, Configuration, and Auditing.

| HTTP Method & Path | Access Level | Purpose | LLM Required? |
| :--- | :--- | :--- | :---: |
| `POST /api/auth/token` | Public / All Users | Authenticates user credentials and issues a signed JWT token containing role claims and ABAC attributes. | No |
| `POST /api/query` | Authenticated Users | Translates natural language queries to SQL, validates security/costs, runs local or federated execution, masks PII, and generates clinical summaries. | **Yes** |
| `GET /api/history/{thread_id}` | Authenticated Users | Retrieves chat history turns for a session with dynamic PII masking/ABAC filters applied. | No |
| `POST /api/feedback` | Authenticated Users | Submits thumbs up/down rating and comments for generated SQL queries. | No |
| `GET /api/metadata` | Authenticated Users | Reflects physical schema tables and columns across active connection engines for front-end sidebar representation. | No |
| `POST /api/expert-override` | Administrators | Registers/updates an expert query SQL translation override (RLHF). | No |
| `GET /api/config/semantic-layer` | Administrators | Retrieves the active `semantic_layer.yaml` configuration alongside physical DB schema information. | No |
| `POST /api/config/semantic-layer` | Administrators | Validates, updates, and hot-reloads the semantic layer yaml configuration and flushes database cache. | No |
| `POST /api/config/test-metric` | Administrators | Dry-runs/compiles a custom metric SQL formula on the active DB pool using query plans. | No |
| `GET /api/config/discover` | Administrators | Automatically inspects and discovers entities and primary/foreign key join relationships across DB engines. | No |
| `GET /api/config/audit-logs` | Administrators | Retrieves complete logs from the immutable audit ledger database. | No |
| `GET /api/config/verify-audit-ledger` | Administrators | Executes hash chain verification checks on the audit database to detect tampering. | No |
| `GET /api/config/git-info` | Administrators | Retrieves git repository status, branch lists, and GitHub API token verification metadata. | No |
| `POST /api/config/gitops/pr-sync` | Administrators | Commits/pushes local semantic layer modifications to origin and opens/updates a GitHub Pull Request. | No |
| `GET /api/config/ontology` | Authenticated Users | Returns the active domain ontology (concepts, `is_a` hierarchies, synonyms, value mappings, axioms) and value-index stats. | No |
| `POST /api/config/ontology` | Administrators | Updates ontology concepts, synonyms, value mappings, and axioms in `semantic_layer.yaml` and hot-reloads. | No |
| `GET /api/config/benchmarks` | Administrators | Returns curated Genie NL2SQL & Ontology benchmark cases and run history. | No |
| `POST /api/config/benchmarks/run` | Administrators | Executes Genie benchmarks against Ontology, MetadataRAG, and the SQL engine (supports `run_live_llm`). | Optional |
| `GET /api/config/audit-daemon/status` | Administrators | Returns status and recent tamper alerts from `AuditVerificationDaemon`. | No |
| `POST /api/config/audit-daemon/scan` | Administrators | Triggers an immediate cryptographic hash-chain integrity scan on `audit_ledger.db`. | No |
| `GET/POST/DELETE /api/config/kpi-monitors` | Administrators | Manages and evaluates scheduled SQL KPI threshold monitors. | No |
| `POST /api/query/stream` | Authenticated Users | Streams real-time NL2SQL agent execution stages via Server-Sent Events (SSE). | **Yes** |
| `GET /api/config/discover-intelligence` | Administrators | Mines audit logs and feedback for candidate Metrics, Few-Shots, and Synonyms + Vector Library stats. | No |
| `POST /api/config/approve-candidate` | Administrators | Promotes an approved candidate metric, few-shot, or synonym into `semantic_layer.yaml` and hot-reloads. | No |
| `GET /api/config/scheduler-status` | Administrators | Returns FastAPI `lifespan` background scheduler status for Audit Daemon, KPI Monitors, and Vector Store adapter. | No |
| `GET /api/auth/sso-config` | Public / All Users | Returns enterprise OIDC/SSO configuration status (`oidc_enabled`, `issuer`, `audience`). | No |
| `GET /api/config/lineage-graph` | Administrators | Returns Unity Catalog-style Table → Column (Sensitivity Tags) → Metric → KPI Monitor lineage graph. | No |
| `GET/POST/DELETE /api/spaces` | Authenticated / Admin | Lists, creates, or deletes scoped Genie domain workspaces (`space_id`). | No |
| `GET/POST/DELETE /api/dashboards` | Authenticated Users | Manages Lakeview-style multi-widget dashboards, pinned widgets, and live SQL refresh. | No |
| `GET/POST /api/config/connectors` | Administrators | Lists and registers multi-cloud lakehouse connectors (`sqlite`, `databricks`, `postgresql`, `snowflake`, `bigquery`). | No |
| `POST /api/jobs/deep-analysis` | Authenticated Users | Submits an async Deep Analysis job to `DistributedTaskQueue` and returns `job_id`. | **Yes** |
| `GET /api/jobs/{job_id}` | Authenticated Users | Polls status and result of an async Deep Analysis worker job. | No |
| `GET /api/config/ai-gateway` | Administrators | Returns Mosaic AI-style multi-provider gateway status, failover events, and per-tenant token/cost telemetry. | No |
| `GET /api/config/schema-drift` | Administrators | Diffs live DB tables/columns against `semantic_layer.yaml` to detect breaking schema drift. | No |
| `GET /api/config/data-quality` | Administrators | Profiles row counts and NULL-rate alerts across semantic layer tables. | No |
| `GET /api/health` | Public | Kubernetes/Docker liveness probe (`{"status": "ok"}`). | No |
| `GET /api/ready` | Public | Readiness probe verifying DB connectivity, cache, and Audit Ledger integrity. | No |
| `PATCH /api/dashboards/{id}/visibility` | Authenticated Users | Updates dashboard visibility (`private`, `shared`, `public`) and broadcasts to WS viewers. | No |
| `WS /ws/dashboards/{id}` | Authenticated Users | Real-time WebSocket room broadcasting widget add/remove/refresh events to viewers. | No |
