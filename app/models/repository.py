"""Couche d'accès aux données SQLite pour les articles (avec dédoublonnage)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.database import ArticleDB
from app.models.schemas import Article, SourceType, normalize_doi, normalize_title


class ArticleRepository:
    """Gère la persistance et la recherche des articles dans SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _to_schema(row: ArticleDB) -> Article:
        """Convertit un enregistrement ORM en modèle Pydantic `Article`."""
        return Article(
            id=row.id,
            titre=row.titre,
            auteurs=list(row.auteurs or []),
            annee=row.annee,
            source=row.source,
            type=SourceType(row.type),
            abstract=row.abstract or "",
            url=row.url or "",
            doi=row.doi,
            mots_cles=list(row.mots_cles or []),
        )

    @staticmethod
    def _to_orm(article: Article) -> ArticleDB:
        """Convertit un modèle Pydantic `Article` en enregistrement ORM."""
        return ArticleDB(
            id=article.id,
            titre=article.titre,
            titre_normalise=article.titre_normalise,
            auteurs=article.auteurs,
            annee=article.annee,
            source=article.source,
            type=article.type.value,
            abstract=article.abstract,
            url=article.url,
            doi=article.doi,
            doi_normalise=article.doi_normalise,
            mots_cles=article.mots_cles,
        )

    def _find_duplicate_in_session(
        self, session: Session, article: Article
    ) -> Optional[ArticleDB]:
        """Recherche un doublon existant par ID, DOI normalisé ou titre normalisé."""
        conditions = [ArticleDB.id == article.id]
        if article.doi_normalise:
            conditions.append(ArticleDB.doi_normalise == article.doi_normalise)
        conditions.append(ArticleDB.titre_normalise == article.titre_normalise)

        stmt = select(ArticleDB).where(or_(*conditions)).limit(1)
        return session.execute(stmt).scalar_one_or_none()

    def exists(self, doi: Optional[str] = None, titre: Optional[str] = None) -> bool:
        """Vérifie si un article existe déjà via son DOI ou son titre."""
        conditions = []
        norm_doi = normalize_doi(doi)
        if norm_doi:
            conditions.append(ArticleDB.doi_normalise == norm_doi)
        if titre:
            conditions.append(ArticleDB.titre_normalise == normalize_title(titre))
        if not conditions:
            return False

        with self._session_factory() as session:
            stmt = select(ArticleDB.id).where(or_(*conditions)).limit(1)
            return session.execute(stmt).scalar_one_or_none() is not None

    def save_article(self, article: Article) -> bool:
        """Insère un article s'il n'est pas un doublon.

        Retourne True si l'article a été inséré, False s'il existait déjà.
        """
        with self._session_factory() as session:
            if self._find_duplicate_in_session(session, article) is not None:
                return False
            session.add(self._to_orm(article))
            session.commit()
            return True

    def save_many(self, articles: list[Article]) -> tuple[int, int]:
        """Insère un lot d'articles en ignorant les doublons (intra-lot et BDD).

        Retourne un tuple `(nb_inseres, nb_doublons)`.
        """
        inserted = 0
        duplicates = 0
        seen_ids: set[str] = set()
        seen_dois: set[str] = set()
        seen_titles: set[str] = set()

        with self._session_factory() as session:
            for article in articles:
                norm_doi = article.doi_normalise
                norm_title = article.titre_normalise

                # Dédoublonnage rapide intra-lot
                if (
                    article.id in seen_ids
                    or (norm_doi and norm_doi in seen_dois)
                    or norm_title in seen_titles
                ):
                    duplicates += 1
                    continue

                # Dédoublonnage contre la base SQLite
                if self._find_duplicate_in_session(session, article) is not None:
                    duplicates += 1
                    continue

                session.add(self._to_orm(article))
                seen_ids.add(article.id)
                if norm_doi:
                    seen_dois.add(norm_doi)
                seen_titles.add(norm_title)
                inserted += 1

            session.commit()

        return inserted, duplicates

    def get_by_id(self, article_id: str) -> Optional[Article]:
        """Récupère un article par son identifiant unique."""
        with self._session_factory() as session:
            row = session.get(ArticleDB, article_id)
            return self._to_schema(row) if row else None

    def list_articles(
        self,
        *,
        source: Optional[str] = None,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> list[Article]:
        """Liste les articles enregistrés avec filtres optionnels."""
        with self._session_factory() as session:
            stmt = select(ArticleDB).order_by(ArticleDB.annee.desc(), ArticleDB.titre.asc())
            if source:
                stmt = stmt.where(ArticleDB.source == source)
            if year_from is not None:
                stmt = stmt.where(ArticleDB.annee >= year_from)
            if year_to is not None:
                stmt = stmt.where(ArticleDB.annee <= year_to)
            if limit is not None:
                stmt = stmt.limit(limit)

            rows = session.execute(stmt).scalars().all()
            return [self._to_schema(row) for row in rows]

    def count(self) -> int:
        """Retourne le nombre total d'articles en base."""
        with self._session_factory() as session:
            stmt = select(func.count(ArticleDB.id))
            return int(session.execute(stmt).scalar_one())

    def clear_all(self) -> int:
        """Supprime tous les articles enregistrés et retourne le nombre supprimé."""
        with self._session_factory() as session:
            deleted = session.query(ArticleDB).delete()
            session.commit()
            return int(deleted)
