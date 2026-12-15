# Version History & Releases

This document tracks the feature additions, database routing, model integrations, and caching changes across different development branches.

---

## [v38_release_v1_consolidation](#v38_release_v1_consolidation) (Current Active Branch)
*   **Release Focus**: Release Phase 3 — `v1.0.0` GA Release Consolidation, Versioned Capabilities API, Changelog & Production Checklist.
*   **Canonical Versioning (`VERSION`, `backend/app.py`)**: Added root `VERSION` (`1.0.0`) aligned with `deploy/helm/nl2sql/Chart.yaml`, wired `APP_VERSION` into FastAPI app metadata and `GET /api/health`, and added `GET /api/version` returning the platform version and enabled v1.0.0 enterprise capabilities.
*   **Release Documentation (`CHANGELOG.md`, `docs/RELEASE_CHECKLIST.md`, `README.md`)**: Added `v1.0.0` GA Changelog, production readiness runbook, and updated top-level `README.md`.
*   **Verification**: Consolidated unit & API test suite (`tests/test_release_phase3_v1.py`) verifying version alignment, `/api/version`, `/api/health`, `/api/ready`, and release documentation.

## [v37_collaborative_dashboards_ws](#v37_collaborative_dashboards_ws)
*   **Release Focus**: Release Phase 2 — Real-Time Collaborative Dashboards (WebSockets) & Sharing.
*   **WebSocket Broadcast Hub (`backend/ws_hub.py`, `backend/app.py`)**: Added `DashboardWSHub` and `@app.websocket("/ws/dashboards/{dashboard_id}")` broadcasting live `widget_added`, `widget_removed`, `dashboard_refreshed`, and `visibility_changed` events to all active viewers.
*   **Dashboard Visibility & Sharing (`backend/dashboards.py`, `frontend/`)**: Added `visibility` (`private` | `shared` | `public`) via `PATCH /api/dashboards/{id}/visibility`, **Share** link copy button (`#share-dashboard-btn`), and live WebSocket auto-sync (`#dashboard-ws-status`) in `#dashboards-overlay`.
*   **Verification**: 103 unit tests passed (including `tests/test_release_phase2_ws.py`) and Selenium E2E `test_34_release_phase2_collaborative_dashboards` verified with screenshot `36_Collaborative_Dashboards_WS.png`.

## [v36_k8s_helm_and_terraform](#v36_k8s_helm_and_terraform)
*   **Release Focus**: Release Phase 1 — Kubernetes Helm Chart & Terraform Infrastructure-as-Code.
*   **Helm Chart (`deploy/helm/nl2sql/`)**: Added `Chart.yaml`, `values.yaml`, backend/frontend Deployments (wired to `/api/health` and `/api/ready` probes), ClusterIP Services, HorizontalPodAutoscaler (`hpa.yaml`), and Ingress (`ingress.yaml`).
*   **Terraform IaC (`deploy/terraform/`)**: Added `main.tf`, `variables.tf`, and `outputs.tf` for namespace provisioning, Kubernetes Secret bindings (`JWT_SECRET_KEY`, `OIDC_ISSUER`, `ALERT_WEBHOOK_URL`), and Helm release deployment.
*   **Verification**: 102 unit tests passed (including `tests/test_release_phase1_infra.py`).

## [v35_production_packaging_and_quotas](#v35_production_packaging_and_quotas)
*   **Release Focus**: Maturity Phase 3 — Production Packaging (Docker), Health Probes & Per-Tenant Token Quotas.
*   **Per-Tenant Token Quotas (`backend/llm_gateway.py`, `backend/app.py`)**: Added `ModelGateway.check_quota()` (`TENANT_DAILY_TOKEN_QUOTA`) enforced in `/api/query` with HTTP `429` protection.
*   **Health & Readiness Probes (`backend/app.py`)**: Added `GET /api/health` (liveness) and `GET /api/ready` (DB pool, cache, and Audit Ledger integrity readiness).
*   **Docker Production Stack (`Dockerfile`, `docker-compose.yml`, `.dockerignore`)**: Added containerized FastAPI backend, Nginx frontend, and Redis cache stack with healthchecks.
*   **Verification**: 100 unit tests passed (including `tests/test_maturity_phase3.py`).

