"""Instrumentation Prometheus pour les microservices SciPulse AI.

Expose un endpoint `/metrics` au format OpenMetrics / Prometheus sur chaque microservice
(`gestion`, `collecte`, `analyse`) avec :
- Métriques HTTP standard (volume de requêtes, latence histogramme, requêtes en cours)
- Métriques métier & IA (collecte, cache vs LLM, score de Silhouette, citations RAG, circuit breakers)
"""

from __future__ import annotations

import time
from typing import Optional

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    REGISTRY,
    generate_latest,
)

# ---------------------------------------------------------------------------
# Métriques HTTP communes à tous les microservices
# ---------------------------------------------------------------------------
HTTP_REQUESTS_TOTAL = Counter(
    "scipulse_http_requests_total",
    "Nombre total de requêtes HTTP traitées par microservice.",
    labelnames=("service", "method", "endpoint", "status_code"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "scipulse_http_request_duration_seconds",
    "Durée de traitement des requêtes HTTP en secondes.",
    labelnames=("service", "method", "endpoint"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 45.0),
)

HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "scipulse_http_requests_in_progress",
    "Nombre de requêtes HTTP actuellement en cours de traitement.",
    labelnames=("service",),
)

# ---------------------------------------------------------------------------
# Métriques métier & pipeline IA
# ---------------------------------------------------------------------------
ARTICLES_COLLECTED_TOTAL = Counter(
    "scipulse_articles_collected_total",
    "Articles collectés et traités par SciPulse AI.",
    labelnames=("outcome",),  # inserted | duplicate
)

COLLECTOR_REQUESTS_TOTAL = Counter(
    "scipulse_collector_requests_total",
    "Appels effectués vers les sources scientifiques externes.",
    labelnames=("source", "status"),  # ok | error
)

SUMMARIES_TOTAL = Counter(
    "scipulse_summaries_total",
    "Résumés structurés produits (cache SQLite vs appel LLM vs erreur).",
    labelnames=("origin",),  # cache | llm | error
)

LLM_CALLS_TOTAL = Counter(
    "scipulse_llm_calls_total",
    "Appels d'inférence exécutés par le microservice analyse.",
    labelnames=("operation", "status"),  # summarize | synthesize_cluster | predict_trends
)

DB_ARTICLES_TOTAL = Gauge(
    "scipulse_db_articles_total",
    "Nombre courant d'articles persistés dans SQLite.",
)

DB_SUMMARIES_TOTAL = Gauge(
    "scipulse_db_summaries_total",
    "Nombre courant de résumés structurés en cache SQLite.",
)

CLUSTERING_CLUSTERS_COUNT = Gauge(
    "scipulse_clustering_clusters_count",
    "Nombre de thèmes détectés lors du dernier clustering KMeans.",
)

CLUSTERING_SILHOUETTE_SCORE = Gauge(
    "scipulse_clustering_silhouette_score",
    "Score de Silhouette du dernier clustering KMeans (-1 à +1).",
)

RAG_CITATIONS_VERIFIED = Gauge(
    "scipulse_rag_citations_verified",
    "Nombre de citations [id] vérifiées dans le dernier rapport RAG.",
)

RAG_CITATIONS_REMOVED = Gauge(
    "scipulse_rag_citations_removed",
    "Nombre de citations hallucinées filtrées dans le dernier rapport RAG.",
)

CIRCUIT_BREAKER_STATE = Gauge(
    "scipulse_circuit_breaker_state",
    "État du circuit breaker inter-services (0=closed, 1=half-open, 2=open).",
    labelnames=("target_service",),
)

AUTH_EVENTS_TOTAL = Counter(
    "scipulse_auth_events_total",
    "Événements d'authentification traités par le microservice auth.",
    labelnames=("event", "status"),  # register | login | verify
)


def _extract_route_template(request: Request) -> str:
    """Résout le gabarit de route FastAPI pour éviter l'explosion de cardinalité."""
    route = request.scope.get("route")
    path_template = getattr(route, "path", None)
    if isinstance(path_template, str) and path_template:
        return path_template
    return request.url.path


