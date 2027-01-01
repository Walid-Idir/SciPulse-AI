"""Tests unitaires et d'intégration pour la Phase 4 (Tendances quantitatives + RAG prédictif)."""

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
from app.models.schemas import Article, ThemeCluster
from app.services.embedder import EmbedderService
from app.services.rag import (
    extract_citations,
    predict_trends_with_llm,
    verify_and_filter_citations,
)
from app.services.trend_analyzer import TrendAnalyzerService


class _TrendFakeLLM(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self) -> None:
        super().__init__(model="gemini-3.5-flash-lite", backoff_factor=0.0)

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        if "prospective" in prompt.lower() or "autorisés" in prompt.lower():
            return json.dumps(
                {
                    "synthese_executive": (
                        "Le domaine progresse fortement vers les agents sécurisés [arxiv:2601.00001] "
                        "malgré une tentative d'hallucination [arxiv:9999.99999]."
                    ),
                    "tendances_actuelles": [
                        "Montée en puissance des benchmarks de sécurité [arxiv:2601.00001]."
                    ],
                    "themes_emergents": ["Sécurité des agents"],
                    "themes_en_declin": ["Anciennes heuristiques"],
                    "predictions": [
                        {
                            "titre": "Standardisation du zero-trust agentique",
                            "description": "D'ici 2028, les agents intégreront des garde-fous natifs [arxiv:2601.00001].",
                            "horizon": "1-3 ans",
                            "niveau_confiance": "moyen",
                            "sources": ["arxiv:2601.00001", "arxiv:9999.99999"],
                        }
                    ],
                    "niveau_confiance_global": "moyen",
                    "justification_confiance": "Corpus de démonstration ciblé sur 2024-2026.",
                }
            )
        if "cluster" in prompt.lower():
            return json.dumps(
                {
                    "nom_theme": "Sécurité des agents",
                    "synthese": "Synthèse [arxiv:2601.00001].",
                    "mots_cles": ["safety", "agents"],
                }
            )
        return json.dumps(
            {
                "probleme": "P",
                "methode": "M",
                "resultats": "R",
                "limites": "L",
                "mots_cles": ["agents"],
                "contribution_principale": "C",
            }
        )


def test_trend_analyzer_detects_emergent_and_declining_themes() -> None:
    articles = [
        Article(id="a1", titre="Old 1", annee=2024, source="arxiv"),
        Article(id="a2", titre="Old 2", annee=2024, source="arxiv"),
        Article(id="a3", titre="Old 3", annee=2024, source="arxiv"),
        Article(id="e1", titre="New 1", annee=2024, source="arxiv"),
        Article(id="e2", titre="New 2", annee=2026, source="arxiv"),
        Article(id="e3", titre="New 3", annee=2026, source="arxiv"),
        Article(id="e4", titre="New 4", annee=2026, source="arxiv"),
    ]
    clusters = [
        ThemeCluster(
            cluster_id=0,
            nom_theme="Sécurité des agents",
            synthese="...",
            article_ids=["e1", "e2", "e3", "e4"],
            nb_articles=4,
            articles_par_annee={2024: 1, 2026: 3},
        ),
        ThemeCluster(
            cluster_id=1,
            nom_theme="Anciennes heuristiques",
            synthese="...",
            article_ids=["a1", "a2", "a3"],
            nb_articles=3,
            articles_par_annee={2024: 3, 2026: 0},
        ),
    ]

    summary = TrendAnalyzerService().analyze(articles, clusters)
    assert summary.total_articles == 7
    assert summary.annees == [2024, 2026]
    assert "Sécurité des agents" in summary.themes_emergents
    assert "Anciennes heuristiques" in summary.themes_en_declin

    by_name = {t.nom_theme: t for t in summary.themes}
    assert by_name["Sécurité des agents"].taux_croissance_pct == 200.0
    assert by_name["Sécurité des agents"].statut == "emergent"
    assert by_name["Anciennes heuristiques"].taux_croissance_pct == -100.0
    assert by_name["Anciennes heuristiques"].statut == "declin"