## [v34_visual_dashboards_and_alerting](#v34_visual_dashboards_and_alerting)
*   **Release Focus**: Maturity Phase 2 — Visual Lakeview Dashboards (Chart.js + KPI Stat Cards) & Unified Webhook Alerting.
*   **Visual Lakeview Dashboards (`frontend/index.html`, `frontend/app.js`)**: Upgraded `renderSelectedDashboard()` to render Chart.js Bar/Line charts for multi-row numeric datasets and KPI Stat Cards (`.dashboard-kpi-stat`) for single-value metrics, plus a widget filter bar (`#dashboard-widget-filter`) and 30s Auto-Refresh toggle (`#dashboard-autorefresh-toggle`).
*   **Unified Webhook Alerting (`backend/governance_daemon.py`, `backend/lakehouse_monitor.py`)**: Added `dispatch_alert_webhook()` (`ALERT_WEBHOOK_URL`) triggered automatically on KPI threshold breaches and Lakehouse schema drift detections.
*   **Verification**: 97 unit tests passed (including `tests/test_maturity_phase2.py`) and Selenium E2E `test_33_maturity_phase2_visual_dashboards_and_alerting` verified with screenshot `35_Visual_Lakeview_Dashboard_Charts.png`.

## [v33_core_gateway_and_ui_wiring](#v33_core_gateway_and_ui_wiring)
*   **Release Focus**: Maturity Phase 1 — Core `ModelGateway` & Hybrid RAG Wiring + Admin AI Ops & Connectors UI.
*   **Core Integration (`backend/agent.py`, `backend/app.py`)**: Wired `ModelGateway` into `EHRQueryAgent` to record live per-tenant token/cost telemetry on every query, and switched `retrieve_schema_node` to `MetadataRAG.retrieve_tables_hybrid()` (RRF).
*   **Admin AI Ops & Connectors UI (`frontend/index.html`, `frontend/app.js`)**: Added `#tab-ai-ops` in the Semantic Configurator displaying provider chain status, per-tenant token/cost telemetry, and multi-cloud connector registration.
*   **Verification**: 95 unit tests passed (including `tests/test_maturity_phase1.py`) and Selenium E2E `test_32_maturity_phase1_ai_ops_and_connectors` verified with screenshot `34_AI_Ops_and_Connectors_UI.png`.

## [v32_lakehouse_monitoring_and_drift](#v32_lakehouse_monitoring_and_drift)
*   **Release Focus**: Phase 5 — Lakehouse Monitoring, Automated Schema Drift Detection, and Data Quality Profiling.
*   **Lakehouse Monitor (`backend/lakehouse_monitor.py`, `backend/app.py`, `frontend/`)**: Added `LakehouseMonitor.detect_schema_drift()` (diffing live DB schemas against `semantic_layer.yaml`) and `check_data_quality()` (row counts & PK NULL-rate profiling), exposed at `GET /api/config/schema-drift` and `GET /api/config/data-quality`, plus the **Schema Drift & Quality** UI panel in the KPI Monitors tab.
*   **Verification**: 94 unit tests passed (including `tests/test_phase5_lakehouse_monitoring.py`) and Selenium E2E `test_31_phase5_lakehouse_drift_and_quality` verified with screenshot `33_Lakehouse_Drift_and_Quality.png`.

## [v31_mosaic_gateway_and_hybrid_rag](#v31_mosaic_gateway_and_hybrid_rag)
*   **Release Focus**: Phase 4 — Mosaic AI Gateway, Hybrid Vector Search (RRF), and Live Eval Trends.
*   **Hybrid Vector Search (`backend/vector_store.py`, `backend/metadata_rag.py`)**: Added `PersistentVectorStore.reciprocal_rank_fusion()` and `MetadataRAG.retrieve_tables_hybrid()` combining lexical TF-IDF/BM25 and dense vector rankings.
*   **Multi-Provider AI Gateway (`backend/llm_gateway.py`, `backend/app.py`)**: Added `ModelGateway` with provider chain failover (`sarvam` → `openai` → `gemini` → `anthropic` → `ollama` → `mock`), per-tenant token/cost telemetry, and `GET /api/config/ai-gateway`.
*   **Live Eval Trends (`backend/benchmarks.py`)**: Added `GenieBenchmarkRunner.get_eval_trends()` tracking historical benchmark accuracy across runs.
*   **Verification**: 92 unit tests passed (including `tests/test_phase4_mosaic_hybrid_rag.py`).

## [v30_duckdb_federation_and_connectors](#v30_duckdb_federation_and_connectors)
*   **Release Focus**: Phase 3 — DuckDB Federated Compute Engine, Multi-Cloud Connector Registry, and Distributed Worker Queue.
*   **Multi-Cloud Connector Registry (`backend/connectors.py`, `backend/app.py`)**: Added `ConnectorRegistry` supporting `sqlite`, `databricks`, `postgresql`, `snowflake`, and `bigquery`, exposed via `GET/POST /api/config/connectors`.
*   **Federated Compute Engine (`backend/federated_engine.py`)**: Added `FederatedComputeEngine` using DuckDB (with automatic SQLite in-memory relational fallback) for cross-DB SQL joins, `GROUP BY`, and aggregations.
*   **Distributed Worker Queue (`backend/worker.py`, `backend/app.py`)**: Added `DistributedTaskQueue` and async job endpoints `POST /api/jobs/deep-analysis` and `GET /api/jobs/{job_id}`.
*   **Verification**: 89 unit tests passed (including `tests/test_phase3_federation_connectors.py` and all `test_federated_*` tests).

