"""Tests d'intégration des microservices (`gestion`, `collecte`, `analyse`) + HTTPX + aiobreaker."""

import json
from pathlib import Path
from typing import Optional

import chromadb
import httpx
from fastapi.testclient import TestClient

from app.collectors.base import BaseCollector
from app.config import Settings
from app.llm.base import BaseLLMProvider
from app.microservices.analyse.main import create_analyse_app
from app.microservices.collecte.main import create_collecte_app
from app.microservices.gestion.main import create_gestion_app
from app.microservices.http_client import ResilientServiceClient
from app.models.schemas import Article
from app.services.embedder import EmbedderService


class _FakeCollector(BaseCollector):
    source_name = "arxiv"

    def search(self, query: str, year_from: int, year_to: int, limit: int = 20) -> list[Article]:
        return [
            Article(
                id="arxiv:2601.55555",
                titre="Resilient Microservices for Scientific AI",
                auteurs=["Alice Martin"],
                annee=2026,
                source="arxiv",
                abstract="Using Traefik, HTTPX AsyncClient and aiobreaker for resilient AI pipelines.",
                url="https://arxiv.org/abs/2601.55555",
                mots_cles=["microservices", "aiobreaker"],
            )
        ]


class _FakeLLM(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self) -> None:
        super().__init__(model="gemini-3.5-flash-lite", backoff_factor=0.0)
        self.calls = 0

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        self.calls += 1
        if "cluster" in prompt.lower():
            return json.dumps(
                {
                    "nom_theme": "Microservices résilients pour l'IA",
                    "synthese": "Synthèse fusionnée citant [arxiv:2601.55555].",
                    "mots_cles": ["Traefik", "HTTPX", "aiobreaker"],
                }
            )
        return json.dumps(
            {
                "probleme": "Pannes en cascade entre services Python.",
                "methode": "Passerelle Traefik, HTTPX AsyncClient et circuit breaker aiobreaker.",
                "resultats": "Tolérance aux pannes et équilibrage de charge.",
                "limites": "Configuration Docker nécessaire.",
                "mots_cles": ["Traefik", "HTTPX", "aiobreaker"],
                "contribution_principale": "Architecture microservices résiliente pour la veille IA.",
            }
        )


