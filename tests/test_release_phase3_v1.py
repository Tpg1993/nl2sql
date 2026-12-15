import os
from pathlib import Path
from fastapi.testclient import TestClient

os.environ["TESTING"] = "1"
from backend.app import app  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent


def test_version_file_and_helm_alignment():
    version_file = ROOT / "VERSION"
    assert version_file.exists()
    version = version_file.read_text(encoding="utf-8").strip()
    assert version == "1.0.0"

    chart_yaml = (ROOT / "deploy" / "helm" / "nl2sql" / "Chart.yaml").read_text(encoding="utf-8")
    assert "version: 1.0.0" in chart_yaml
    assert 'appVersion: "1.0.0"' in chart_yaml


def test_release_docs_exist():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [1.0.0]" in changelog

    checklist = (ROOT / "docs" / "RELEASE_CHECKLIST.md").read_text(encoding="utf-8")
    assert "Release 1.0.0 Production Readiness Checklist" in checklist


def test_health_and_version_endpoints():
    with TestClient(app) as client:
        health_res = client.get("/api/health")
        assert health_res.status_code == 200
        assert health_res.json() == {"status": "ok", "version": "1.0.0"}

        ver_res = client.get("/api/version")
        assert ver_res.status_code == 200
        data = ver_res.json()
        assert data["version"] == "1.0.0"
        assert data["release"] == "v1.0.0"
        for cap in (
            "ontology_layer",
            "genie_spaces",
            "sql_abac_pushdown",
            "oidc_sso",
            "federated_duckdb",
            "mosaic_ai_gateway",
            "hybrid_rag_rrf",
            "lakehouse_monitoring",
            "visual_dashboards_ws",
            "k8s_helm_terraform",
        ):
            assert cap in data["capabilities"]
