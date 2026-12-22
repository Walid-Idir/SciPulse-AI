"""Couche d'accès SQLite pour les clusters thématiques et leurs synthèses."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.database import ThemeClusterDB
from app.models.schemas import ThemeCluster


class ClusterRepository:
    """Gère la persistance des thèmes détectés dans SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _to_schema(row: ThemeClusterDB) -> ThemeCluster:
        # JSON stocke les clés de dictionnaire en str -> reconversion propre en int
        raw_years = row.articles_par_annee or {}
        years_int = {int(k): int(v) for k, v in raw_years.items()}
        return ThemeCluster(
            cluster_id=row.cluster_id,
            nom_theme=row.nom_theme,
            synthese=row.synthese,
            mots_cles=list(row.mots_cles or []),
            article_ids=list(row.article_ids or []),
            nb_articles=row.nb_articles,
            articles_par_annee=dict(sorted(years_int.items())),
            methode_clustering=row.methode_clustering or "kmeans",
            llm_model=row.llm_model or "",
        )

    def replace_all(self, clusters: list[ThemeCluster]) -> list[ThemeCluster]:
        """Remplace l'ensemble des clusters enregistrés par la nouvelle analyse."""
        with self._session_factory() as session:
            session.query(ThemeClusterDB).delete()
            for c in clusters:
                session.add(
                    ThemeClusterDB(
                        cluster_id=c.cluster_id,
                        nom_theme=c.nom_theme,
                        synthese=c.synthese,
                        mots_cles=c.mots_cles,
                        article_ids=c.article_ids,
                        nb_articles=c.nb_articles,
                        articles_par_annee={str(k): v for k, v in c.articles_par_annee.items()},
                        methode_clustering=c.methode_clustering,
                        llm_model=c.llm_model,
                    )
                )
            session.commit()
        return clusters

    def list_clusters(self) -> list[ThemeCluster]:
        """Retourne tous les thèmes triés par nombre d'articles décroissant."""
        with self._session_factory() as session:
            stmt = select(ThemeClusterDB).order_by(
                ThemeClusterDB.nb_articles.desc(),
                ThemeClusterDB.cluster_id.asc(),
            )
            rows = session.execute(stmt).scalars().all()
            return [self._to_schema(row) for row in rows]

    def count(self) -> int:
        """Retourne le nombre de thèmes stockés."""
        with self._session_factory() as session:
            stmt = select(func.count(ThemeClusterDB.cluster_id))
            return int(session.execute(stmt).scalar_one())

    def clear_all(self) -> int:
        """Supprime tous les thèmes enregistrés."""
        with self._session_factory() as session:
            deleted = session.query(ThemeClusterDB).delete()
            session.commit()
            return int(deleted)
