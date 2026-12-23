"""Collecteur pour l'API IEEE Xplore (clé API requise dans `.env`, désactivé si absente)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from app.collectors.base import BaseCollector, CollectorConfigError, CollectorError
from app.models.schemas import Article, SourceType


class IEEECollector(BaseCollector):
    """Collecteur d'articles scientifiques via l'API REST IEEE Xplore."""

    source_name = "ieee"
    API_URL = "https://ieeexploreapi.ieee.org/api/v1/search/articles"
    MAX_RECORDS = 200

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        min_request_interval: float = 0.5,
        client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            min_request_interval=min_request_interval,
            client=client,
        )
        self._api_key = (api_key or "").strip() or None

    def is_enabled(self) -> bool:
        """Retourne True uniquement si `IEEE_API_KEY` est configurée."""
        return self._api_key is not None

    def search(
        self,
        query: str,
        year_from: int,
        year_to: int,
        limit: int = 20,
    ) -> list[Article]:
        """Recherche des publications dans IEEE Xplore si la clé API est renseignée."""
        if not self.is_enabled():
            raise CollectorConfigError(
                "[ieee] Collecteur désactivé : renseignez IEEE_API_KEY dans `.env` pour l'activer."
            )
        self._validate_search_params(query, year_from, year_to, limit)

        params: dict[str, Any] = {
            "apikey": self._api_key,
            "querytext": query.strip(),
            "start_year": year_from,
            "end_year": year_to,
            "max_records": min(limit, self.MAX_RECORDS),
            "sort_field": "article_title",
        }

        response = self._get(self.API_URL, params=params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise CollectorError(f"[ieee] Réponse JSON invalide : {exc}") from exc

        articles: list[Article] = []
        for item in payload.get("articles") or []:
            article = self._parse_article(item, year_from=year_from, year_to=year_to)
            if article is not None:
                articles.append(article)
            if len(articles) >= limit:
                break
        return articles

    def _parse_article(
        self, item: dict[str, Any], *, year_from: int, year_to: int
    ) -> Optional[Article]:
        article_number = item.get("article_number")
        title = item.get("title")
        raw_year = item.get("publication_year")

        if not article_number or not title or raw_year is None:
            return None
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            return None
        if year < year_from or year > year_to:
            return None

        authors_block = (item.get("authors") or {}).get("authors") or []
        authors = [
            name
            for author in authors_block
            if (name := author.get("full_name"))
        ]

        index_terms = item.get("index_terms") or {}
        ieee_terms = (index_terms.get("ieee_terms") or {}).get("terms") or []
        author_terms = (index_terms.get("author_terms") or {}).get("terms") or []
        keywords = list(dict.fromkeys([*ieee_terms, *author_terms]))

        url = item.get("html_url") or item.get("pdf_url") or ""

        return Article(
            id=f"ieee:{article_number}",
            titre=title,
            auteurs=authors,
            annee=year,
            source=self.source_name,
            type=self._map_source_type(item.get("content_type")),
            abstract=item.get("abstract") or "",
            url=url,
            doi=item.get("doi"),
            mots_cles=keywords[:10],
        )

    @staticmethod
    def _map_source_type(content_type: Optional[str]) -> SourceType:
        if not content_type:
            return SourceType.ARTICLE
        low = content_type.lower()
        if "magazine" in low:
            return SourceType.MAGAZINE
        if "early access" in low:
            return SourceType.PREPRINT
        return SourceType.ARTICLE
