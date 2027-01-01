"""Microservice Analyse — Résumé structuré par LLM (Gemini / OpenAI / Anthropic / Ollama).

Lancement local :
    uvicorn app.microservices.analyse.main:app --host 0.0.0.0 --port 8002
"""

from __future__ import annotations

import socket
from typing import Any, Callable, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.llm import BaseLLMProvider, LLMError, LLMResponseFormatError, create_llm_provider
from app.llm.prompts import load_prompt
from app.models.schemas import (
    Article,
    ArticleSummary,
    QuantitativeTrendSummary,
    ThemeCluster,
    TrendReport,
)
from app.services.clustering import synthesize_cluster_with_llm
from app.services.metrics import record_llm_call, setup_prometheus_metrics
from app.services.rag import predict_trends_with_llm

_REQUIRED_SUMMARY_KEYS = (
    "probleme",
    "methode",
    "resultats",
    "limites",
    "mots_cles",
    "contribution_principale",
)


class SummarizeArticlePayload(BaseModel):
    """Requête d'analyse LLM pour un article scientifique."""

    article: Article


class SummarizeArticleResponse(BaseModel):
    """Réponse structurée du microservice `analyse`."""

    summary: ArticleSummary
    served_by: str


class SynthesizeClusterPayload(BaseModel):
    """Requête de synthèse fusionnée d'un cluster thématique."""

    cluster_id: int
    articles: list[Article]
    summaries: list[ArticleSummary] = []


class SynthesizeClusterResponse(BaseModel):
    """Thème nommé et synthétisé par le microservice `analyse`."""

    cluster: ThemeCluster
    served_by: str


class PredictTrendsPayload(BaseModel):
    """Requête RAG prédictive envoyée par `gestion` à `analyse`."""

    domaine: str
    question: str
    articles: list[Article]
    clusters: list[ThemeCluster]
    stats: QuantitativeTrendSummary
    rag_hits: list[dict[str, Any]] = []


class PredictTrendsResponse(BaseModel):
    """Rapport RAG prédictif généré par le microservice `analyse`."""

    report: TrendReport
    served_by: str


def _get_settings() -> Settings:
    return Settings()


def _resolve_instance_name(settings: Settings) -> str:
    return settings.instance_name.strip() or f"analyse-{socket.gethostname()}"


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


def _build_user_prompt(template: str, article: Article) -> str:
    auteurs = ", ".join(article.auteurs) if article.auteurs else "Non précisés"
    mots_cles = ", ".join(article.mots_cles) if article.mots_cles else "Aucun"
    abstract = article.abstract.strip() if article.abstract else "Abstract indisponible."
    return template.format(
        article_id=article.id,
        titre=article.titre,
        auteurs=auteurs,
        annee=article.annee,
        source=article.source,
        mots_cles=mots_cles,
        abstract=abstract,
    )


def _validate_summary(
    article_id: str, payload: dict[str, Any], llm_provider: BaseLLMProvider
) -> ArticleSummary:
    missing = [key for key in _REQUIRED_SUMMARY_KEYS if key not in payload]
    if missing:
        raise LLMResponseFormatError(
            f"Clés manquantes dans le résumé JSON pour '{article_id}' : {missing}"
        )
    try:
        return ArticleSummary(
            article_id=article_id,
            probleme=str(payload["probleme"]).strip(),
            methode=str(payload["methode"]).strip(),
            resultats=str(payload["resultats"]).strip(),
            limites=str(payload["limites"]).strip(),
            mots_cles=payload["mots_cles"],
            contribution_principale=str(payload["contribution_principale"]).strip(),
            llm_provider=llm_provider.provider_name,
            llm_model=llm_provider.model,
        )
    except ValidationError as exc:
        raise LLMResponseFormatError(f"Validation Pydantic échouée : {exc}") from exc


