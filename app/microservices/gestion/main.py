"""Microservice Gestion — Orchestrateur & Persistance SQLite.

Appelle `collecte` (http://collecte:8001) et `analyse` (http://analyse:8002)
via le DNS interne Docker Compose, avec `httpx.AsyncClient` et un circuit breaker `aiobreaker`.

Lancement local :
    uvicorn app.microservices.gestion.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import socket
import time
from typing import Callable, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx
from pydantic import BaseModel, Field

from app.collectors import get_available_source_names
from app.config import Settings
from app.microservices.auth.main import create_auth_app
from app.microservices.http_client import (
    InterServiceClientError,
    InterServiceError,
    ResilientServiceClient,
    ServiceCircuitOpenError,
)
from app.models import (
    Article,
    ArticleRepository,
    ArticleSummary,
    AuthResponse,
    ClusterRepository,
    ClusteringResult,
    CollectionResult,
    LoginRequest,
    RegisterRequest,
    SummarizationResult,
    SummaryRepository,
    ThemeCluster,
    TrendReport,
    TrendReportRepository,
    UserPublic,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.services.auth import AuthError, decode_access_token
from app.services.clustering import (
    compute_clustering_silhouette,
    fallback_cluster_synthesis,
    partition_embeddings_kmeans,
)
from app.services.embedder import EmbedderService
from app.services.metrics import (
    record_clustering_metrics,
    record_collection,
    record_rag_metrics,
    record_summary,
    setup_prometheus_metrics,
    update_circuit_breaker_metric,
    update_db_counts,
)
from app.services.mlflow_tracker import MLflowTrackerService
from app.services.pdf_exporter import generate_trend_report_pdf
from app.services.rag import fallback_trend_report
from app.services.trend_analyzer import TrendAnalyzerService

logger = logging.getLogger(__name__)


class ConfigStatusResponse(BaseModel):
    """État de configuration exposé au frontend."""

    llm_provider: str
    llm_model: str
    llm_key_configured: bool
    available_sources: list[str]
    architecture: str = "microservices"


class ArticleWithSummary(BaseModel):
    article: Article
    summary: Optional[ArticleSummary] = None


class ArticlesListResponse(BaseModel):
    items: list[ArticleWithSummary]
    total_db: int
    total_summaries: int


class CollectRequest(BaseModel):
    query: str = Field(..., min_length=1)
    year_from: int = Field(2024, ge=1900, le=2100)
    year_to: int = Field(2026, ge=1900, le=2100)
    limit_per_source: int = Field(5, ge=1, le=50)
    sources: list[str] = Field(default_factory=lambda: ["arxiv", "openalex"])


class SummarizeBatchRequest(BaseModel):
    article_ids: Optional[list[str]] = None
    force_refresh: bool = False


class SummarizeOneRequest(BaseModel):
    force_refresh: bool = False


class SummarizeOneResponse(BaseModel):
    summary: ArticleSummary
    from_cache: bool
    served_by: Optional[str] = None


class AnalyzeThemesRequest(BaseModel):
    """Paramètres d'indexation ChromaDB et de clustering thématique."""

    n_clusters: Optional[int] = Field(default=None, ge=1, le=12)
    article_ids: Optional[list[str]] = None


class AnalyzeTrendsRequest(BaseModel):
    """Paramètres de l'analyse quantitative et du RAG prédictif."""

    domaine: str = Field(default="Intelligence Artificielle", min_length=1)
    question: str = Field(
        default="Vers quoi tend le domaine dans les 1 à 3 prochaines années ?",
        min_length=1,
    )
    top_k: int = Field(default=8, ge=1, le=20)
    article_ids: Optional[list[str]] = None


def _get_settings() -> Settings:
    return Settings()


def _resolve_instance_name(settings: Settings) -> str:
    return settings.instance_name.strip() or f"gestion-{socket.gethostname()}"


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


