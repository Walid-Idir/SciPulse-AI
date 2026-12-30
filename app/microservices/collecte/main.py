"""Microservice Collecte — Interrogation arXiv & OpenAlex (stateless, réplicable derrière Traefik).

Lancement local :
    uvicorn app.microservices.collecte.main:app --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import logging
import socket
from typing import Callable, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.collectors import (
    BaseCollector,
    CollectorError,
    build_active_collectors,
    get_available_source_names,
)
from app.config import Settings
from app.models.schemas import Article
from app.services.collection_service import deduplicate_articles
from app.services.metrics import record_collector_call, setup_prometheus_metrics

logger = logging.getLogger(__name__)


class SearchPayload(BaseModel):
    """Requête interne/externe de recherche scientifique."""

    query: str = Field(..., min_length=1)
    year_from: int = Field(2024, ge=1900, le=2100)
    year_to: int = Field(2026, ge=1900, le=2100)
    limit_per_source: int = Field(5, ge=1, le=50)
    sources: list[str] = Field(default_factory=lambda: ["arxiv", "openalex"])


class SearchResponse(BaseModel):
    """Résultat dédoublonné renvoyé par le microservice `collecte`."""

    articles: list[Article] = Field(default_factory=list)
    total_recuperes: int = 0
    total_doublons_lot: int = 0
    erreurs_par_source: dict[str, str] = Field(default_factory=dict)
    served_by: str


def _get_settings() -> Settings:
    return Settings()


def _resolve_instance_name(settings: Settings) -> str:
    return settings.instance_name.strip() or f"collecte-{socket.gethostname()}"


def create_collecte_app(
    *,
    settings_provider: Callable[[], Settings] = _get_settings,
    collectors_factory: Optional[Callable[[Settings], list[BaseCollector]]] = None,
) -> FastAPI:
    """Crée l'application FastAPI du microservice `collecte`."""
    application = FastAPI(
        title="SciPulse — Microservice Collecte",
        version="1.0.0",
        description="Microservice stateless de collecte scientifique (arXiv, OpenAlex), réplicable derrière Traefik.",
    )
    setup_prometheus_metrics(application, service_name="collecte")

    @application.middleware("http")
    async def attach_instance_header(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-Service-Instance"] = _resolve_instance_name(settings_provider())
        return response

    def _build_collectors(settings: Settings) -> dict[str, BaseCollector]:
        if collectors_factory is not None:
            items = collectors_factory(settings)
        else:
            items = build_active_collectors(settings)
        return {c.source_name: c for c in items}

    @application.get("/health")
    @application.get("/collecte/health")
    def health(settings: Settings = Depends(settings_provider)) -> dict[str, object]:
        return {
            "status": "ok",
            "service": "collecte",
            "instance": _resolve_instance_name(settings),
            "sources": get_available_source_names(settings),
        }

    @application.post("/internal/search", response_model=SearchResponse)
    @application.post("/collecte/search", response_model=SearchResponse)
    def search_sources(
        payload: SearchPayload,
        settings: Settings = Depends(settings_provider),
    ) -> SearchResponse:
        if payload.year_from > payload.year_to:
            raise HTTPException(
                status_code=400,
                detail="year_from doit être inférieur ou égal à year_to.",
            )
        if not payload.sources:
            raise HTTPException(status_code=400, detail="Sélectionnez au moins une source.")

        collectors = _build_collectors(settings)
        raw_articles: list[Article] = []
        errors: dict[str, str] = {}

        for name in payload.sources:
            collector = collectors.get(name)
            if collector is None:
                errors[name] = f"Collecteur inconnu ou non activé : '{name}'."
                continue
            try:
                fetched = collector.search(
                    query=payload.query,
                    year_from=payload.year_from,
                    year_to=payload.year_to,
                    limit=payload.limit_per_source,
                )
                raw_articles.extend(fetched)
                record_collector_call(name, "ok")
            except (CollectorError, ValueError) as exc:
                logger.error("[collecte] Erreur sur '%s' : %s", name, exc)
                errors[name] = str(exc)
                record_collector_call(name, "error")

        unique_articles, in_memory_dups = deduplicate_articles(raw_articles)
        return SearchResponse(
            articles=unique_articles,
            total_recuperes=len(raw_articles),
            total_doublons_lot=in_memory_dups,
            erreurs_par_source=errors,
            served_by=_resolve_instance_name(settings),
        )

    return application


app = create_collecte_app()
