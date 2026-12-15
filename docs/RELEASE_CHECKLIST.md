# Release 1.0.0 Production Readiness Checklist

Use this checklist before promoting `v1.0.0` to a production environment.

## 1. Security & Identity
- [ ] Set a strong, unique `JWT_SECRET_KEY` via Kubernetes Secret / Terraform variables (never rely on dev defaults).
- [ ] Configure `OIDC_ISSUER`, `OIDC_CLIENT_ID`, and `OIDC_JWKS_URI` (or `OIDC_AUDIENCE`) for enterprise SSO and verify `GET /api/auth/sso-config`.
- [ ] Restrict `ALLOWED_ORIGINS` to production frontend domain(s).
- [ ] Verify ABAC tenant/role attributes and sensitivity tags (`PHI`/`PII`/`Financial`) in `backend/semantic_layer.yaml`.

## 2. AI Gateway, Quotas & Alerting
- [ ] Configure primary and fallback LLM provider credentials (`SARVAM_API_KEY`, `OPENAI_API_KEY`, etc.) and verify failover chain in `#tab-ai-ops` (`GET /api/config/ai-gateway`).
- [ ] Set `TENANT_DAILY_TOKEN_QUOTA` according to tenant SLA tiers.
- [ ] Configure `ALERT_WEBHOOK_URL` for KPI threshold breaches and Lakehouse schema drift alerts.

## 3. Infrastructure & Probes
- [ ] Validate `VERSION` (`1.0.0`), `deploy/helm/nl2sql/Chart.yaml` (`appVersion: "1.0.0"`), and `GET /api/version` match.
- [ ] Verify `GET /api/health` (liveness) and `GET /api/ready` (DB pool + tamper-evident Audit Ledger integrity) return `200 OK`.
- [ ] Run `helm lint deploy/helm/nl2sql` and `terraform validate` in `deploy/terraform` before applying to cluster.
- [ ] Confirm persistent volumes or external databases for `audit_ledger.db`, `dashboards.db`, `spaces.db`, `connectors.db`, and Redis cache.

## 4. Quality Gates
- [ ] Execute unit & API suite: `pytest tests/ --ignore=tests/test_selenium.py -v`.
- [ ] Execute Selenium E2E suite against running backend + frontend.
- [ ] Verify CI benchmark regression gate (`>= 80%` accuracy) passes on the release branch.