## [v29_genie_spaces_and_dashboards](#v29_genie_spaces_and_dashboards)
*   **Release Focus**: Phase 2 — Scoped Genie Spaces & Lakeview Multi-Widget Dashboards.
*   **Scoped Genie Spaces (`backend/spaces.py`, `backend/agent.py`, `backend/app.py`, `frontend/`)**: Added `GenieSpaceManager` (`spaces.db`) with pre-seeded domain workspaces (`All Domains`, `Clinical Operations`, `Pharmacy & Safety`), `GET/POST/DELETE /api/spaces`, `space_id` schema scoping, and `#genie-space-select` header dropdown.
*   **Lakeview Multi-Widget Dashboards (`backend/dashboards.py`, `backend/app.py`, `frontend/`)**: Added `DashboardManager` (`dashboards.db`), `/api/dashboards*` CRUD + refresh endpoints, **Pin to Dashboard** button on chat result cards, and the **Lakeview Dashboards** modal (`#dashboards-overlay`).
*   **Verification**: 86 unit tests passed (including `tests/test_phase2_spaces_dashboards.py`) and Selenium E2E `test_30_phase2_genie_spaces_and_dashboards` verified with screenshot `32_Genie_Spaces_and_Dashboards.png`.

## [v28_sql_abac_pushdown_and_oidc](#v28_sql_abac_pushdown_and_oidc)
*   **Release Focus**: Unity Catalog–Style SQL AST ABAC Pushdown, Enterprise OIDC/SSO Auth, and Catalog Lineage & Sensitivity Tags.
*   **SQL AST ABAC Pushdown (`backend/sql_governance.py`, `backend/agent.py`)**: Added `SQLGovernanceRewriter.rewrite_for_abac()` using `sqlglot` to inject row-level `WHERE` predicates into SQL ASTs *before* execution so aggregates (`COUNT`, `SUM`, `AVG`) obey ABAC policies.
*   **Enterprise OIDC / SSO (`backend/auth.py`, `backend/app.py`)**: Added `validate_oidc_token()` (JWKS `RS256` & `HS256` support, IdP group-to-RBAC mapping) and `GET /api/auth/sso-config` with transparent fallback to local JWT auth.
*   **Catalog Sensitivity Tags & Lineage Graph (`backend/semantic_layer.yaml`, `backend/app.py`, `frontend/`)**: Added `PHI`/`PII`/`Financial` tags to entities, exposed `GET /api/config/lineage-graph`, and added **Catalog Lineage** UI inside the Audit Logs tab.
*   **Verification**: 84 unit tests passed (including `tests/test_phase1_uc_governance.py`) and Selenium E2E `test_29_phase1_uc_governance_and_lineage` verified with screenshot `31_UC_Governance_Lineage_Graph.png`.

## [v29_phase2_phase3_production_and_proactive_bi](#v29_phase2_phase3_production_and_proactive_bi)
*   **Release Focus**: Phase 2 (Production Automation & Distributed Scale) and Phase 3 (Analyst Collaboration & Proactive BI).
*   **FastAPI `lifespan` Governance Scheduler (`backend/app.py`, `backend/governance_daemon.py`)**: Automatically starts `AuditVerificationDaemon` and `KPIMonitorService` background loops on server boot (when `TESTING` is false) and exposes `GET /api/config/scheduler-status`.
*   **Pluggable External Vector DB Adapter (`backend/vector_store.py`)**: Added `VECTOR_STORE_BACKEND` (`sqlite` default, optional `chroma` / `qdrant` with graceful SQLite fallback) and `get_backend_info()`.
*   **CI/CD & Benchmark Regression Gate (`.github/workflows/ci.yml`)**: Added GitHub Actions workflow running the full unit test suite and enforcing `GenieBenchmarkRunner` accuracy `>= 80%`.
*   **Pin as KPI Monitor & Executive Brief Export (`frontend/app.js`)**: Added one-click **Pin KPI** (`.pin-kpi-btn`) and **Export Brief (.md)** (`.export-brief-btn`) actions on chat result cards.
*   **Verification**: 81 unit tests passed (including `tests/test_phase2_phase3.py`) and Selenium E2E `test_28_phase2_phase3_pin_kpi_and_brief_export` verified with screenshot `30_Pin_KPI_and_Export_Brief.png`.

