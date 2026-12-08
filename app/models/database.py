"""Définition ORM SQLAlchemy et gestion de la connexion SQLite."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Classe de base déclarative SQLAlchemy."""


class ArticleDB(Base):
    """Table SQLite des articles scientifiques collectés."""

    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    titre: Mapped[str] = mapped_column(Text, nullable=False)
    titre_normalise: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    auteurs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    annee: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False, default="article")
    abstract: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    doi: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    doi_normalise: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    mots_cles: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    date_collecte: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class ArticleSummaryDB(Base):
    """Table SQLite mettant en cache les résumés structurés par article."""

    __tablename__ = "article_summaries"

    article_id: Mapped[str] = mapped_column(
        String(255),
        ForeignKey("articles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    probleme: Mapped[str] = mapped_column(Text, nullable=False)
    methode: Mapped[str] = mapped_column(Text, nullable=False)
    resultats: Mapped[str] = mapped_column(Text, nullable=False)
    limites: Mapped[str] = mapped_column(Text, nullable=False)
    mots_cles: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    contribution_principale: Mapped[str] = mapped_column(Text, nullable=False)
    llm_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    date_resume: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class ThemeClusterDB(Base):
    """Table SQLite stockant les clusters thématiques et leurs synthèses fusionnées."""

    __tablename__ = "theme_clusters"

    cluster_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nom_theme: Mapped[str] = mapped_column(String(255), nullable=False)
    synthese: Mapped[str] = mapped_column(Text, nullable=False)
    mots_cles: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    article_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    nb_articles: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    articles_par_annee: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    methode_clustering: Mapped[str] = mapped_column(String(64), nullable=False, default="kmeans")
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    date_calcul: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class TrendReportDB(Base):
    """Table SQLite sauvegardant le dernier rapport d'analyse de tendances RAG."""

    __tablename__ = "trend_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domaine: Mapped[str] = mapped_column(String(255), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)  # type: ignore[type-arg]
    date_generation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class UserDB(Base):
    """Table SQLite des utilisateurs pour l'authentification JWT."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="researcher")
    date_creation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


def create_db_engine(database_url: str) -> Engine:
    """Crée un moteur SQLAlchemy configuré pour SQLite."""
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    if database_url == "sqlite:///:memory:":
        return create_engine(
            database_url,
            connect_args=connect_args,
            poolclass=StaticPool,
            future=True,
        )
    return create_engine(database_url, connect_args=connect_args, future=True)


def init_db(engine: Engine) -> None:
    """Initialise les tables SQLite si elles n'existent pas encore."""
    Base.metadata.create_all(bind=engine)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Retourne une fabrique de sessions SQLAlchemy liée au moteur fourni."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
