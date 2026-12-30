"""API REST FastAPI pour l'application de Veille Scientifique & Prédiction de Tendances.

Lancement :
    uvicorn app.api.main:app --reload --port 8000
"""

from __future__ import annotations

from typing import Callable, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.collectors import BaseCollector, build_active_collectors, get_available_source_names
from app.config import Settings
from app.llm import BaseLLMProvider, LLMError, create_llm_provider
from app.models import (
    Article,
    ArticleRepository,
    ArticleSummary,
    CollectionResult,
    SummarizationResult,
    SummaryRepository,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.services import CollectionService, SummarizerService


# ---------------------------------------------------------------------------
# Schémas de requêtes / réponses API
# ---------------------------------------------------------------------------


class ConfigStatusResponse(BaseModel):
    """État de configuration exposé au frontend (sans jamais exposer les clés API)."""

    llm_provider: str
    llm_model: str
    llm_key_configured: bool
    available_sources: list[str]


class ArticleWithSummary(BaseModel):
    """Article enrichi de son éventuel résumé structuré en cache."""

    article: Article
    summary: Optional[ArticleSummary] = None


class ArticlesListResponse(BaseModel):
    """Liste filtrée d'articles accompagnée des compteurs globaux SQLite."""

    items: list[ArticleWithSummary]
    total_db: int
    total_summaries: int


class CollectRequest(BaseModel):
    """Paramètres d'une requête de collecte multi-sources."""

    query: str = Field(..., min_length=1)
    year_from: int = Field(2024, ge=1900, le=2100)
    year_to: int = Field(2026, ge=1900, le=2100)
    limit_per_source: int = Field(5, ge=1, le=50)
    sources: list[str] = Field(default_factory=lambda: ["arxiv", "openalex"])


class SummarizeBatchRequest(BaseModel):
    """Paramètres de résumé en lot."""

    article_ids: Optional[list[str]] = None
    force_refresh: bool = False


class SummarizeOneRequest(BaseModel):
    """Paramètres de résumé pour un article unique."""

    force_refresh: bool = False


class SummarizeOneResponse(BaseModel):
    """Réponse pour le résumé d'un article unique."""

    summary: ArticleSummary
    from_cache: bool


# ---------------------------------------------------------------------------
# Helpers d'initialisation & dépendances
# ---------------------------------------------------------------------------


def _is_llm_key_configured(settings: Settings) -> bool:
    provider = settings.llm_provider.strip().lower()
    if provider == "ollama":
        return True
    if provider in ("gemini", "google"):
        return bool(settings.gemini_api_key and settings.gemini_api_key.strip())
    if provider == "openai":
        return bool(settings.openai_api_key and settings.openai_api_key.strip())
    if provider == "anthropic":
        return bool(settings.anthropic_api_key and settings.anthropic_api_key.strip())
    return False


def get_runtime_settings() -> Settings:
    """Charge les paramètres `.env` à jour."""
    return Settings()


def create_app(
    *,
    settings_provider: Callable[[], Settings] = get_runtime_settings,
    collectors_factory: Optional[Callable[[Settings], list[BaseCollector]]] = None,
    llm_factory: Optional[Callable[[Settings], BaseLLMProvider]] = None,
) -> FastAPI:
    """Construit et configure l'application FastAPI (facilite les tests unitaires)."""
    application = FastAPI(
        title="Veille Scientifique & Tendances IA — API",
        version="0.2.0",
        description="API REST de collecte scientifique, stockage SQLite et résumés structurés LLM.",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Initialisation du moteur SQLite (partagé par l'instance de l'application)
    initial_settings = settings_provider()
    initial_settings.ensure_data_dirs()
    engine = create_db_engine(initial_settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    article_repo = ArticleRepository(session_factory)
    summary_repo = SummaryRepository(session_factory)

    def _build_collectors(settings: Settings) -> list[BaseCollector]:
        if collectors_factory is not None:
            return collectors_factory(settings)
        return build_active_collectors(settings)

    def _build_llm(settings: Settings) -> BaseLLMProvider:
        if llm_factory is not None:
            return llm_factory(settings)
        return create_llm_provider(settings)

    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/config", response_model=ConfigStatusResponse)
    def get_config(settings: Settings = Depends(settings_provider)) -> ConfigStatusResponse:
        return ConfigStatusResponse(
            llm_provider=settings.llm_provider,
            llm_model=settings.llm_model,
            llm_key_configured=_is_llm_key_configured(settings),
            available_sources=get_available_source_names(settings),
        )

    @application.get("/api/articles", response_model=ArticlesListResponse)
    def list_articles(
        source: Optional[str] = Query(default=None),
        article_type: Optional[str] = Query(default=None, alias="type"),
        year_from: Optional[int] = Query(default=None),
        year_to: Optional[int] = Query(default=None),
        q: Optional[str] = Query(default=None),
    ) -> ArticlesListResponse:
        articles = article_repo.list_articles(
            source=source if source and source != "all" else None,
            year_from=year_from,
            year_to=year_to,
        )
        if article_type and article_type != "all":
            articles = [a for a in articles if a.type.value == article_type]
        if q and q.strip():
            needle = q.strip().lower()
            articles = [
                a
                for a in articles
                if needle in a.titre.lower()
                or needle in a.abstract.lower()
                or any(needle in kw.lower() for kw in a.mots_cles)
            ]

        summaries_by_id = {s.article_id: s for s in summary_repo.list_summaries()}
        items = [
            ArticleWithSummary(article=art, summary=summaries_by_id.get(art.id))
            for art in articles
        ]

        return ArticlesListResponse(
            items=items,
            total_db=article_repo.count(),
            total_summaries=summary_repo.count(),
        )

    @application.delete("/api/articles")
    def clear_articles() -> dict[str, int]:
        """Vide complètement la base SQLite (résumés et articles) pour repartir à 0."""
        deleted_summaries = summary_repo.clear_all()
        deleted_articles = article_repo.clear_all()
        return {
            "deleted_articles": deleted_articles,
            "deleted_summaries": deleted_summaries,
        }

    @application.post("/api/collect", response_model=CollectionResult)
    def collect_articles(
        payload: CollectRequest,
        settings: Settings = Depends(settings_provider),
    ) -> CollectionResult:
        if payload.year_from > payload.year_to:
            raise HTTPException(
                status_code=400,
                detail="year_from doit être inférieur ou égal à year_to.",
            )
        if not payload.sources:
            raise HTTPException(
                status_code=400,
                detail="Sélectionnez au moins une source.",
            )

        service = CollectionService(
            repository=article_repo,
            collectors=_build_collectors(settings),
        )
        return service.collect(
            query=payload.query,
            year_from=payload.year_from,
            year_to=payload.year_to,
            limit_per_source=payload.limit_per_source,
            sources=payload.sources,
        )

    @application.post("/api/summarize", response_model=SummarizationResult)
    def summarize_batch(
        payload: SummarizeBatchRequest,
        settings: Settings = Depends(settings_provider),
    ) -> SummarizationResult:
        try:
            llm_provider = _build_llm(settings)
        except LLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if payload.article_ids is not None:
            articles = [
                art
                for art_id in payload.article_ids
                if (art := article_repo.get_by_id(art_id)) is not None
            ]
        else:
            articles = article_repo.list_articles()

        service = SummarizerService(
            llm_provider=llm_provider,
            summary_repository=summary_repo,
        )
        return service.summarize_many(articles, force_refresh=payload.force_refresh)

    @application.post("/api/articles/{article_id:path}/summarize", response_model=SummarizeOneResponse)
    def summarize_single_article(
        article_id: str,
        payload: SummarizeOneRequest,
        settings: Settings = Depends(settings_provider),
    ) -> SummarizeOneResponse:
        article = article_repo.get_by_id(article_id)
        if article is None:
            raise HTTPException(status_code=404, detail=f"Article introuvable : {article_id}")

        try:
            llm_provider = _build_llm(settings)
            service = SummarizerService(
                llm_provider=llm_provider,
                summary_repository=summary_repo,
            )
            summary, from_cache = service.summarize_article(
                article, force_refresh=payload.force_refresh
            )
        except LLMError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return SummarizeOneResponse(summary=summary, from_cache=from_cache)

    return application


app = create_app()
