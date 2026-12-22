"""Exports du package `app.models`."""

from app.models.cluster_repository import ClusterRepository
from app.models.database import (
    ArticleDB,
    ArticleSummaryDB,
    Base,
    ThemeClusterDB,
    TrendReportDB,
    UserDB,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.models.repository import ArticleRepository
from app.models.schemas import (
    Article,
    ArticleSummary,
    AuthResponse,
    ClusteringResult,
    CollectionResult,
    LoginRequest,
    QuantitativeTrendSummary,
    RegisterRequest,
    SourceType,
    SummarizationResult,
    ThemeCluster,
    ThemeTrendStats,
    TrendPredictionItem,
    TrendReport,
    UserPublic,
    normalize_doi,
    normalize_title,
)
from app.models.summary_repository import SummaryRepository
from app.models.trend_repository import TrendReportRepository
from app.models.user_repository import UserRepository

__all__ = [
    "Article",
    "ArticleDB",
    "ArticleRepository",
    "ArticleSummary",
    "ArticleSummaryDB",
    "AuthResponse",
    "Base",
    "ClusterRepository",
    "ClusteringResult",
    "CollectionResult",
    "LoginRequest",
    "QuantitativeTrendSummary",
    "RegisterRequest",
    "SourceType",
    "SummarizationResult",
    "SummaryRepository",
    "ThemeCluster",
    "ThemeClusterDB",
    "ThemeTrendStats",
    "TrendPredictionItem",
    "TrendReport",
    "TrendReportDB",
    "TrendReportRepository",
    "UserDB",
    "UserPublic",
    "UserRepository",
    "create_db_engine",
    "create_session_factory",
    "init_db",
    "normalize_doi",
    "normalize_title",
]