## [v28_phase1_ui_streaming_and_governance_parity](#v28_phase1_ui_streaming_and_governance_parity)
*   **Release Focus**: Phase 1 Frontend UI Parity — Live SSE Streaming, Visual Ontology Graph, Audit Daemon Scan UI, and KPI Monitors Management UI.
*   **Live SSE Query Streaming (`backend/app.py`, `frontend/`)**: Upgraded `POST /api/query/stream` to emit full policy-masked `complete` payloads and added the **Stream** toggle (`#sse-stream-toggle`) in `frontend/index.html` + `submitQuestion()` SSE reader in `frontend/app.js` showing real-time agent stage progress.
*   **Visual Ontology Graph (`frontend/app.js`, `frontend/index.html`)**: Added `renderOntologyVisualGraph()` rendering a pure-SVG `is_a` concept hierarchy & entity diagram above the Ontology JSON editor (`#ontology-visual-graph`).
*   **Audit Daemon & KPI Monitors UI (`frontend/app.js`, `frontend/index.html`)**: Added **Daemon Scan** (`#run-audit-daemon-scan-btn`) inside the Audit Logs tab and a full **KPI Monitors** tab (`#tab-kpi-monitors`) supporting creation, evaluation, threshold alerting, and deletion.
*   **Verification**: Verified via Selenium E2E `test_27_phase1_ui_streaming_kpi_and_ontology_graph` with screenshots `28_Visual_Ontology_Graph.png` and `29_KPI_Monitors_UI.png`.

## [v27_semantic_intelligence_and_vector_rag](#v27_semantic_intelligence_and_vector_rag)
*   **Release Focus**: Enterprise Persistent Vector Few-Shot Library & Automated Semantic Discovery (Metrics, Few-Shots, Synonyms).
*   **Persistent Vector Few-Shot Library (`backend/few_shot_library.py`, `backend/vector_store.py`)**: Integrated `FewShotLibrary` with `PersistentVectorStore` (`vector_index.db`) for content-hash-cached embeddings, TF-IDF vector persistence, and incremental `add_example()` ingestion.
*   **Semantic Intelligence Engine (`backend/semantic_discovery.py`)**: Mines `audit_ledger.db` and `query_feedback` using SQLGlot AST analysis to recommend Candidate Metrics, Candidate Few-Shot Examples, and Candidate Ontology Synonyms.
*   **Admin Discovery & Approval Workflow (`backend/app.py`, `frontend/`)**: Added `GET /api/config/discover-intelligence`, `POST /api/config/approve-candidate` (with hot-reload), and the **Intelligence** tab (`#tab-intelligence`) in the Semantic Configurator.
*   **Verification**: 78 unit tests passed (including `tests/test_semantic_intelligence.py`) and Selenium E2E `test_26_semantic_intelligence_tab` verified with screenshot `27_Semantic_Intelligence_Discovery.png`.

## [v26_enterprise_ontology_governance_and_streaming](#v26_enterprise_ontology_governance_and_streaming)
*   **Release Focus**: Interactive Ontology Editor, Live LLM Benchmark History, Dynamic Multi-Attribute ABAC & Salted Hashing, Tamper-Alert Audit Daemon, Scheduled KPI Monitors, Persistent Vector Store, and SSE Query Streaming.
*   **Interactive Ontology Editor & Live Benchmarks (`backend/app.py`, `backend/benchmarks.py`, `frontend/`)**: Added `POST /api/config/ontology` with hot-reload + Admin Configurator JSON editor tab (`#tab-ontology`), plus `run_live_llm` result-set verification and SQLite `benchmark_history` persistence (`backend/benchmarks.db`).
*   **Dynamic Row-Level ABAC & Salted Hashing (`backend/app.py`)**: Extended `apply_policy_masking` to support multi-attribute `attribute_matches` policies and deterministic salted SHA-256 `hash_sha256` column anonymization.
*   **Tamper-Alert Audit Daemon & Scheduled KPI Monitors (`backend/governance_daemon.py`)**: Added `AuditVerificationDaemon` (hash-chain integrity scanning + webhook alerting via `/api/config/audit-daemon/*`) and `KPIMonitorService` (SQL threshold monitors via `/api/config/kpi-monitors*`).
*   **Persistent Vector Index & SSE Streaming (`backend/vector_store.py`, `backend/app.py`)**: Added SQLite-backed `PersistentVectorStore` (`backend/vector_index.db`) and `POST /api/query/stream` Server-Sent Events endpoint.
*   **Verification**: 75 unit tests passed (including `tests/test_next_stages.py`) and Selenium E2E `test_25_ontology_editor_and_live_benchmark_ui` verified with screenshot `26_Ontology_Editor_UI.png`.

