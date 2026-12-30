"""Tests unitaires pour `ClusteringService` (KMeans + synthèses fusionnées LLM + SQLite)."""

import json
from pathlib import Path
from typing import Optional

import chromadb

from app.llm.base import BaseLLMProvider, LLMNetworkError
from app.models.cluster_repository import ClusterRepository
from app.models.schemas import Article, ArticleSummary
from app.services.clustering import ClusteringService, partition_embeddings_kmeans
from app.services.embedder import EmbedderService


class _FakeClusterLLM(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, fail: bool = False) -> None:
        super().__init__(model="gemini-3.5-flash-lite", backoff_factor=0.0)
        self.fail = fail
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
        if self.fail:
            raise LLMNetworkError("Panne LLM simulée")
        return json.dumps(
            {
                "nom_theme": f"Thème synthétisé #{self.calls}",
                "synthese": "Synthèse fusionnée basée uniquement sur les articles du cluster.",
                "mots_cles": ["LLM", "clustering", "veille"],
            }
        )


def _two_topic_embedding_fn(texts: list[str]) -> list[list[float]]:
    """Sépare nettement deux groupes orthogonaux (Agents vs Sécurité)."""
    vectors: list[list[float]] = []
    for text in texts:
        low = text.lower()
        if "agent" in low:
            vectors.append([0.98, 0.02, 0.0, 0.0])
        else:
            vectors.append([0.02, 0.98, 0.0, 0.0])
    return vectors


def _make_corpus() -> tuple[list[Article], dict[str, ArticleSummary]]:
    articles = [
        Article(id="a1", titre="Agent Memory 1", annee=2024, source="arxiv", abstract="Agent planning"),
        Article(id="a2", titre="Agent Memory 2", annee=2025, source="arxiv", abstract="Agent tools"),
        Article(id="s1", titre="Safety Guardrails 1", annee=2025, source="openalex", abstract="Safety bench"),
        Article(id="s2", titre="Safety Guardrails 2", annee=2026, source="openalex", abstract="Safety red-team"),
    ]
    summaries = {
        art.id: ArticleSummary(
            article_id=art.id,
            probleme="Problème",
            methode="Méthode",
            resultats="Résultats",
            limites="Limites",
            mots_cles=["agent" if "Agent" in art.titre else "safety"],
            contribution_principale=art.titre,
        )
        for art in articles
    }
    return articles, summaries


def test_partition_embeddings_kmeans_auto_and_small_corpus() -> None:
    # Petit corpus (< 3) -> 1 seul cluster
    assert partition_embeddings_kmeans(["x1", "x2"], [[1.0, 0.0], [0.0, 1.0]]) == {
        0: ["x1", "x2"]
    }

    # Deux groupes bien séparés -> sélection auto k=2
    ids = ["a1", "a2", "s1", "s2"]
    vecs = [
        [1.0, 0.0, 0.0],
        [0.95, 0.05, 0.0],
        [0.0, 1.0, 0.0],
        [0.05, 0.95, 0.0],
    ]
    grouped = partition_embeddings_kmeans(ids, vecs, n_clusters=None)
    assert len(grouped) == 2
    sets = [set(v) for v in grouped.values()]
    assert {"a1", "a2"} in sets
    assert {"s1", "s2"} in sets


def test_clustering_service_end_to_end_and_persists_sqlite(
    tmp_path: Path,
    cluster_repository: ClusterRepository,
) -> None:
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma_cluster"))
    embedder = EmbedderService(
        persist_dir=str(tmp_path / "chroma_cluster"),
        chroma_client=client,
        embedding_fn=_two_topic_embedding_fn,
    )
    fake_llm = _FakeClusterLLM()
    service = ClusteringService(
        embedder=embedder,
        cluster_repository=cluster_repository,
        llm_provider=fake_llm,
    )

    articles, summaries = _make_corpus()
    result = service.cluster_and_synthesize(articles, summaries, n_clusters=2)

    assert result.total_vecteurs_indexes == 4
    assert result.total_articles_clusterises == 4
    assert len(result.clusters) == 2
    assert fake_llm.calls == 2
    assert cluster_repository.count() == 2

    # Vérifie les comptes annuels et la persistance SQLite
    stored = cluster_repository.list_clusters()
    assert len(stored) == 2
    assert sum(c.nb_articles for c in stored) == 4
    all_years = {y for c in stored for y in c.articles_par_annee}
    assert all_years == {2024, 2025, 2026}


def test_clustering_service_falls_back_cleanly_if_llm_fails(
    tmp_path: Path,
    cluster_repository: ClusterRepository,
) -> None:
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma_fallback"))
    embedder = EmbedderService(
        persist_dir=str(tmp_path / "chroma_fallback"),
        chroma_client=client,
        embedding_fn=_two_topic_embedding_fn,
    )
    service = ClusteringService(
        embedder=embedder,
        cluster_repository=cluster_repository,
        llm_provider=_FakeClusterLLM(fail=True),
    )

    articles, summaries = _make_corpus()
    result = service.cluster_and_synthesize(articles, summaries, n_clusters=2)

    assert len(result.clusters) == 2
    assert all(c.llm_model == "fallback" for c in result.clusters)
    assert cluster_repository.count() == 2
