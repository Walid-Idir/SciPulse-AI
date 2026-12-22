"""Tests unitaires pour `EmbedderService` (ChromaDB + recherche sémantique)."""

from pathlib import Path

import chromadb

from app.models.schemas import Article, ArticleSummary
from app.services.embedder import EmbedderService


def _deterministic_embedding_fn(texts: list[str]) -> list[list[float]]:
    """Encodeur déterministe léger pour tester ChromaDB sans télécharger de poids."""
    vectors: list[list[float]] = []
    for text in texts:
        low = text.lower()
        vectors.append(
            [
                1.0 if "agent" in low else 0.1,
                1.0 if "rag" in low or "retrieval" in low else 0.1,
                1.0 if "safety" in low or "sécurité" in low else 0.1,
                1.0 if "vision" in low else 0.1,
            ]
        )
    return vectors


def test_embedder_indexes_upserts_and_searches_chromadb(tmp_path: Path) -> None:
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma_test"))
    embedder = EmbedderService(
        persist_dir=str(tmp_path / "chroma_test"),
        chroma_client=client,
        embedding_fn=_deterministic_embedding_fn,
    )

    articles = [
        Article(
            id="arxiv:1",
            titre="Autonomous LLM Agents",
            auteurs=["Alice"],
            annee=2025,
            source="arxiv",
            abstract="Multi-agent planning.",
        ),
        Article(
            id="arxiv:2",
            titre="Safety Benchmarks for AI",
            auteurs=["Bob"],
            annee=2026,
            source="arxiv",
            abstract="Evaluating safety and alignment.",
        ),
    ]
    summaries = {
        "arxiv:1": ArticleSummary(
            article_id="arxiv:1",
            probleme="Coordination d'agents.",
            methode="Agent planner.",
            resultats="Meilleure précision.",
            limites="Coût.",
            mots_cles=["agent"],
            contribution_principale="Architecture multi-agent.",
        )
    }

    indexed = embedder.index_articles(articles, summaries)
    assert indexed == 2
    assert embedder.count() == 2

    # Upsert idempotent : ne crée pas de doublons vectoriels
    embedder.index_articles(articles, summaries)
    assert embedder.count() == 2

    # Récupération des vecteurs pour clustering
    ids, embeddings, metas = embedder.get_embeddings()
    assert set(ids) == {"arxiv:1", "arxiv:2"}
    assert len(embeddings) == 2
    assert len(embeddings[0]) == 4
    assert all("annee" in m for m in metas)

    # Recherche sémantique cosinus
    hits = embedder.search_similar("agent planning", n_results=2)
    assert len(hits) == 2
    assert hits[0]["article_id"] == "arxiv:1"

    # Vidage complet
    embedder.clear()
    assert embedder.count() == 0