## [v25_ontology_and_genie_agents](#v25_ontology_and_genie_agents)
*   **Release Focus**: Domain Ontology Layer, Value Grounding, and Databricks Genie-Style Agent Capabilities.
*   **Domain Ontology Layer (`backend/ontology.py`, `backend/semantic_layer.yaml`)**: Adds `is_a` concept hierarchies (`InpatientEncounter` -> `Encounter`, `EmergencyEncounter` -> `Encounter`, `ChronicCondition` -> `Diagnosis`, `ActivePrescription` -> `Medication`, `ClinicalVitals` -> `Vital`), clinical/business synonyms, value-level semantic filters, and reusable clinical axioms (`High_Blood_Pressure`, `Low_Oxygen_Saturation`, `Obesity_Threshold`, `Unpaid_Balance`).
*   **Value / Entity Grounding (`backend/metadata_rag.py`)**: Indexes low-cardinality non-PII categorical values across tables (`department_name`, `specialty`, `encounter_type`, etc.) and boosts Metadata RAG retrieval using both ontology resolution and grounded DB values.
*   **Genie Agent Capabilities (`backend/genie_agents.py`, `backend/agent.py`)**:
    *   **Ambiguity Clarification**: Detects underspecified queries (e.g., `"top departments"`) and returns interactive clarification option chips before generating SQL.
    *   **Assumption Transparency**: Extracts plain-English interpretations (`"How I interpreted this"`) covering ontology concepts, axioms, value grounding, and row limits.
    *   **Proactive Follow-Ups**: Suggests 3 context-aware follow-up questions as clickable chips.
    *   **Multi-Step Deep Analysis**: Decomposes complex analytical questions into 2–3 sub-queries (`run_deep_research`) and synthesizes a unified report.
*   **Genie Benchmarks (`backend/benchmarks.py`)**: Adds `GET /api/config/benchmarks`, `POST /api/config/benchmarks/run`, and `GET /api/config/ontology` endpoints plus UI panels (Sidebar Ontology Inspector, Deep Analysis toggle, Benchmarks tab in Semantic Configurator).
*   **Verification**: Verified across 71 unit tests (including `tests/test_ontology_and_values.py` and `tests/test_genie_features.py`) and Selenium E2E tests (`test_23_ontology_sidebar_and_benchmarks`, `test_24_genie_clarification_and_deep_analysis`) with screenshots in `screenshots/`.

## [v24_chat_history_navigation](#v24_chat_history_navigation)
*   **Release Focus**: Collapsible Left Sidebar Chat History & Tabbed Navigation.
*   **Tabbed Sidebar Layout**: Replaces the header clock icon hover dropdown with a unified left sidebar containing two tabs: "Chats" (with a "New Chat" button and a session card list) and "Schema" (the database tables/columns browser).
*   **Rounded Card UI**: Redesigns chat session history items into rounded cards with active selection glow borders, timestamp labels, and ID tags.
*   **Test Suite Optimization**: Updates the E2E Selenium integration test suite (`test_selenium.py`) to navigate the sidebar tabs, and replaces presence checks with visibility checks to eliminate rendering race conditions.
*   **Verification**: 100% successful execution verified across all 72 pytest cases (54 unit tests and 18 E2E Selenium tests).

## [v23_conversational_memory](#v23_conversational_memory)
*   **Release Focus**: Federated Query Sub-Query Caching to reduce execution costs and network latency.
*   **Sub-Query Caching**: Caches decomposed query results for remote databases (like Snowflake or Databricks SQL Warehouses) using SQL statement hash keys.
*   **Dual SQLite/Redis Backend**: Supports both local SQLite (`sql_cache` table) and distributed Redis (`nl2sql:sql_cache:*` namespace) cache stores.
*   **Verification**: Verified via dedicated E2E unit tests ([test_federated_cache.py](tests/test_federated_cache.py)) asserting cache stores, hit validation, TTL expiration, and remote warehouse call bypasses.

## [v21_sarvam_federated_query_router](#v21_sarvam_federated_query_router)
*   **Release Focus**: Federated Query Virtualization across multiple SQLite/Cloud Databricks databases.
*   **Federated Join Engine**: Dynamically routes and decomposes queries involving local tables (e.g. `patients` in `db_local_ehr`) and remote tables (e.g. `encounters` in `db_remote_warehouse`), joining outcomes in-memory.
*   **Semi-Join Pushdown**: Optimizes remote scans by dynamically injecting candidate keys as an `IN` constraint to avoid loading massive database tables.
*   **Automated Validation**: Verified via dedicated unit tests (`test_federated_query.py`) and Selenium integration scenario (`test_17`) capturing visual E2E execution screenshots.