def create_gestion_app(
    *,
    settings_provider: Callable[[], Settings] = _get_settings,
    auth_client: Optional[ResilientServiceClient] = None,
    collecte_client: Optional[ResilientServiceClient] = None,
    analyse_client: Optional[ResilientServiceClient] = None,
    embedder_service: Optional[EmbedderService] = None,
    mlflow_tracker: Optional[MLflowTrackerService] = None,
) -> FastAPI:
    """Construit le microservice `gestion` (orchestrateur + SQLite + clients HTTPX/aiobreaker)."""
    application = FastAPI(
        title="SciPulse — Microservice Gestion (Orchestrateur)",
        version="1.0.0",
        description=(
            "Orchestrateur SQLite appelant `collecte` et `analyse` via DNS interne Docker, "
            "httpx.AsyncClient et circuit breaker aiobreaker."
        ),
    )
    setup_prometheus_metrics(application, service_name="gestion")

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8080",
            "http://127.0.0.1:8080",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    initial_settings = settings_provider()
    initial_settings.ensure_data_dirs()
    engine = create_db_engine(initial_settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    article_repo = ArticleRepository(session_factory)
    summary_repo = SummaryRepository(session_factory)
    cluster_repo = ClusterRepository(session_factory)
    trend_repo = TrendReportRepository(session_factory)
    update_db_counts(article_repo.count(), summary_repo.count())
    trend_analyzer = TrendAnalyzerService()
    tracker = mlflow_tracker or MLflowTrackerService(
        enabled=initial_settings.mlflow_enabled,
        tracking_uri=initial_settings.mlflow_tracking_uri,
        artifact_root=initial_settings.mlflow_artifact_root,
        experiment_name=initial_settings.mlflow_experiment_name,
        ui_url=initial_settings.mlflow_ui_url,
    )
    embedder_holder: dict[str, Optional[EmbedderService]] = {"instance": embedder_service}
    bearer_scheme = HTTPBearer(auto_error=False)

    def require_current_user(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
        settings: Settings = Depends(settings_provider),
    ) -> UserPublic:
        """Validation stateless du jeton Bearer JWT émis par le microservice `auth`."""
        if credentials is None or not credentials.credentials:
            raise HTTPException(
                status_code=401,
                detail="Authentification requise : jeton Bearer JWT manquant.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            payload = decode_access_token(credentials.credentials, settings)
            user_id = int(payload["sub"])
            email = str(payload.get("email") or "")
            full_name = str(payload.get("name") or "")
            role = str(payload.get("role") or "researcher")
            if not email:
                raise AuthError("Jeton JWT incomplet (claim 'email' manquant).")
        except (AuthError, ValueError) as exc:
            raise HTTPException(
                status_code=401,
                detail=str(exc),
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        return UserPublic(id=user_id, email=email, full_name=full_name, role=role)

    def _get_embedder(settings: Settings) -> EmbedderService:
        if embedder_holder["instance"] is None:
            embedder_holder["instance"] = EmbedderService(
                persist_dir=settings.chroma_persist_dir,
                model_name=settings.embedding_model,
            )
        return embedder_holder["instance"]

    # Clients inter-services persistants (conservent l'état des circuit breakers aiobreaker)
    if auth_client is not None:
        svc_auth = auth_client
    elif initial_settings.database_url == "sqlite:///:memory:":
        # En tests unitaires in-memory, câble automatiquement un microservice `auth` ASGI isolé
        in_memory_auth_app = create_auth_app(
            settings_provider=lambda: settings_provider().model_copy(
                update={"auth_database_url": "sqlite:///:memory:"}
            )
        )
        svc_auth = ResilientServiceClient(
            service_name="auth",
            base_url="http://auth:8003",
            timeout_seconds=initial_settings.inter_service_timeout_seconds,
            fail_max=initial_settings.circuit_breaker_fail_max,
            reset_timeout_seconds=initial_settings.circuit_breaker_reset_seconds,
            transport=httpx.ASGITransport(app=in_memory_auth_app),
        )
    else:
        svc_auth = ResilientServiceClient(
            service_name="auth",
            base_url=initial_settings.auth_service_url,
            timeout_seconds=initial_settings.inter_service_timeout_seconds,
            fail_max=initial_settings.circuit_breaker_fail_max,
            reset_timeout_seconds=initial_settings.circuit_breaker_reset_seconds,
        )

    svc_collecte = collecte_client or ResilientServiceClient(
        service_name="collecte",
        base_url=initial_settings.collecte_service_url,
        timeout_seconds=initial_settings.inter_service_timeout_seconds,
        fail_max=initial_settings.circuit_breaker_fail_max,
        reset_timeout_seconds=initial_settings.circuit_breaker_reset_seconds,
    )
    svc_analyse = analyse_client or ResilientServiceClient(
        service_name="analyse",
        base_url=initial_settings.analyse_service_url,
        timeout_seconds=initial_settings.inter_service_timeout_seconds,
        fail_max=initial_settings.circuit_breaker_fail_max,
        reset_timeout_seconds=initial_settings.circuit_breaker_reset_seconds,
    )

    @application.middleware("http")
    async def attach_instance_header(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-Service-Instance"] = _resolve_instance_name(settings_provider())
        return response

    @application.get("/api/health")
    def health(settings: Settings = Depends(settings_provider)) -> dict[str, str]:
        return {
            "status": "ok",
            "service": "gestion",
            "instance": _resolve_instance_name(settings),
        }

    # -----------------------------------------------------------------------
    # Relais vers le microservice dédié `auth` (en prod Traefik route /api/auth directement)
    # -----------------------------------------------------------------------

    @application.post("/api/auth/register", response_model=AuthResponse, status_code=201)
    async def register(payload: RegisterRequest) -> AuthResponse:
        """Délègue l'inscription au microservice `auth` via HTTPX + aiobreaker."""
        try:
            data, _ = await svc_auth.post_json("/internal/register", payload.model_dump())
            return AuthResponse(**data)
        except InterServiceClientError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ServiceCircuitOpenError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except InterServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.post("/api/auth/login", response_model=AuthResponse)
    async def login(payload: LoginRequest) -> AuthResponse:
        """Délègue la connexion au microservice `auth` via HTTPX + aiobreaker."""
        try:
            data, _ = await svc_auth.post_json("/internal/login", payload.model_dump())
            return AuthResponse(**data)
        except InterServiceClientError as exc:
            headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
            raise HTTPException(
                status_code=exc.status_code, detail=exc.detail, headers=headers
            ) from exc
        except ServiceCircuitOpenError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except InterServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.get("/api/auth/me", response_model=UserPublic)
    def get_me(current_user: UserPublic = Depends(require_current_user)) -> UserPublic:
        """Retourne le profil de l'utilisateur authentifié via son jeton Bearer."""
        return current_user

    @application.get("/api/config", response_model=ConfigStatusResponse)
    def get_config(
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> ConfigStatusResponse:
        return ConfigStatusResponse(
            llm_provider=settings.llm_provider,
            llm_model=settings.llm_model,
            llm_key_configured=_is_llm_key_configured(settings),
            available_sources=get_available_source_names(settings),
            architecture="microservices",
        )

    @application.get("/api/microservices/status")
    async def microservices_status(
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> dict[str, object]:
        """Expose l'état en direct des 4 microservices, du DNS interne et des circuit breakers."""
        auth_health = await svc_auth.check_health("/auth/health")
        collecte_health = await svc_collecte.check_health("/collecte/health")
        analyse_health = await svc_analyse.check_health("/analyse/health")
        update_circuit_breaker_metric("auth", str(auth_health.get("circuit_breaker", "closed")))
        update_circuit_breaker_metric("collecte", str(collecte_health.get("circuit_breaker", "closed")))
        update_circuit_breaker_metric("analyse", str(analyse_health.get("circuit_breaker", "closed")))
        update_db_counts(article_repo.count(), summary_repo.count())
        return {
            "gateway": "Traefik v3 (routage HTTP, load balancing, rate limiting)",
            "dns_discovery": "DNS interne Docker Compose",
            "http_client": "httpx.AsyncClient + aiobreaker",
            "config_engine": "pydantic-settings",
            "services": [
                {
                    "service": "gestion",
                    "url": "http://gestion:8000",
                    "status": "online",
                    "instance": _resolve_instance_name(settings),
                    "circuit_breaker": "n/a",
                    "fail_counter": 0,
                },
                auth_health,
                collecte_health,
                analyse_health,
            ],
        }

    @application.get("/api/articles", response_model=ArticlesListResponse)
    def list_articles(
        _: UserPublic = Depends(require_current_user),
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
    def clear_articles(
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> dict[str, int]:
        deleted_summaries = summary_repo.clear_all()
        deleted_articles = article_repo.clear_all()
        deleted_clusters = cluster_repo.clear_all()
        deleted_reports = trend_repo.clear_all()
        try:
            _get_embedder(settings).clear()
        except Exception as exc:
            logger.warning("Impossible de vider ChromaDB : %s", exc)
        update_db_counts(0, 0)
        return {
            "deleted_articles": deleted_articles,
            "deleted_summaries": deleted_summaries,
            "deleted_clusters": deleted_clusters,
            "deleted_reports": deleted_reports,
        }

    @application.post("/api/collect", response_model=CollectionResult)
    async def collect_articles(
        payload: CollectRequest,
        _: UserPublic = Depends(require_current_user),
    ) -> CollectionResult:
        """Délègue la collecte au microservice `collecte` via HTTPX + aiobreaker puis persiste en SQLite."""
        if payload.year_from > payload.year_to:
            raise HTTPException(
                status_code=400,
                detail="year_from doit être inférieur ou égal à year_to.",
            )
        if not payload.sources:
            raise HTTPException(status_code=400, detail="Sélectionnez au moins une source.")

        try:
            data, _ = await svc_collecte.post_json("/internal/search", payload.model_dump())
        except ServiceCircuitOpenError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except InterServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        fetched_articles = [Article(**item) for item in data.get("articles", [])]
        inserted, db_dups = article_repo.save_many(fetched_articles)
        total_dups = int(data.get("total_doublons_lot", 0)) + db_dups
        record_collection(inserted=inserted, duplicates=total_dups)
        update_db_counts(article_repo.count(), summary_repo.count())

        return CollectionResult(
            articles=fetched_articles,
            total_recuperes=int(data.get("total_recuperes", len(fetched_articles))),
            total_inseres=inserted,
            total_doublons=total_dups,
            erreurs_par_source=dict(data.get("erreurs_par_source", {})),
        )

    async def _summarize_one_via_analyse(
        article: Article, *, force_refresh: bool
    ) -> tuple[ArticleSummary, bool, Optional[str]]:
        if not force_refresh:
            cached = summary_repo.get_by_article_id(article.id)
            if cached is not None:
                record_summary("cache")
                return cached, True, "sqlite-cache"

        data, instance_id = await svc_analyse.post_json(
            "/internal/summarize",
            {"article": article.model_dump(mode="json")},
        )
        summary = ArticleSummary(**data["summary"])
        summary_repo.save_summary(summary)
        record_summary("llm")
        update_db_counts(article_repo.count(), summary_repo.count())
        return summary, False, instance_id or data.get("served_by")

    @application.post("/api/summarize", response_model=SummarizationResult)
    async def summarize_batch(
        payload: SummarizeBatchRequest,
        _: UserPublic = Depends(require_current_user),
    ) -> SummarizationResult:
        """Orchestre le résumé en lot : lit le cache SQLite, sinon appelle le microservice `analyse`."""
        if payload.article_ids is not None:
            articles = [
                art
                for art_id in payload.article_ids
                if (art := article_repo.get_by_id(art_id)) is not None
            ]
        else:
            articles = article_repo.list_articles()

        summaries: list[ArticleSummary] = []
        from_cache_count = 0
        generated_count = 0
        errors: dict[str, str] = {}

        for article in articles:
            try:
                summary, from_cache, _ = await _summarize_one_via_analyse(
                    article, force_refresh=payload.force_refresh
                )
                summaries.append(summary)
                if from_cache:
                    from_cache_count += 1
                else:
                    generated_count += 1
            except ServiceCircuitOpenError as exc:
                record_summary("error")
                errors[article.id] = str(exc)
                # Arrête immédiatement la boucle si le circuit breaker est ouvert
                break
            except InterServiceError as exc:
                record_summary("error")
                logger.error("[gestion] Erreur microservice analyse sur '%s' : %s", article.id, exc)
                errors[article.id] = str(exc)

        return SummarizationResult(
            summaries=summaries,
            total_from_cache=from_cache_count,
            total_generated=generated_count,
            erreurs_par_article=errors,
        )

    @application.post("/api/articles/{article_id:path}/summarize", response_model=SummarizeOneResponse)
    async def summarize_single_article(
        article_id: str,
        payload: SummarizeOneRequest,
        _: UserPublic = Depends(require_current_user),
    ) -> SummarizeOneResponse:
        article = article_repo.get_by_id(article_id)
        if article is None:
            raise HTTPException(status_code=404, detail=f"Article introuvable : {article_id}")

        try:
            summary, from_cache, served_by = await _summarize_one_via_analyse(
                article, force_refresh=payload.force_refresh
            )
        except ServiceCircuitOpenError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except InterServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return SummarizeOneResponse(
            summary=summary,
            from_cache=from_cache,
            served_by=served_by,
        )

    @application.get("/api/themes", response_model=ClusteringResult)
    def get_themes(
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> ClusteringResult:
        """Retourne les clusters thématiques persistés dans SQLite et le compteur ChromaDB."""
        embedder = _get_embedder(settings)
        clusters = cluster_repo.list_clusters()
        total_clustered = sum(c.nb_articles for c in clusters)
        return ClusteringResult(
            clusters=clusters,
            total_vecteurs_indexes=embedder.count(),
            total_articles_clusterises=total_clustered,
            methode_clustering="kmeans",
            embedding_model=embedder.model_name,
        )

    @application.post("/api/themes/analyze", response_model=ClusteringResult)
    async def analyze_themes(
        payload: AnalyzeThemesRequest,
        background_tasks: BackgroundTasks,
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> ClusteringResult:
        """Phase 3 : embeddings -> ChromaDB -> KMeans -> synthèses fusionnées via microservice `analyse`."""
        articles = article_repo.list_articles()
        if not articles:
            raise HTTPException(
                status_code=400,
                detail="Aucun article en base. Lancez d'abord une collecte.",
            )

        if payload.article_ids:
            wanted = set(payload.article_ids)
            articles = [art for art in articles if art.id in wanted]
            if not articles:
                raise HTTPException(
                    status_code=400,
                    detail="Aucun des articles sélectionnés n'a été trouvé en base.",
                )

        summaries_by_id = {s.article_id: s for s in summary_repo.list_summaries()}
        embedder = _get_embedder(settings)
        started = time.perf_counter()

        # 1. Indexation (upsert) dans ChromaDB
        embedder.index_articles(articles, summaries_by_id)
        target_ids = [art.id for art in articles]
        ids, embeddings, _ = embedder.get_embeddings(article_ids=target_ids)
        articles_by_id = {art.id: art for art in articles}

        # 2. Clustering KMeans sur les embeddings
        grouped = partition_embeddings_kmeans(
            ids,
            embeddings,
            n_clusters=payload.n_clusters,
        )
        silhouette = compute_clustering_silhouette(ids, embeddings, grouped)

        # 3. Synthèse fusionnée par cluster via microservice `analyse` (HTTPX + aiobreaker)
        clusters: list[ThemeCluster] = []
        for cluster_id, member_ids in grouped.items():
            member_articles = [
                articles_by_id[mid] for mid in member_ids if mid in articles_by_id
            ]
            if not member_articles:
                continue

            member_summaries = [
                summaries_by_id[art.id]
                for art in member_articles
                if art.id in summaries_by_id
            ]
            try:
                data, _ = await svc_analyse.post_json(
                    "/internal/synthesize-cluster",
                    {
                        "cluster_id": cluster_id,
                        "articles": [a.model_dump(mode="json") for a in member_articles],
                        "summaries": [s.model_dump(mode="json") for s in member_summaries],
                    },
                )
                clusters.append(ThemeCluster(**data["cluster"]))
            except (ServiceCircuitOpenError, InterServiceError) as exc:
                logger.warning(
                    "[gestion] Échec synthèse cluster %d via analyse (%s) -> fallback utilisé.",
                    cluster_id,
                    exc,
                )
                clusters.append(
                    fallback_cluster_synthesis(
                        cluster_id=cluster_id,
                        articles=member_articles,
                        summaries_by_id=summaries_by_id,
                    )
                )

        cluster_repo.replace_all(clusters)
        result = ClusteringResult(
            clusters=clusters,
            total_vecteurs_indexes=embedder.count(),
            total_articles_clusterises=len(ids),
            methode_clustering="kmeans",
            embedding_model=embedder.model_name,
        )
        duration_s = time.perf_counter() - started
        record_clustering_metrics(len(result.clusters), silhouette)
        background_tasks.add_task(
            tracker.log_clustering_run,
            result,
            requested_k=payload.n_clusters,
            silhouette=silhouette,
            duration_seconds=duration_s,
            llm_provider=settings.llm_provider,
            llm_model=settings.llm_model,
        )
        return result

    @application.get("/api/search/semantic")
    def semantic_search(
        _: UserPublic = Depends(require_current_user),
        q: str = Query(..., min_length=1),
        limit: int = Query(5, ge=1, le=20),
        settings: Settings = Depends(settings_provider),
    ) -> dict[str, object]:
        """Recherche sémantique dans ChromaDB (prépare le RAG de Phase 4)."""
        embedder = _get_embedder(settings)
        hits = embedder.search_similar(q, n_results=limit)
        return {"query": q, "results": hits}

    @application.get("/api/trends", response_model=Optional[TrendReport])
    def get_latest_trends(
        _: UserPublic = Depends(require_current_user),
    ) -> Optional[TrendReport]:
        """Retourne le dernier rapport d'analyse de tendances sauvegardé dans SQLite."""
        return trend_repo.get_latest()

    @application.post("/api/trends/analyze", response_model=TrendReport)
    async def analyze_trends(
        payload: AnalyzeTrendsRequest,
        background_tasks: BackgroundTasks,
        _: UserPublic = Depends(require_current_user),
        settings: Settings = Depends(settings_provider),
    ) -> TrendReport:
        """Phase 4 : Analyse quantitative + RAG ChromaDB + prédictions sourcées via `analyse`."""
        all_articles = article_repo.list_articles()
        if not all_articles:
            raise HTTPException(
                status_code=400,
                detail="Aucun article en base. Lancez d'abord une collecte.",
            )

        selected_ids: Optional[set[str]] = None
        if payload.article_ids:
            selected_ids = set(payload.article_ids)
            articles = [art for art in all_articles if art.id in selected_ids]
            if not articles:
                raise HTTPException(
                    status_code=400,
                    detail="Aucun des articles sélectionnés n'a été trouvé en base.",
                )
        else:
            articles = all_articles

        raw_clusters = cluster_repo.list_clusters()
        summaries_by_id = {s.article_id: s for s in summary_repo.list_summaries()}

        if selected_ids is not None:
            articles_by_id = {art.id: art for art in articles}
            filtered_clusters: list[ThemeCluster] = []
            covered_ids: set[str] = set()
            for cl in raw_clusters:
                kept_ids = [aid for aid in cl.article_ids if aid in selected_ids]
                if not kept_ids:
                    continue
                covered_ids.update(kept_ids)
                by_year: dict[int, int] = {}
                for aid in kept_ids:
                    yr = articles_by_id[aid].annee
                    by_year[yr] = by_year.get(yr, 0) + 1
                filtered_clusters.append(
                    cl.model_copy(
                        update={
                            "article_ids": kept_ids,
                            "nb_articles": len(kept_ids),
                            "articles_par_annee": dict(sorted(by_year.items())),
                        }
                    )
                )

            uncovered_articles = [art for art in articles if art.id not in covered_ids]
            if uncovered_articles:
                next_cid = (
                    max((c.cluster_id for c in filtered_clusters), default=-1) + 1
                )
                filtered_clusters.append(
                    fallback_cluster_synthesis(
                        cluster_id=next_cid,
                        articles=uncovered_articles,
                        summaries_by_id=summaries_by_id,
                    )
                )
            clusters = filtered_clusters
        else:
            clusters = raw_clusters

        if not clusters:
            raise HTTPException(
                status_code=400,
                detail="Aucun thème détecté. Lancez d'abord le clustering dans l'onglet Thèmes & ChromaDB.",
            )

        # 1. Statistiques quantitatives (croissance, thèmes émergents / en déclin)
        started = time.perf_counter()
        stats = trend_analyzer.analyze(articles, clusters)

        # 2. Récupération sémantique RAG (voie rapide directe si <= top_k articles sélectionnés)
        if selected_ids is not None and len(articles) <= payload.top_k:
            rag_hits = []
            for art in articles:
                summary = summaries_by_id.get(art.id)
                if summary is not None:
                    doc_text = (
                        f"Titre: {art.titre}\n"
                        f"Problème: {summary.probleme}\n"
                        f"Méthode: {summary.methode}\n"
                        f"Résultats: {summary.resultats}\n"
                        f"Contribution: {summary.contribution_principale}"
                    )
                else:
                    doc_text = f"Titre: {art.titre}\nAbstract: {art.abstract}"
                rag_hits.append(
                    {
                        "article_id": art.id,
                        "document": doc_text,
                        "score": 1.0,
                        "metadata": {
                            "titre": art.titre,
                            "annee": art.annee,
                            "source": art.source,
                        },
                    }
                )
        else:
            embedder = _get_embedder(settings)
            if embedder.count() == 0 and selected_ids is not None:
                embedder.index_articles(articles, summaries_by_id)
            rag_query = f"{payload.domaine} — {payload.question}"
            if selected_ids is not None:
                search_limit = max(payload.top_k, len(all_articles))
                raw_hits = embedder.search_similar(rag_query, n_results=search_limit)
                rag_hits = [
                    h for h in raw_hits if h.get("article_id") in selected_ids
                ][: payload.top_k]
            else:
                rag_hits = embedder.search_similar(rag_query, n_results=payload.top_k)

        # 3. Génération prédictive sourcée via microservice `analyse` (HTTPX + aiobreaker)
        try:
            data, _ = await svc_analyse.post_json(
                "/internal/predict-trends",
                {
                    "domaine": payload.domaine,
                    "question": payload.question,
                    "articles": [a.model_dump(mode="json") for a in articles],
                    "clusters": [c.model_dump(mode="json") for c in clusters],
                    "stats": stats.model_dump(mode="json"),
                    "rag_hits": rag_hits,
                },
            )
            report = TrendReport(**data["report"])
        except (ServiceCircuitOpenError, InterServiceError) as exc:
            logger.warning(
                "[gestion] Échec RAG prédictif via analyse (%s) -> rapport de secours.",
                exc,
            )
            report = fallback_trend_report(
                domaine=payload.domaine,
                question=payload.question,
                articles=articles,
                clusters=clusters,
                stats=stats,
            )

        trend_repo.save_report(report)
        duration_s = time.perf_counter() - started
        record_rag_metrics(
            verified_citations=len(report.citations_verifiees),
            removed_citations=len(report.citations_hors_corpus_filtrees),
        )
        background_tasks.add_task(
            tracker.log_rag_trends_run,
            report,
            top_k=payload.top_k,
            duration_seconds=duration_s,
            llm_provider=settings.llm_provider,
        )
        return report

    @application.get("/api/mlflow/runs")
    def list_mlflow_runs(
        _: UserPublic = Depends(require_current_user),
        limit: int = Query(15, ge=1, le=50),
    ) -> dict[str, object]:
        """Retourne les dernières expériences enregistrées dans MLflow Tracking."""
        return tracker.list_recent_runs(limit=limit)

    @application.get("/api/trends/export/markdown")
    def export_trends_markdown(
        _: UserPublic = Depends(require_current_user),
    ) -> PlainTextResponse:
        """Exporte le dernier rapport de tendances au format Markdown téléchargeable."""
        report = trend_repo.get_latest()
        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Aucun rapport de tendances disponible. Générez-en un d'abord.",
            )
        return PlainTextResponse(
            content=report.rapport_markdown,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="rapport-tendances-scipulse.md"'
            },
        )

    @application.get("/api/trends/export/pdf")
    def export_trends_pdf(
        _: UserPublic = Depends(require_current_user),
    ) -> Response:
        """Exporte le dernier rapport de tendances en fichier PDF binaire téléchargeable."""
        report = trend_repo.get_latest()
        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Aucun rapport de tendances disponible. Générez-en un d'abord.",
            )
        articles_by_id = {a.id: a for a in article_repo.list_articles()}
        pdf_bytes = generate_trend_report_pdf(report, articles_by_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="rapport-tendances-scipulse.pdf"'
            },
        )

    return application


app = create_gestion_app()
