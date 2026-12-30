"""Tests unitaires pour `ArxivCollector`."""

import httpx
import pytest
import respx

from app.collectors.arxiv_collector import ArxivCollector
from app.collectors.base import CollectorError, CollectorNetworkError, CollectorRateLimitError
from app.models.schemas import SourceType

SAMPLE_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2405.12345v2</id>
    <published>2024-05-20T12:00:00Z</published>
    <title>  Autonomous LLM Agents
      for Scientific Discovery  </title>
    <summary>  We propose a multi-agent framework for literature review.  </summary>
    <author><name>Alice Martin</name></author>
    <author><name>Bob Dupont</name></author>
    <arxiv:doi>10.48550/arXiv.2405.12345</arxiv:doi>
    <category term="cs.AI" />
    <category term="cs.CL" />
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2201.00001v1</id>
    <published>2022-01-10T08:00:00Z</published>
    <title>Older Paper Out Of Range</title>
    <summary>Should be filtered out by year_from.</summary>
    <author><name>Old Author</name></author>
  </entry>
</feed>
"""


@respx.mock
def test_arxiv_search_parses_and_filters_by_year() -> None:
    respx.get(ArxivCollector.API_URL).mock(
        return_value=httpx.Response(200, text=SAMPLE_ARXIV_XML)
    )

    collector = ArxivCollector(backoff_factor=0.0)
    articles = collector.search(query="LLM agents", year_from=2024, year_to=2026, limit=10)

    assert len(articles) == 1
    art = articles[0]
    assert art.id == "arxiv:2405.12345"
    assert art.titre == "Autonomous LLM Agents for Scientific Discovery"
    assert art.auteurs == ["Alice Martin", "Bob Dupont"]
    assert art.annee == 2024
    assert art.source == "arxiv"
    assert art.type == SourceType.PREPRINT
    assert art.doi == "10.48550/arxiv.2405.12345"
    assert art.mots_cles == ["cs.AI", "cs.CL"]
    assert "multi-agent framework" in art.abstract


@respx.mock
def test_arxiv_raises_on_rate_limit() -> None:
    respx.get(ArxivCollector.API_URL).mock(return_value=httpx.Response(429))

    collector = ArxivCollector(max_retries=2, backoff_factor=0.0)
    with pytest.raises(CollectorRateLimitError):
        collector.search(query="LLM", year_from=2024, year_to=2025)


@respx.mock
def test_arxiv_raises_on_network_error() -> None:
    respx.get(ArxivCollector.API_URL).mock(side_effect=httpx.ConnectTimeout("timeout"))

    collector = ArxivCollector(max_retries=2, backoff_factor=0.0)
    with pytest.raises(CollectorNetworkError):
        collector.search(query="LLM", year_from=2024, year_to=2025)


@respx.mock
def test_arxiv_raises_on_invalid_xml() -> None:
    respx.get(ArxivCollector.API_URL).mock(
        return_value=httpx.Response(200, text="<not-valid-xml")
    )

    collector = ArxivCollector(backoff_factor=0.0)
    with pytest.raises(CollectorError):
        collector.search(query="LLM", year_from=2024, year_to=2025)


def test_arxiv_validates_params() -> None:
    collector = ArxivCollector(backoff_factor=0.0)
    with pytest.raises(ValueError):
        collector.search(query="", year_from=2024, year_to=2025)
    with pytest.raises(ValueError):
        collector.search(query="AI", year_from=2026, year_to=2024)
    with pytest.raises(ValueError):
        collector.search(query="AI", year_from=2024, year_to=2025, limit=0)
