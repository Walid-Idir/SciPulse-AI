"""Tests unitaires pour `SemanticScholarCollector` et `RateLimiter`."""

import time

import httpx
import pytest
import respx

from app.collectors.base import (
    CollectorError,
    CollectorNetworkError,
    CollectorRateLimitError,
    RateLimiter,
)
from app.collectors.semantic_scholar_collector import SemanticScholarCollector
from app.models.schemas import SourceType

SAMPLE_S2_JSON = {
    "data": [
        {
            "paperId": "abc123def456",
            "title": "Evaluating Autonomous Multi-Agent Workflows",
            "abstract": "We benchmark autonomous LLM agents on complex tasks.",
            "year": 2025,
            "authors": [{"name": "Claire Moreau"}, {"name": "David Chen"}],
            "url": "https://www.semanticscholar.org/paper/abc123def456",
            "externalIds": {"DOI": "10.1145/1234567.890"},
            "fieldsOfStudy": ["Computer Science", "Artificial Intelligence"],
            "publicationTypes": ["JournalArticle"],
        },
        {
            "paperId": "old999",
            "title": "Out Of Range Paper",
            "year": 2020,
            "authors": [],
        },
    ]
}


@respx.mock
def test_semantic_scholar_parses_and_sends_optional_api_key() -> None:
    route = respx.get(SemanticScholarCollector.API_URL).mock(
        return_value=httpx.Response(200, json=SAMPLE_S2_JSON)
    )

    collector = SemanticScholarCollector(
        api_key="my-s2-key",
        backoff_factor=0.0,
        min_request_interval=0.0,
    )
    articles = collector.search(query="LLM agents", year_from=2024, year_to=2026, limit=5)

    assert route.called
    assert route.calls[0].request.headers["x-api-key"] == "my-s2-key"
    assert len(articles) == 1

    art = articles[0]
    assert art.id == "s2:abc123def456"
    assert art.titre == "Evaluating Autonomous Multi-Agent Workflows"
    assert art.auteurs == ["Claire Moreau", "David Chen"]
    assert art.annee == 2025
    assert art.source == "semantic_scholar"
    assert art.type == SourceType.ARTICLE
    assert art.doi == "10.1145/1234567.890"
    assert "Computer Science" in art.mots_cles


@respx.mock
def test_semantic_scholar_works_without_api_key() -> None:
    route = respx.get(SemanticScholarCollector.API_URL).mock(
        return_value=httpx.Response(200, json=SAMPLE_S2_JSON)
    )
    collector = SemanticScholarCollector(
        api_key=None,
        backoff_factor=0.0,
        min_request_interval=0.0,
    )
    articles = collector.search(query="LLM", year_from=2024, year_to=2026)
    assert len(articles) == 1
    assert "x-api-key" not in route.calls[0].request.headers


@respx.mock
def test_semantic_scholar_handles_rate_limit_and_errors() -> None:
    respx.get(SemanticScholarCollector.API_URL).mock(return_value=httpx.Response(429))
    collector = SemanticScholarCollector(
        max_retries=2, backoff_factor=0.0, min_request_interval=0.0
    )
    with pytest.raises(CollectorRateLimitError):
        collector.search(query="LLM", year_from=2024, year_to=2026)

    respx.get(SemanticScholarCollector.API_URL).mock(
        return_value=httpx.Response(200, text="bad-json")
    )
    with pytest.raises(CollectorError):
        collector.search(query="LLM", year_from=2024, year_to=2026)

    respx.get(SemanticScholarCollector.API_URL).mock(
        side_effect=httpx.ConnectTimeout("timeout")
    )
    with pytest.raises(CollectorNetworkError):
        collector.search(query="LLM", year_from=2024, year_to=2026)


def test_rate_limiter_enforces_minimum_interval() -> None:
    limiter = RateLimiter(min_interval_seconds=0.05)
    t0 = time.monotonic()
    limiter.wait()
    waited = limiter.wait()
    elapsed = time.monotonic() - t0
    assert waited >= 0.0
    assert elapsed >= 0.04
