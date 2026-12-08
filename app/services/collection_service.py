"""Service d'orchestration de la collecte multi-sources et persistance SQLite."""

from __future__ import annotations

import logging
from typing import Optional

from app.collectors.base import BaseCollector, CollectorError
from app.models.repository import ArticleRepository
from app.models.schemas import Article, CollectionResult

logger = logging.getLogger(__name__)


def deduplicate_articles(articles: list[Article]) -> tuple[list[Article], int]:
    """Dédoublonne une liste d'articles en mémoire (par DOI, sinon par titre normalisé).

    Retourne `(articles_uniques, nb_doublons)`.
    """
    unique: list[Article] = []
    seen_dois: set[str] = set()
    seen_titles: set[str] = set()
    duplicates = 0

    for article in articles:
        norm_doi = article.doi_normalise
        norm_title = article.titre_normalise

        if (norm_doi and norm_doi in seen_dois) or norm_title in seen_titles:
            duplicates += 1
            continue

        if norm_doi:
            seen_dois.add(norm_doi)
        seen_titles.add(norm_title)
        unique.append(article)

    return unique, duplicates


class CollectionService:
    """Coordonne l'interrogation des collecteurs, le dédoublonnage et le stockage SQLite."""

    def __init__(
        self,
        repository: ArticleRepository,
        collectors: list[BaseCollector],
    ) -> None:
        self.repository = repository
        self.collectors = {c.source_name: c for c in collectors}

    def collect(
        self,
        *,
        query: str,
        year_from: int,
        year_to: int,
        limit_per_source: int = 20,
        sources: Optional[list[str]] = None,
    ) -> CollectionResult:
        """Lance la collecte sur les sources demandées et enregistre les résultats en BDD."""
        selected_names = sources if sources is not None else list(self.collectors.keys())

        raw_articles: list[Article] = []
        errors: dict[str, str] = {}

        for name in selected_names:
            collector = self.collectors.get(name)
            if collector is None:
                errors[name] = f"Collecteur inconnu ou non activé : '{name}'."
                continue

            try:
                fetched = collector.search(
                    query=query,
                    year_from=year_from,
                    year_to=year_to,
                    limit=limit_per_source,
                )
                raw_articles.extend(fetched)
            except (CollectorError, ValueError) as exc:
                logger.error("Erreur lors de la collecte sur '%s' : %s", name, exc)
                errors[name] = str(exc)

        unique_articles, in_memory_dups = deduplicate_articles(raw_articles)
        inserted, db_dups = self.repository.save_many(unique_articles)

        return CollectionResult(
            articles=unique_articles,
            total_recuperes=len(raw_articles),
            total_inseres=inserted,
            total_doublons=in_memory_dups + db_dups,
            erreurs_par_source=errors,
        )
