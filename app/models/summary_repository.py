"""Couche d'accès SQLite pour le cache des résumés structurés."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.database import ArticleSummaryDB
from app.models.schemas import ArticleSummary


class SummaryRepository:
    """Gère la persistance et le cache des résumés LLM dans SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _to_schema(row: ArticleSummaryDB) -> ArticleSummary:
        return ArticleSummary(
            article_id=row.article_id,
            probleme=row.probleme,
            methode=row.methode,
            resultats=row.resultats,
            limites=row.limites,
            mots_cles=list(row.mots_cles or []),
            contribution_principale=row.contribution_principale,
            llm_provider=row.llm_provider or "",
            llm_model=row.llm_model or "",
        )

    def get_by_article_id(self, article_id: str) -> Optional[ArticleSummary]:
        """Retourne le résumé en cache pour un `article_id`, ou None s'il n'existe pas."""
        with self._session_factory() as session:
            row = session.get(ArticleSummaryDB, article_id)
            return self._to_schema(row) if row else None

    def exists(self, article_id: str) -> bool:
        """Indique si un résumé est déjà présent en cache pour cet article."""
        with self._session_factory() as session:
            stmt = select(ArticleSummaryDB.article_id).where(
                ArticleSummaryDB.article_id == article_id
            )
            return session.execute(stmt).scalar_one_or_none() is not None

    def save_summary(self, summary: ArticleSummary) -> ArticleSummary:
        """Insère ou met à jour (upsert) le résumé structuré d'un article."""
        with self._session_factory() as session:
            existing = session.get(ArticleSummaryDB, summary.article_id)
            if existing is not None:
                existing.probleme = summary.probleme
                existing.methode = summary.methode
                existing.resultats = summary.resultats
                existing.limites = summary.limites
                existing.mots_cles = summary.mots_cles
                existing.contribution_principale = summary.contribution_principale
                existing.llm_provider = summary.llm_provider
                existing.llm_model = summary.llm_model
                existing.date_resume = datetime.now(timezone.utc)
            else:
                session.add(
                    ArticleSummaryDB(
                        article_id=summary.article_id,
                        probleme=summary.probleme,
                        methode=summary.methode,
                        resultats=summary.resultats,
                        limites=summary.limites,
                        mots_cles=summary.mots_cles,
                        contribution_principale=summary.contribution_principale,
                        llm_provider=summary.llm_provider,
                        llm_model=summary.llm_model,
                    )
                )
            session.commit()
        return summary

    def list_summaries(
        self, *, article_ids: Optional[list[str]] = None
    ) -> list[ArticleSummary]:
        """Liste les résumés stockés (tous ou filtrés par une liste d'identifiants)."""
        with self._session_factory() as session:
            stmt = select(ArticleSummaryDB)
            if article_ids is not None:
                if not article_ids:
                    return []
                stmt = stmt.where(ArticleSummaryDB.article_id.in_(article_ids))
            rows = session.execute(stmt).scalars().all()
            return [self._to_schema(row) for row in rows]

    def count(self) -> int:
        """Retourne le nombre total de résumés en cache."""
        with self._session_factory() as session:
            stmt = select(func.count(ArticleSummaryDB.article_id))
            return int(session.execute(stmt).scalar_one())

    def clear_all(self) -> int:
        """Supprime tous les résumés en cache et retourne le nombre supprimé."""
        with self._session_factory() as session:
            deleted = session.query(ArticleSummaryDB).delete()
            session.commit()
            return int(deleted)