def create_analyse_app(
    *,
    settings_provider: Callable[[], Settings] = _get_settings,
    llm_factory: Optional[Callable[[Settings], BaseLLMProvider]] = None,
) -> FastAPI:
    """Crée l'application FastAPI du microservice `analyse`."""
    application = FastAPI(
        title="SciPulse — Microservice Analyse LLM",
        version="1.0.0",
        description="Microservice dédié à l'inférence LLM pour les résumés structurés.",
    )
    setup_prometheus_metrics(application, service_name="analyse")

    system_prompt = load_prompt("summarize_article_system.txt")
    user_template = load_prompt("summarize_article_user.txt")

    @application.middleware("http")
    async def attach_instance_header(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-Service-Instance"] = _resolve_instance_name(settings_provider())
        return response

    def _build_llm(settings: Settings) -> BaseLLMProvider:
        if llm_factory is not None:
            return llm_factory(settings)
        return create_llm_provider(settings)

    @application.get("/health")
    @application.get("/analyse/health")
    def health(settings: Settings = Depends(settings_provider)) -> dict[str, object]:
        return {
            "status": "ok",
            "service": "analyse",
            "instance": _resolve_instance_name(settings),
            "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model,
            "llm_key_configured": _is_llm_key_configured(settings),
        }

    @application.post("/internal/summarize", response_model=SummarizeArticleResponse)
    @application.post("/analyse/summarize", response_model=SummarizeArticleResponse)
    def summarize_article(
        payload: SummarizeArticlePayload,
        settings: Settings = Depends(settings_provider),
    ) -> SummarizeArticleResponse:
        try:
            llm_provider = _build_llm(settings)
            user_prompt = _build_user_prompt(user_template, payload.article)
            raw_json = llm_provider.generate_json(
                user_prompt,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            summary = _validate_summary(payload.article.id, raw_json, llm_provider)
            record_llm_call("summarize", "ok")
        except LLMError as exc:
            record_llm_call("summarize", "error")
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return SummarizeArticleResponse(
            summary=summary,
            served_by=_resolve_instance_name(settings),
        )

    @application.post("/internal/synthesize-cluster", response_model=SynthesizeClusterResponse)
    @application.post("/analyse/synthesize-cluster", response_model=SynthesizeClusterResponse)
    def synthesize_cluster_endpoint(
        payload: SynthesizeClusterPayload,
        settings: Settings = Depends(settings_provider),
    ) -> SynthesizeClusterResponse:
        if not payload.articles:
            raise HTTPException(status_code=400, detail="Le cluster ne contient aucun article.")
        try:
            llm_provider = _build_llm(settings)
            summaries_by_id = {s.article_id: s for s in payload.summaries}
            cluster = synthesize_cluster_with_llm(
                cluster_id=payload.cluster_id,
                articles=payload.articles,
                summaries_by_id=summaries_by_id,
                llm_provider=llm_provider,
            )
            record_llm_call("synthesize_cluster", "ok")
        except LLMError as exc:
            record_llm_call("synthesize_cluster", "error")
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return SynthesizeClusterResponse(
            cluster=cluster,
            served_by=_resolve_instance_name(settings),
        )

    @application.post("/internal/predict-trends", response_model=PredictTrendsResponse)
    @application.post("/analyse/predict-trends", response_model=PredictTrendsResponse)
    def predict_trends_endpoint(
        payload: PredictTrendsPayload,
        settings: Settings = Depends(settings_provider),
    ) -> PredictTrendsResponse:
        if not payload.articles:
            raise HTTPException(status_code=400, detail="Le corpus est vide.")
        try:
            llm_provider = _build_llm(settings)
            report = predict_trends_with_llm(
                domaine=payload.domaine,
                question=payload.question,
                articles=payload.articles,
                clusters=payload.clusters,
                stats=payload.stats,
                rag_hits=payload.rag_hits,
                llm_provider=llm_provider,
            )
            record_llm_call("predict_trends", "ok")
        except LLMError as exc:
            record_llm_call("predict_trends", "error")
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return PredictTrendsResponse(
            report=report,
            served_by=_resolve_instance_name(settings),
        )

    return application


app = create_analyse_app()
