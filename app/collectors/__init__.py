"""Registre et fabrique des collecteurs scientifiques disponibles.

Sources supportées :
- `arxiv` (gratuit, sans clé)
- `openalex` (gratuit, sans clé, `OPENALEX_EMAIL` optionnel)
- `semantic_scholar` (gratuit, `SEMANTIC_SCHOLAR_API_KEY` optionnelle)
- `ieee` (`IEEE_API_KEY` requise dans `.env`, désactivé automatiquement si absente)
"""

from __future__ import annotations

from typing import Type

from app.collectors.arxiv_collector import ArxivCollector
from app.collectors.base import (
    BaseCollector,
    CollectorConfigError,
    CollectorError,
    CollectorNetworkError,
    CollectorRateLimitError,
    RateLimiter,
)
from app.collectors.ieee_collector import IEEECollector
from app.collectors.openalex_collector import OpenAlexCollector
from app.collectors.semantic_scholar_collector import SemanticScholarCollector
from app.config import Settings

COLLECTOR_REGISTRY: dict[str, Type[BaseCollector]] = {
    ArxivCollector.source_name: ArxivCollector,
    OpenAlexCollector.source_name: OpenAlexCollector,
    SemanticScholarCollector.source_name: SemanticScholarCollector,
    IEEECollector.source_name: IEEECollector,
}


def build_active_collectors(settings: Settings) -> list[BaseCollector]:
    """Instancie tous les collecteurs actifs selon la configuration `.env`."""
    collectors: list[BaseCollector] = [
        ArxivCollector(
            timeout=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
            min_request_interval=0.5,
        ),
        OpenAlexCollector(
            mailto=settings.openalex_email,
            timeout=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
            min_request_interval=0.2,
        ),
        SemanticScholarCollector(
            api_key=settings.semantic_scholar_api_key,
            timeout=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
            min_request_interval=1.0,
        ),
    ]
    ieee = IEEECollector(
        api_key=settings.ieee_api_key,
        timeout=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
        min_request_interval=0.5,
    )
    if ieee.is_enabled():
        collectors.append(ieee)
    return collectors


def get_available_source_names(settings: Settings) -> list[str]:
    """Retourne la liste des noms de sources actuellement actives selon `.env`."""
    sources = ["arxiv", "openalex", "semantic_scholar"]
    if settings.ieee_api_key and settings.ieee_api_key.strip():
        sources.append("ieee")
    return sources


__all__ = [
    "ArxivCollector",
    "BaseCollector",
    "COLLECTOR_REGISTRY",
    "CollectorConfigError",
    "CollectorError",
    "CollectorNetworkError",
    "CollectorRateLimitError",
    "IEEECollector",
    "OpenAlexCollector",
    "RateLimiter",
    "SemanticScholarCollector",
    "build_active_collectors",
    "get_available_source_names",
]