## [v20_visual_charting](#v20_visual_charting)
*   **Release Focus**: Dynamic Visual Charting & Graphing modal with customizable axis selector controls.
*   **Interactive Modal Integration**: Adds client-side Chart.js query result visualization (Bar, Line, Pie, and Doughnut charts) inside the dashboard, with automatically matching light/dark styling.
*   **Dynamic Data Scans**: Evaluates dataset numeric columns on the fly and presents a "Visualize Results" option to launch the interactive canvas dialog.
*   **Verification & Screenshots**: Incorporates automated Python unit tests validating datasets, and Selenium integration scenario (`test_18`) capturing E2E visual screenshots.

## [v19_sarvam_gitops_pr_sync](#v19_sarvam_gitops_pr_sync)
*   **Release Focus**: GitOps PR sync automation directly from the Semantic Configurator console UI.
*   **Version Control Integration**: Integrates active branch retrieval and remote git target branch mapping options. Shows alerts if GITHUB_TOKEN credentials are missing.
*   **Automated Pull Request Sync**: Stages, commits, and pushes configurations to the remote branch, opening a new Pull Request or updating an existing one via GitHub API call.
*   **UI Integration & E2E Validation**: Adds a tab content panel inside the configurator settings drawer, and validates rendering, loading, and screenshots via Selenium test run (`test_16`).

## [v18_sarvam_explain_cost_guardrails](#v18_sarvam_explain_cost_guardrails)
*   **Release Focus**: Explain-based cost safety query execution planners and DB optimizer checks.
*   **Query Cost Estimation**: Runs pre-execution checks using `EXPLAIN QUERY PLAN` on all generated SQL queries, blocking executions estimated to exceed safe thresholds.
*   **Bypass Groups RBAC**: Allows administrators to specify bypass groups (e.g. `doctor` role added to the `HighPerformanceQueryGroup`) that circumvent scan bounds.
*   **Selenium Timing Race Fixes**: Resolves timing race issues in Selenium testing when switching roles and hot-reloading.

## [v17_vector_metadata_rag](#v17_vector_metadata_rag)
*   **Release Focus**: Dense Vector-based Metadata RAG for scalable table schema lookup.
*   **Vector Search & Caching**: Transitioned table schema search from keyword matching to dense vector embeddings (`text-embedding-3-small`). Embeds all schemas on startup, caching them in memory for sub-millisecond retrieval latency.
*   **Local TF-IDF Fallback**: Preserves offline compatibility by falling back to local TF-IDF Cosine similarity math if OpenAI API key is missing or request fails.
*   **UI Integration & E2E Validation**: Displays matched tables as badges inside the Token & Latency Details drawer. Verified via Selenium automated testing (`test_13`).

## [v16_dynamic_few_shot_rag](#v16_dynamic_few_shot_rag)
*   **Release Focus**: Dynamic Few-Shot RAG Query Library using embedding-based similarity matches.
*   **Semantic Few-Shot Matcher**: Matches clinical questions against a local library of curated few-shot examples using embeddings to find the most relevant context.
*   **UI Library view**: Allows admins to view the few-shot query library dynamically.

## [v15_immutable_audit_ledger](#v15_immutable_audit_ledger)
*   **Release Focus**: HIPAA-compliant immutable audit logs.
*   **Cryptographic Chain**: Pairs all queries with a SHA-256 hash chaining mechanism ensuring data query audit logs are tamper-evident.
*   **Admin Logs Verification UI**: Visual ledger log browser and chain integrity verification endpoint.

## [v14_ast_safety_parser](#v14_ast_safety_parser)
*   **Release Focus**: Abstract Syntax Tree (AST) query structure parser for database write safety.
*   **SQLGlot Validation**: Validates query structures against a safe-AST schema validator, explicitly blocking modifications.

## [v13_sarvam_interactive_semantic_builder](#v13_sarvam_interactive_semantic_builder)
*   **Release Focus**: Interactive Configurator Editor V2.
*   **Auto-Discovery Integration**: Automatically parses schema relations and infers column classification rules from active DB.
*   **JSON Config Import/Export**: Enables visual layout backups and migrations.
*   **Metrics Compiler Checks**: Implements client-side dry-run test formula compiles.

## [v12_sarvam_semantic_layer_editor](#v12_sarvam_semantic_layer_editor)
*   **Release Focus**: Baseline config editor console endpoints.

---

## [v11_sarvam_metadata_rag](#v11_sarvam_metadata_rag) (Current Branch)
*   **Release Focus**: Metadata RAG & Large-Scale Schema Reflection.
*   **Scalable Schema Reflection**: Replaces global listing and parsing of all database schemas with a dynamic `retrieve_schema_node` utilizing a custom `MetadataRAG` system. Ensures the agent scales gracefully to schemas with thousands of tables.
*   **TF-IDF & Cosine Similarity Matcher**: Implements indexing of table names, columns, semantic entities, relationships, and metrics, combined with custom singular/plural stemming.
*   **Relational Semantic Expansion**: Integrates graph-based boosting to automatically pull in connected parent/child tables (e.g. `patients`) when related tables (e.g. `medications`, `vitals`) score highly.
*   **API & UI Integration**: Returns `retrieved_tables` list in query JSON responses (including cache hits/misses) and displays them as monospace purple badges under the Token & Latency Details panel.

