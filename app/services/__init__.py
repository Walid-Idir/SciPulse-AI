"""Services métier de l'application."""

from app.services.clustering import (
    ClusteringService,
    fallback_cluster_synthesis,
    partition_embeddings_kmeans,
    synthesize_cluster_with_llm,
)
from app.services.collection_service import CollectionService, deduplicate_articles
from app.services.embedder import EmbedderService
from app.services.rag import (
    extract_citations,
    fallback_trend_report,
    predict_trends_with_llm,
    render_report_markdown,
    verify_and_filter_citations,
)
from app.services.summarizer import SummarizerService
from app.services.trend_analyzer import TrendAnalyzerService

__all__ = [
    "ClusteringService",
    "CollectionService",
    "EmbedderService",
    "SummarizerService",
    "TrendAnalyzerService",
    "deduplicate_articles",
    "extract_citations",
    "fallback_cluster_synthesis",
    "fallback_trend_report",
    "partition_embeddings_kmeans",
    "predict_trends_with_llm",
    "render_report_markdown",
    "synthesize_cluster_with_llm",
    "verify_and_filter_citations",
]
