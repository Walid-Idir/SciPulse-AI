"""Tests unitaires pour `IEEECollector` (activé avec clé, désactivé sans clé)."""

import httpx
import pytest
import respx

from app.collectors import build_active_collectors, get_available_source_names
from app.collectors.base import CollectorConfigError, CollectorRateLimitError
from app.collectors.ieee_collector import IEEECollector
from app.config import Settings
from app.models.schemas import SourceType

SAMPLE_IEEE_JSON = {
    "articles": [
        {
            "article_number": "10456789",
            "title": "Zero-Trust Orchestration for Agentic AI Systems",
            "abstract": "We present a zero-trust architecture for multi-agent LLM networks.",
            "publication_year": 2025,
            "content_type": "Journals",
            "doi": "10.1109/ACCESS.2025.10456789",
            "html_url": "https://ieeexplore.ieee.org/document/10456789/",
            "authors": {
                "authors": [
                    {"full_name": "Nadia Benali"},
                    {"full_name": "Marc Laurent"},
                ]
            },
            "index_terms": {
                "ieee_terms": {"terms": ["Artificial Intelligence", "Security"]},
                "author_terms": {"terms": ["LLM Agents"]},
            },
        },
        {
            "article_number": "10000001",
            "title": "Too Old IEEE Paper",
            "publication_year": 2019,
        },
    ]
}


def test_ieee_collector_disabled_when_api_key_missing() -> None:
    collector = IEEECollector(api_key=None, backoff_factor=0.0, min_request_interval=0.0)
    assert collector.is_enabled() is False
    with pytest.raises(CollectorConfigError):
        collector.search(query="LLM", year_from=2024, year_to=2026)

    # Vérifie aussi que `build_active_collectors` exclut IEEE sans clé et l'inclut avec clé
    settings_without = Settings(ieee_api_key=None)
    assert "ieee" not in get_available_source_names(settings_without)
    assert "semantic_scholar" in get_available_source_names(settings_without)
    assert all(c.source_name != "ieee" for c in build_active_collectors(settings_without))

    settings_with = Settings(ieee_api_key="my-ieee-key")
    assert "ieee" in get_available_source_names(settings_with)
    assert any(c.source_name == "ieee" for c in build_active_collectors(settings_with))


@respx.mock
def test_ieee_collector_parses_articles_when_enabled() -> None:
    route = respx.get(IEEECollector.API_URL).mock(
        return_value=httpx.Response(200, json=SAMPLE_IEEE_JSON)
    )

    collector = IEEECollector(
        api_key="my-ieee-key",
        backoff_factor=0.0,
        min_request_interval=0.0,
    )
    assert collector.is_enabled() is True
    articles = collector.search(query="LLM agents", year_from=2024, year_to=2026, limit=5)

    assert route.called
    assert "apikey=my-ieee-key" in str(route.calls[0].request.url)
    assert len(articles) == 1

    art = articles[0]
    assert art.id == "ieee:10456789"
    assert art.titre == "Zero-Trust Orchestration for Agentic AI Systems"
    assert art.auteurs == ["Nadia Benali", "Marc Laurent"]
    assert art.annee == 2025
    assert art.source == "ieee"
    assert art.type == SourceType.ARTICLE
    assert art.doi == "10.1109/access.2025.10456789"
    assert set(art.mots_cles) == {"Artificial Intelligence", "Security", "LLM Agents"}


@respx.mock
def test_ieee_collector_raises_on_rate_limit() -> None:
    respx.get(IEEECollector.API_URL).mock(return_value=httpx.Response(429))
    collector = IEEECollector(
        api_key="my-ieee-key",
        max_retries=2,
        backoff_factor=0.0,
        min_request_interval=0.0,
    )
    with pytest.raises(CollectorRateLimitError):
        collector.search(query="LLM", year_from=2024, year_to=2026)