---

## [v10_sarvam_selenium_tests](#v10_sarvam_selenium_tests)
*   **Release Focus**: End-to-End Automated Integration Test Suite using Selenium WebDriver.
*   **Headless Execution**: Runs E2E integration test suite in `backend/test_selenium.py` using Chrome in `--headless` mode, ensuring full compatibility with CI/CD and CLI-only environments.
*   **Test Cases**: Validates E2E functionality across 9 separate test scenarios:
    1. JWT Authentication Overlay (invalid login validation).
    2. Role-Based Access Control UI (Role Badge display).
    3. Interactive Schema Sidebar Browser (clicking tables to inject in search input).
    4. Collapsible Sidebar Panel (local storage state persistence and transitions).
    5. Theme Switcher (data-theme toggling and persistence).
    6. Dynamic Query execution and caching (standard Cache hit badge).
    7. Query Lineage Audit Logs (extraction and rendering of lineage source table badges).
    8. RLHF Expert SQL Overrides (override persistence and green Expert Approved badge).
    9. HIPAA Compliance & PII Masking (dynamic name column masking and lock icons for Researcher role).
*   **Automation Harness**: Automatically manages FastAPI backend uvicorn and frontend server lifecycles, polls endpoints to verify readiness, clears the database cache before runs to maintain isolation, and captures failure screenshots.

---

## [v7_sarvam_enterprise_suite](#v7_sarvam_enterprise_suite)
*   **Release Focus**: Decoupled Semantic Layer, Decoupled Prompt Library, Cost-Aware Execution Planner, Federated Querying, Lineage-Backed Audit Trails, and Expert Override (RLHF) Loop.
*   **Semantic Layer**: Integrates a `semantic_layer.yaml` mapping business metrics and entities (e.g. "patient summary counts") to database columns and tables. Pre-compiles logical definitions into LLM context prompts, ensuring generated SQL queries align with organizational metrics.
*   **Decoupled Prompt Library**: Extracts hardcoded LLM prompts from Python agent code into parameterizable flat text files under `backend/prompts/` (e.g. `sql_generation.txt`, `summarization.txt`). Managed by a dynamic `PromptLibrary` loader, this allows easily adapting the agent core to other business domains by simply switching the text templates.
*   **Cost-Aware Execution Planner**: Intercepts expensive queries by analyzing SQLite/Databricks query execution plans (`EXPLAIN`). Blocks Cartesian products or high-cost scans before execution, preventing database overloading.
*   **Federated Querying**: Implements a router to handle distributed queries, dynamically joining local SQLite tables (e.g., patient metadata) with simulated remote Databricks SQL Warehouse tables.
*   **Lineage-Backed Audit Trails**: Automatically parses generated SQL to extract table/column dependencies, joins, and filters. Visualizes query lineage pathways in the frontend, providing clinical compliance tracking.
*   **Expert Override (RLHF) Loop**: Allows administrators/analysts to suggest SQL query corrections. Persists analyst-approved queries in a localized SQLite database (`cache.db`), immediately serving corrected SQL on match and showcasing an "Expert Approved" badge.

---

## [v6_sarvam_auth_api](#v6_sarvam_auth_api)
*   **Release Focus**: JWT OAuth2 authentication, endpoint rate-limiting, restricted CORS access whitelists, input constraint filters, and glassmorphic login overlays.
*   **JWT OAuth2 Authentication**: Implements bearer-token validation (`HS256`) protecting database metadata reflection and query generation endpoints. Decodes and verifies token signatures and expirations locally.
*   **Endpoint Rate-Limiting**: Integrates `slowapi` to restrict access burst frequency (5/min login, 15/min query, 30/min schema metadata) to mitigate denial-of-service and token cost exhaustion.
*   **Restricted CORS & Whitelisting**: Transitioned backend CORS configuration from global wildcard (`*`) to comma-separated domains loaded via `ALLOWED_ORIGINS` in `.env`.
*   **Query Input Constraints**: Hardens the query handler by validating and rejecting questions exceeding 500 characters to protect LLM contexts.
*   **Glassmorphic Login UX**: Implements client-side session redirection logic and a password entry card overlay fully integrated into the existing dark/light theme switchers.

---

