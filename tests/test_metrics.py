"""Tests unitaires de l'instrumentation Prometheus sur les 3 microservices."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.microservices.analyse.main import create_analyse_app
from app.microservices.collecte.main import create_collecte_app
from app.microservices.gestion.main import create_gestion_app
from app.services.metrics import (
    record_clustering_metrics,
    record_collection,
    record_rag_metrics,
    record_summary,
    update_circuit_breaker_metric,
    update_db_counts,
)


def _settings_mem(tmp_path: Path) -> Settings:
    return Settings(
        database_url="sqlite:///:memory:",
        chroma_persist_dir=str(tmp_path / "chroma"),
        mlflow_enabled=False,
        jwt_secret_key="test-secret-key-for-prometheus-metrics-tests",
    )


def test_gestion_exposes_public_prometheus_metrics(tmp_path: Path) -> None:
    app = create_gestion_app(settings_provider=lambda: _settings_mem(tmp_path))
    client = TestClient(app)

    # /api/health génère une métrique HTTP avant de lire /metrics
    health = client.get("/api/health")
    assert health.status_code == 200

    # /metrics doit rester accessible publiquement (sans Bearer) pour Prometheus
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "text/plain" in resp.headers["content-type"]

    body = resp.text
    assert "scipulse_http_requests_total" in body
    assert 'service="gestion"' in body
    assert 'endpoint="/api/health"' in body
    assert "scipulse_http_request_duration_seconds_bucket" in body
    assert "scipulse_db_articles_total" in body


def test_collecte_and_analyse_expose_prometheus_metrics(tmp_path: Path) -> None:
    settings = _settings_mem(tmp_path)
    collecte_client = TestClient(create_collecte_app(settings_provider=lambda: settings))
    analyse_client = TestClient(create_analyse_app(settings_provider=lambda: settings))

    assert collecte_client.get("/collecte/health").status_code == 200
    assert analyse_client.get("/analyse/health").status_code == 200

    c_metrics = collecte_client.get("/metrics")
    a_metrics = analyse_client.get("/metrics")

    assert c_metrics.status_code == 200
    assert 'service="collecte"' in c_metrics.text
    assert a_metrics.status_code == 200
    assert 'service="analyse"' in a_metrics.text


def test_business_metrics_and_grafana_dashboard_json_valid(tmp_path: Path) -> None:
    record_collection(inserted=3, duplicates=1)
    record_summary("cache")
    record_summary("llm")
    update_db_counts(12, 10)
    record_clustering_metrics(3, 0.42)
    record_rag_metrics(verified_citations=8, removed_citations=1)
    update_circuit_breaker_metric("collecte", "closed")
    update_circuit_breaker_metric("analyse", "open")

    app = create_gestion_app(settings_provider=lambda: _settings_mem(tmp_path))
    client = TestClient(app)
    body = client.get("/metrics").text

    assert "scipulse_articles_collected_total" in body
    assert "scipulse_summaries_total" in body
    assert "scipulse_clustering_silhouette_score 0.42" in body
    assert "scipulse_rag_citations_verified 8.0" in body
    assert 'scipulse_circuit_breaker_state{target_service="analyse"} 2.0' in body

    # Vérifie que le dashboard Grafana provisionné est un JSON valide
    dashboard_path = Path("monitoring/grafana/provisioning/dashboards/scipulse_overview.json")
    assert dashboard_path.exists()
    data = json.loads(dashboard_path.read_text(encoding="utf-8"))
    assert data["uid"] == "scipulse-observability"
    assert len(data["panels"]) >= 10
