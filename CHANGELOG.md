# Changelog

All notable changes to the **Enterprise EHR NL2SQL & Genie Data Intelligence Platform** are documented in this file.

## [1.0.0] - 2026-12-15 (GA Release)

### Highlights
- **Semantic Ontology & Genie Agents (`v27`)**: Domain ontology (`is_a` hierarchies, synonyms, value mappings, clinical axioms), value grounding, Genie clarification/assumptions/follow-ups/deep analysis, persistent vector few-shot library, semantic auto-discovery, live SSE streaming, visual ontology graph, audit verification daemon, KPI monitors, and Executive Brief (`.md`) export.
- **Unity Catalog–Style Governance & OIDC/SSO (`v28`)**: SQL AST ABAC pushdown (`sqlglot`), enterprise OIDC/JWKS (`RS256`/`HS256`) SSO with IdP group-to-RBAC mapping, catalog sensitivity tags (`PHI`/`PII`/`Financial`), and interactive Catalog Lineage Graph.
- **Scoped Genie Spaces & Lakeview Dashboards (`v29`, `v34`, `v37`)**: Domain-scoped Genie Spaces (`All Domains`, `Clinical Operations`, `Pharmacy & Safety`), Lakeview multi-widget dashboards with Chart.js visualizations, KPI stat cards, widget filter bar, 30s auto-refresh, unified webhook alerting (`ALERT_WEBHOOK_URL`), dashboard visibility (`private`/`shared`/`public`), shareable links, and real-time WebSocket collaboration (`/ws/dashboards/{id}`).
- **Multi-Cloud Federation & Async Worker Queue (`v30`)**: Connector registry (`sqlite`, `databricks`, `postgresql`, `snowflake`, `bigquery`), DuckDB/SQLite-memory federated compute engine, and async deep-analysis job queue (`/api/jobs/*`).
- **Mosaic AI Gateway & Hybrid RAG (`v31`, `v33`, `v35`)**: Multi-provider failover gateway (`sarvam` -> `openai` -> `gemini` -> `anthropic` -> `ollama` -> `mock`), per-tenant token/cost telemetry & daily quota enforcement (`429`), RRF hybrid search, benchmark eval trends, and Admin AI Ops & Connectors UI (`#tab-ai-ops`).
- **Lakehouse Monitoring (`v32`)**: Automated schema drift detection (`/api/config/schema-drift`), data quality profiling (`/api/config/data-quality`), and webhook alerts on drift or KPI breaches.
- **Cloud-Native Production Packaging (`v35`, `v36`, `v38`)**: Docker & `docker-compose.yml` stack, `/api/health`, `/api/ready`, `/api/version` probes, Kubernetes Helm chart (`deploy/helm/nl2sql/`), Terraform IaC (`deploy/terraform/`), CI/CD benchmark gate (`.github/workflows/ci.yml`), and canonical `VERSION` (`1.0.0`) + release checklist (`docs/RELEASE_CHECKLIST.md`).