## [v5_sarvam_sql_guardrails](#v5_sarvam_sql_guardrails)
*   **Release Focus**: SQL security guardrails, read-only engine hardening, query limit constraints, safe error handling, and unified Databricks/SQLite compatibility.
*   **SQL Safety Auditor**: Introduces a regex-based pre-execution audit block (`audit_sql_query`) to intercept write, drop, or schema alteration keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, etc.) outside SQL string literals. Applicable to both SQLite and Databricks.
*   **Read-Only Engine Hardening**: Configures SQLite database connections using URI parameters (`mode=ro` with `uri=True`) to block modifications at the database engine level, raising engine-level `OperationalError` upon write attempts.
*   **Default SELECT Query Limits**: Automatically wraps `SELECT` queries missing `LIMIT` constraints with a default `LIMIT 100` boundary to protect server memory and browser rendering performance. Fully compatible with Databricks SQL.
*   **Safe Error Handling & Graph Routing**: Catches security exceptions, SQLite engine write errors, and Databricks database permission violations (`Permission denied`, `does not have privilege`, `UNAUTHORIZED`) within the graph, bypasses LLM summarization, and instantly routes to returning a structured static security warning.

---

## [v4_sarvam_enhanced_agent](#v4_sarvam_enhanced_agent)
*   **Release Focus**: Self-healing agent loops, clinical summaries, latency metrics, interactive schema browser, and syntax highlighting.
*   **Self-Healing Loop**: Tracks query failures using a custom `AgentState` retry counter. If SQL execution fails, the agent routes back to the LLM with error context to heal the syntax automatically.
*   **Conversational Summaries**: Adds a `summarize_results` node to synthesize raw table outcomes into natural language clinical summaries.
*   **Performance Tracking**: Computes millisecond database latencies, showing real-time latencies on-screen.
*   **Stage Latency Breakdown**: Displays detailed segment-level latency metrics (cache retrieval, schema reflection, SQL generation, database query execution, and conversational summarization) formatted to exactly 2 decimal places within a collapsible statistics panel.
*   **Hover Info Tooltips**: Uses high-performance pure-CSS hover tooltips next to main and stage latencies, showing contextual explanations on hover using FontAwesome info icons.
*   **Agent Execution Context**: Displays the active LLM Model Engine and the number of Self-Healing SQL query retries in both the main metadata bar and the expanded token stats details panel.
*   **Interactive Sidebar**: Clicking any sidebar table or column appends it directly to the chat input and focuses it.
*   **SQL Syntax Highlighting**: Custom regex SQL tokenizer dynamically colors keywords, strings, and integers for maximum readability.

---

## [v3_sarvam_redis_cache](#v3_sarvam_redis_cache)
*   **Release Focus**: Production-ready hybrid query caching, cost-savings visuals, and UI theme controls.
*   **Database Engine**: Works on both local SQLite and remote Databricks SQL Warehouse.
*   **Caching Layer**:
    *   Dynamic checking for `REDIS_URL` in the environment.
    *   If active, boots distributed **Redis** caching to speed up recurring queries and save execution costs.
    *   Cascades automatically back to a local programmatically-evicted **SQLite** cache if Redis is unconfigured or offline.
*   **Token Savings Visuals**: API responses flag `"cached": True` on hits, updating the UI panel to green highlights, listing saved token metrics, and displaying a cost-saving notification banner.
*   **Theme Switcher Controls**: Dynamic Light and Dark themes with full support for glassmorphic elements and local storage theme persistence.
*   **Dependencies**: Added `redis==5.0.4`.

---

## [v2_sarvam_databricks_sql](#v2_sarvam_databricks_sql)
*   **Release Focus**: Cloud-scale remote database connections.
*   **Database Engine**: Integrates a dynamic DB Router that boots a remote **Databricks SQL Warehouse** connection if credentials (`DATABRICKS_HOST`, `DATABRICKS_TOKEN`, and `DATABRICKS_HTTP_PATH`) are present in `.env`.
*   **Fallback**: Dynamically falls back to local SQLite database ([backend/ehr_data.db](backend/ehr_data.db)) if credentials are left blank.
*   **Dependencies**: Added `databricks-sqlalchemy==2.0.9`.

---

## [v1_sarvam_local_sql](#v1_sarvam_local_sql)
*   **Release Focus**: Baseline EHR Agentic NL2SQL implementation.
*   **Database Engine**: Single-node SQLite database ([backend/ehr_data.db](backend/ehr_data.db)).
*   **Model Router**: Implements the core LangGraph sequential pipeline (`list_tables` -> `get_schema` -> `generate_query` -> `execute_query`). Primary generation runs on Sarvam AI (`sarvam-105b`) when `SARVAM_API_KEY` is present, with backup fallback to OpenAI (`gpt-4o-mini`).