def setup_prometheus_metrics(
    application: FastAPI,
    *,
    service_name: str,
    registry: CollectorRegistry = REGISTRY,
) -> None:
    """Enregistre le middleware HTTP Prometheus et la route publique `GET /metrics`."""

    @application.middleware("http")
    async def prometheus_http_middleware(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        if request.url.path == "/metrics":
            return await call_next(request)

        HTTP_REQUESTS_IN_PROGRESS.labels(service=service_name).inc()
        start = time.perf_counter()
        status_code = 500
        try:
            response: Response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            endpoint = _extract_route_template(request)
            method = request.method.upper()
            HTTP_REQUESTS_IN_PROGRESS.labels(service=service_name).dec()
            HTTP_REQUESTS_TOTAL.labels(
                service=service_name,
                method=method,
                endpoint=endpoint,
                status_code=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                service=service_name,
                method=method,
                endpoint=endpoint,
            ).observe(elapsed)

    @application.get("/metrics", include_in_schema=False)
    def metrics_endpoint() -> Response:
        """Expose les métriques au format texte Prometheus (scrapé par le serveur Prometheus)."""
        return Response(
            content=generate_latest(registry),
            media_type=CONTENT_TYPE_LATEST,
        )


def record_collection(inserted: int, duplicates: int) -> None:
    """Incrémente les compteurs d'articles insérés et dédoublonnés."""
    if inserted > 0:
        ARTICLES_COLLECTED_TOTAL.labels(outcome="inserted").inc(inserted)
    if duplicates > 0:
        ARTICLES_COLLECTED_TOTAL.labels(outcome="duplicate").inc(duplicates)


def record_collector_call(source: str, status: str) -> None:
    """Enregistre un appel vers un collecteur scientifique (ok / error)."""
    COLLECTOR_REQUESTS_TOTAL.labels(source=source, status=status).inc()


def record_summary(origin: str) -> None:
    """Enregistre l'origine d'un résumé structuré (`cache`, `llm`, `error`)."""
    SUMMARIES_TOTAL.labels(origin=origin).inc()


def record_llm_call(operation: str, status: str) -> None:
    """Enregistre un appel d'inférence du microservice `analyse`."""
    LLM_CALLS_TOTAL.labels(operation=operation, status=status).inc()


def update_db_counts(articles_count: int, summaries_count: int) -> None:
    """Met à jour les jauges SQLite (articles & résumés en cache)."""
    DB_ARTICLES_TOTAL.set(max(0, int(articles_count)))
    DB_SUMMARIES_TOTAL.set(max(0, int(summaries_count)))


def record_clustering_metrics(clusters_count: int, silhouette: Optional[float]) -> None:
    """Met à jour les jauges de qualité du clustering KMeans."""
    CLUSTERING_CLUSTERS_COUNT.set(max(0, int(clusters_count)))
    if silhouette is not None:
        CLUSTERING_SILHOUETTE_SCORE.set(float(silhouette))


def record_rag_metrics(verified_citations: int, removed_citations: int) -> None:
    """Met à jour les jauges anti-hallucination du RAG prédictif."""
    RAG_CITATIONS_VERIFIED.set(max(0, int(verified_citations)))
    RAG_CITATIONS_REMOVED.set(max(0, int(removed_citations)))


def update_circuit_breaker_metric(target_service: str, state: str) -> None:
    """Traduit l'état textuel d'aiobreaker en jauge numérique pour Grafana."""
    normalized = state.strip().lower()
    if "open" in normalized and "half" not in normalized:
        value = 2
    elif "half" in normalized:
        value = 1
    else:
        value = 0
    CIRCUIT_BREAKER_STATE.labels(target_service=target_service).set(value)


def record_auth_event(event: str, status: str) -> None:
    """Enregistre un événement du microservice `auth` (`register`, `login`, `verify`)."""
    AUTH_EVENTS_TOTAL.labels(event=event, status=status).inc()
