"""Tests d'intégration du `CollectionService` (multi-sources + dédoublonnage + SQLite)."""

from app.collectors.base import BaseCollector, CollectorNetworkError
from app.models.repository import ArticleRepository
from app.models.schemas import Article
from app.services.collection_service import CollectionService


class FakeCollector(BaseCollector):
    """Collecteur factice pour tester l'orchestration sans appels réseau."""

    def __init__(self, source_name: str, articles: list[Article] | None = None, fail: bool = False) -> None:
        super().__init__(backoff_factor=0.0)
        self.source_name = source_name
        self._articles = articles or []
        self._fail = fail

    def search(self, query: str, year_from: int, year_to: int, limit: int = 20) -> list[Article]:
        if self._fail:
            raise CollectorNetworkError(f"[{self.source_name}] API indisponible")
        return self._articles[:limit]


def test_collection_service_merges_deduplicates_and_persists(
    repository: ArticleRepository,
) -> None:
    shared_doi = "10.1000/shared.2025"
    arxiv_articles = [
        Article(
            id="arxiv:2501.0001",
            titre="Multi-Agent LLM Systems",
            auteurs=["Alice"],
            annee=2025,
            source="arxiv",
            doi=shared_doi,
        ),
        Article(
            id="arxiv:2501.0002",
            titre="Unique ArXiv Paper",
            auteurs=["Bob"],
            annee=2025,
            source="arxiv",
        ),
    ]
    openalex_articles = [
        Article(
            id="openalex:W999",
            titre="Multi-Agent LLM Systems (Journal Version)",
            auteurs=["Alice"],
            annee=2025,
            source="openalex",
            doi=f"https://doi.org/{shared_doi}",
        ),
        Article(
            id="openalex:W1000",
            titre="Unique OpenAlex Paper",
            auteurs=["Claire"],
            annee=2026,
            source="openalex",
        ),
    ]

    service = CollectionService(
        repository=repository,
        collectors=[
            FakeCollector("arxiv", arxiv_articles),
            FakeCollector("openalex", openalex_articles),
        ],
    )

    result = service.collect(query="LLM agents", year_from=2024, year_to=2026, limit_per_source=10)

    assert result.total_recuperes == 4
    assert result.total_inseres == 3
    assert result.total_doublons == 1
    assert result.erreurs_par_source == {}
    assert repository.count() == 3

    # Une seconde collecte identique ne doit rien réinsérer
    second_result = service.collect(query="LLM agents", year_from=2024, year_to=2026)
    assert second_result.total_inseres == 0
    assert second_result.total_doublons == 4
    assert repository.count() == 3


def test_collection_service_isolates_failing_collector(repository: ArticleRepository) -> None:
    good_article = Article(
        id="openalex:W42",
        titre="Resilient Collection Test",
        auteurs=["Dana"],
        annee=2025,
        source="openalex",
    )
    service = CollectionService(
        repository=repository,
        collectors=[
            FakeCollector("arxiv", fail=True),
            FakeCollector("openalex", [good_article]),
        ],
    )

    result = service.collect(query="RAG", year_from=2024, year_to=2026)

    assert result.total_inseres == 1
    assert "arxiv" in result.erreurs_par_source
    assert "openalex" not in result.erreurs_par_source
    assert repository.count() == 1
