"""Tests unitaires pour `OpenAlexCollector`."""

import httpx
import pytest
import respx

from app.collectors.base import CollectorError, CollectorNetworkError, CollectorRateLimitError
from app.collectors.openalex_collector import OpenAlexCollector, reconstruct_abstract
from app.models.schemas import SourceType

SAMPLE_OPENALEX_JSON = {
    "results": [
        {
            "id": "https://openalex.org/W4390001234",
            "display_name": "Retrieval-Augmented Generation for Scientific Trends",
            "publication_year": 2025,
            "type": "article",
            "doi": "https://doi.org/10.1000/j.rag.2025.001",
            "authorships": [
                {"author": {"display_name": "Claire Moreau"}},
                {"author": {"display_name": "David Chen"}},
            ],
            "abstract_inverted_index": {
                "RAG": [0],
                "improves": [1],
                "factual": [2],
                "grounding.": [3],
            },
            "primary_location": {
                "landing_page_url": "https://example.org/papers/rag-2025",
            },
            "keywords": [
                {"display_name": "Retrieval-Augmented Generation"},
                {"display_name": "Trend Forecasting"},
            ],
        },
        {
            "id": "https://openalex.org/W1000000000",
            "display_name": "Too Old Article",
            "publication_year": 2020,
            "type": "article",
        },
    ]
}


def test_reconstruct_abstract() -> None:
    inverted = {"world": [1], "Hello": [0], "!": [2]}
    assert reconstruct_abstract(inverted) == "Hello world !"
    assert reconstruct_abstract(None) == ""
    assert reconstruct_abstract({}) == ""


@respx.mock
def test_openalex_search_parses_works_and_reconstructs_abstract() -> None:
    route = respx.get(OpenAlexCollector.API_URL).mock(
        return_value=httpx.Response(200, json=SAMPLE_OPENALEX_JSON)
    )

    collector = OpenAlexCollector(mailto="test@example.com", backoff_factor=0.0)
    articles = collector.search(query="RAG", year_from=2024, year_to=2026, limit=5)

    assert route.called
    assert "mailto=test%40example.com" in str(route.calls[0].request.url)
    assert len(articles) == 1

    art = articles[0]
    assert art.id == "openalex:W4390001234"
    assert art.titre == "Retrieval-Augmented Generation for Scientific Trends"
    assert art.auteurs == ["Claire Moreau", "David Chen"]
    assert art.annee == 2025
    assert art.source == "openalex"
    assert art.type == SourceType.ARTICLE
    assert art.doi == "10.1000/j.rag.2025.001"
    assert art.abstract == "RAG improves factual grounding."
    assert art.url == "https://example.org/papers/rag-2025"
    assert art.mots_cles == ["Retrieval-Augmented Generation", "Trend Forecasting"]


@respx.mock
def test_openalex_raises_on_rate_limit() -> None:
    respx.get(OpenAlexCollector.API_URL).mock(return_value=httpx.Response(429))

    collector = OpenAlexCollector(max_retries=2, backoff_factor=0.0)
    with pytest.raises(CollectorRateLimitError):
        collector.search(query="RAG", year_from=2024, year_to=2026)


@respx.mock
def test_openalex_raises_on_invalid_json() -> None:
    respx.get(OpenAlexCollector.API_URL).mock(
        return_value=httpx.Response(200, text="not-json")
    )

    collector = OpenAlexCollector(backoff_factor=0.0)
    with pytest.raises(CollectorError):
        collector.search(query="RAG", year_from=2024, year_to=2026)


@respx.mock
def test_openalex_raises_on_http_500() -> None:
    respx.get(OpenAlexCollector.API_URL).mock(return_value=httpx.Response(500))

    collector = OpenAlexCollector(max_retries=2, backoff_factor=0.0)
    with pytest.raises(CollectorNetworkError):
        collector.search(query="RAG", year_from=2024, year_to=2026)