def test_rag_filters_out_of_corpus_hallucinated_citations() -> None:
    articles = [
        Article(
            id="arxiv:2601.00001",
            titre="Agent Safety Zero-Trust",
            auteurs=["Alice"],
            annee=2026,
            source="arxiv",
            url="https://arxiv.org/abs/2601.00001",
        )
    ]
    clusters = [
        ThemeCluster(
            cluster_id=0,
            nom_theme="Sécurité des agents",
            synthese="Synthèse [arxiv:2601.00001].",
            article_ids=["arxiv:2601.00001"],
            nb_articles=1,
            articles_par_annee={2026: 1},
        )
    ]
    stats = TrendAnalyzerService().analyze(articles, clusters)
    report = predict_trends_with_llm(
        domaine="LLM agents",
        question="Vers quoi tend le domaine ?",
        articles=articles,
        clusters=clusters,
        stats=stats,
        rag_hits=[{"article_id": "arxiv:2601.00001", "document": "Zero-trust", "score": 0.95}],
        llm_provider=_TrendFakeLLM(),
    )

    assert report.citations_verifiees == ["arxiv:2601.00001"]
    assert "arxiv:9999.99999" in report.citations_hors_corpus_filtrees
    assert report.predictions[0].sources == ["arxiv:2601.00001"]
    assert "# Rapport de Veille Scientifique & Tendances" in report.rapport_markdown
    assert "[arxiv:2601.00001]" in report.rapport_markdown


def test_extract_and_verify_citations_helpers() -> None:
    found = extract_citations("Voir [arxiv:2501.1] et [openalex:W123] puis [arxiv:2501.1].")
    assert found == ["arxiv:2501.1", "openalex:W123"]
    verified, invalid = verify_and_filter_citations(found, {"arxiv:2501.1"})
    assert verified == ["arxiv:2501.1"]
    assert invalid == ["openalex:W123"]


class _OneArticleCollector(BaseCollector):
    source_name = "arxiv"

    def search(self, query: str, year_from: int, year_to: int, limit: int = 20) -> list[Article]:
        return [
            Article(
                id="arxiv:2601.00001",
                titre="Agent Safety Zero-Trust",
                auteurs=["Alice"],
                annee=2026,
                source="arxiv",
                abstract="Zero-trust safety for LLM agents.",
                url="https://arxiv.org/abs/2601.00001",
            )
        ]


def test_microservices_phase4_trends_and_markdown_export(tmp_path: Path) -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        chroma_persist_dir=str(tmp_path / "chroma_p4"),
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="fake-key",
        mlflow_enabled=False,
    )
    collecte_app = create_collecte_app(
        settings_provider=lambda: settings,
        collectors_factory=lambda _: [_OneArticleCollector(backoff_factor=0.0)],
    )
    analyse_app = create_analyse_app(
        settings_provider=lambda: settings,
        llm_factory=lambda _: _TrendFakeLLM(),
    )
    embedder = EmbedderService(
        persist_dir=str(tmp_path / "chroma_p4"),
        chroma_client=chromadb.PersistentClient(path=str(tmp_path / "chroma_p4")),
        embedding_fn=lambda texts: [[1.0, 0.0, 0.0] for _ in texts],
    )
    gestion_app = create_gestion_app(
        settings_provider=lambda: settings,
        collecte_client=ResilientServiceClient(
            service_name="collecte",
            base_url="http://collecte:8001",
            transport=httpx.ASGITransport(app=collecte_app),
        ),
        analyse_client=ResilientServiceClient(
            service_name="analyse",
            base_url="http://analyse:8002",
            transport=httpx.ASGITransport(app=analyse_app),
        ),
        embedder_service=embedder,
    )
    client = TestClient(gestion_app)
    auth = client.post(
        "/api/auth/register",
        json={"email": "trends@scipulse.ai", "full_name": "Trend User", "password": "secret123"},
    )
    assert auth.status_code == 201
    client.headers.update({"Authorization": f"Bearer {auth.json()['access_token']}"})

    assert client.post(
        "/api/collect",
        json={"query": "agents", "year_from": 2024, "year_to": 2026, "limit_per_source": 5, "sources": ["arxiv"]},
    ).status_code == 200
    assert client.post("/api/themes/analyze", json={"n_clusters": 1}).status_code == 200

    trends_resp = client.post(
        "/api/trends/analyze",
        json={"domaine": "LLM agents", "question": "Vers quoi tend le domaine ?"},
    )
    assert trends_resp.status_code == 200
    body = trends_resp.json()
    assert body["citations_verifiees"] == ["arxiv:2601.00001"]
    assert len(body["predictions"]) == 1

    # Persistance SQLite + Export Markdown & Export PDF binaire
    assert client.get("/api/trends").json()["domaine"] == "LLM agents"
    md_resp = client.get("/api/trends/export/markdown")
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]
    assert "Rapport de Veille Scientifique" in md_resp.text

    pdf_resp = client.get("/api/trends/export/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    # Analyse ciblée par sélection manuelle d'article_ids
    targeted_resp = client.post(
        "/api/trends/analyze",
        json={
            "domaine": "LLM agents",
            "question": "Focus sélection ?",
            "article_ids": ["arxiv:2601.00001"],
        },
    )
    assert targeted_resp.status_code == 200
    assert targeted_resp.json()["stats_quantitatives"]["total_articles"] == 1
    assert targeted_resp.json()["citations_verifiees"] == ["arxiv:2601.00001"]