def test_microservices_end_to_end_via_httpx_async_client(tmp_path: Path) -> None:
    """Vérifie la chaîne complète gestion -> collecte et gestion -> analyse via httpx.AsyncClient."""
    settings = Settings(
        database_url="sqlite:///:memory:",
        chroma_persist_dir=str(tmp_path / "chroma"),
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="fake-key",
        instance_name="test-instance",
        mlflow_enabled=False,
    )

    collecte_app = create_collecte_app(
        settings_provider=lambda: settings.model_copy(update={"instance_name": "collecte-replica-1"}),
        collectors_factory=lambda _: [_FakeCollector(backoff_factor=0.0)],
    )
    fake_llm = _FakeLLM()
    analyse_app = create_analyse_app(
        settings_provider=lambda: settings.model_copy(update={"instance_name": "analyse-1"}),
        llm_factory=lambda _: fake_llm,
    )

    collecte_client = ResilientServiceClient(
        service_name="collecte",
        base_url="http://collecte:8001",
        transport=httpx.ASGITransport(app=collecte_app),
        fail_max=2,
        reset_timeout_seconds=30,
    )
    analyse_client = ResilientServiceClient(
        service_name="analyse",
        base_url="http://analyse:8002",
        transport=httpx.ASGITransport(app=analyse_app),
        fail_max=2,
        reset_timeout_seconds=30,
    )

    test_embedder = EmbedderService(
        persist_dir=str(tmp_path / "chroma"),
        chroma_client=chromadb.PersistentClient(path=str(tmp_path / "chroma")),
        embedding_fn=lambda texts: [[1.0, 0.2, 0.1] for _ in texts],
    )

    gestion_app = create_gestion_app(
        settings_provider=lambda: settings.model_copy(update={"instance_name": "gestion-1"}),
        collecte_client=collecte_client,
        analyse_client=analyse_client,
        embedder_service=test_embedder,
    )
    client = TestClient(gestion_app)
    auth = client.post(
        "/api/auth/register",
        json={"email": "test@scipulse.ai", "full_name": "Test User", "password": "secret123"},
    )
    assert auth.status_code == 201
    client.headers.update({"Authorization": f"Bearer {auth.json()['access_token']}"})

    # 1. Statut microservices & headers X-Service-Instance
    status_resp = client.get("/api/microservices/status")
    assert status_resp.status_code == 200
    assert status_resp.headers["X-Service-Instance"] == "gestion-1"
    services = {s["service"]: s for s in status_resp.json()["services"]}
    assert services["auth"]["status"] == "online"
    assert services["auth"]["circuit_breaker"] == "closed"
    assert services["collecte"]["status"] == "online"
    assert services["collecte"]["instance"] == "collecte-replica-1"
    assert services["analyse"]["status"] == "online"
    assert services["analyse"]["circuit_breaker"] == "closed"

    # 2. Collecte : gestion appelle collecte via httpx.AsyncClient puis persiste en SQLite
    collect_resp = client.post(
        "/api/collect",
        json={
            "query": "microservices",
            "year_from": 2024,
            "year_to": 2026,
            "limit_per_source": 5,
            "sources": ["arxiv"],
        },
    )
    assert collect_resp.status_code == 200
    assert collect_resp.json()["total_inseres"] == 1

    # 3. Résumé : 1er appel via microservice analyse, 2e appel servi par le cache SQLite
    r1 = client.post("/api/articles/arxiv:2601.55555/summarize", json={"force_refresh": False})
    assert r1.status_code == 200
    assert r1.json()["from_cache"] is False
    assert r1.json()["served_by"] == "analyse-1"
    assert fake_llm.calls == 1

    r2 = client.post("/api/articles/arxiv:2601.55555/summarize", json={"force_refresh": False})
    assert r2.status_code == 200
    assert r2.json()["from_cache"] is True
    assert fake_llm.calls == 1

    # 4. Phase 3 : Embeddings ChromaDB + Clustering + Synthèse via microservice analyse
    themes_resp = client.post("/api/themes/analyze", json={"n_clusters": 1})
    assert themes_resp.status_code == 200
    body = themes_resp.json()
    assert body["total_vecteurs_indexes"] == 1
    assert len(body["clusters"]) == 1
    assert body["clusters"][0]["nom_theme"] == "Microservices résilients pour l'IA"

    # Vérifie la lecture persistée et la recherche sémantique
    get_themes = client.get("/api/themes")
    assert get_themes.status_code == 200
    assert len(get_themes.json()["clusters"]) == 1

    sem_resp = client.get("/api/search/semantic", params={"q": "aiobreaker", "limit": 3})
    assert sem_resp.status_code == 200
    assert sem_resp.json()["results"][0]["article_id"] == "arxiv:2601.55555"


def test_aiobreaker_opens_circuit_after_repeated_failures() -> None:
    """Vérifie qu'`aiobreaker` ouvre le circuit (HTTP 503) après `fail_max` échecs consécutifs."""
    settings = Settings(database_url="sqlite:///:memory:")

    def _failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    failing_collecte_client = ResilientServiceClient(
        service_name="collecte",
        base_url="http://collecte:8001",
        transport=httpx.MockTransport(_failing_handler),
        fail_max=2,
        reset_timeout_seconds=60,
    )
    dummy_analyse_client = ResilientServiceClient(
        service_name="analyse",
        base_url="http://analyse:8002",
        transport=httpx.MockTransport(_failing_handler),
        fail_max=2,
        reset_timeout_seconds=60,
    )

    gestion_app = create_gestion_app(
        settings_provider=lambda: settings,
        collecte_client=failing_collecte_client,
        analyse_client=dummy_analyse_client,
    )
    client = TestClient(gestion_app)
    auth = client.post(
        "/api/auth/register",
        json={"email": "cb@scipulse.ai", "full_name": "CB Test", "password": "secret123"},
    )
    assert auth.status_code == 201
    client.headers.update({"Authorization": f"Bearer {auth.json()['access_token']}"})
    payload = {
        "query": "AI",
        "year_from": 2024,
        "year_to": 2026,
        "limit_per_source": 5,
        "sources": ["arxiv"],
    }

    # 1er échec : HTTP 502, circuit encore fermé (fail_counter = 1)
    resp1 = client.post("/api/collect", json=payload)
    assert resp1.status_code == 502
    assert failing_collecte_client.fail_counter == 1

    # 2e échec (fail_max = 2) : aiobreaker ouvre le circuit (HTTP 503 CircuitBreakerError)
    resp2 = client.post("/api/collect", json=payload)
    assert resp2.status_code in (502, 503)
    assert "open" in failing_collecte_client.breaker_state

    # 3e appel : bloqué immédiatement par le circuit breaker ouvert (HTTP 503)
    resp3 = client.post("/api/collect", json=payload)
    assert resp3.status_code == 503
    assert "Circuit breaker ouvert" in resp3.json()["detail"]
