"""Collecteur pour l'API publique Semantic Scholar (clé API optionnelle)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from app.collectors.base import BaseCollector, CollectorError
from app.models.schemas import Article, SourceType


class SemanticScholarCollector(BaseCollector):
    """Collecteur d'articles scientifiques via l'API Graph de Semantic Scholar."""

    source_name = "semantic_scholar"
    API_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
    MAX_LIMIT = 100
    FIELDS = "paperId,title,abstract,year,authors,url,externalIds,fieldsOfStudy,publicationTypes"

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        min_request_interval: float = 1.0,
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

    def search(
        self,
        query: str,
        year_from: int,
        year_to: int,
        limit: int = 20,
    ) -> list[Article]:
        """Recherche des publications sur Semantic Scholar filtrées par années."""
        self._validate_search_params(query, year_from, year_to, limit)

        params: dict[str, Any] = {
            "query": query.strip(),
            "year": f"{year_from}-{year_to}",
            "limit": min(limit, self.MAX_LIMIT),
            "fields": self.FIELDS,
        }
        headers = {"x-api-key": self._api_key} if self._api_key else None

        response = self._get(self.API_URL, params=params, headers=headers)
        try:
            payload = response.json()
        except ValueError as exc:
            raise CollectorError(f"[semantic_scholar] Réponse JSON invalide : {exc}") from exc

        articles: list[Article] = []
        for paper in payload.get("data") or []:
            article = self._parse_paper(paper, year_from=year_from, year_to=year_to)
            if article is not None:
                articles.append(article)
            if len(articles) >= limit:
                break
        return articles

    def _parse_paper(
        self, paper: dict[str, Any], *, year_from: int, year_to: int
    ) -> Optional[Article]:
        paper_id = paper.get("paperId")
        title = paper.get("title")
        year = paper.get("year")

        if not paper_id or not title or not isinstance(year, int):
            return None
        if year < year_from or year > year_to:
            return None

        authors = [
            name
            for author in paper.get("authors") or []
            if (name := author.get("name"))
        ]
        external_ids = paper.get("externalIds") or {}
        doi = external_ids.get("DOI")
        keywords = [
            str(field).strip()
            for field in paper.get("fieldsOfStudy") or []
            if str(field).strip()
        ]

        return Article(
            id=f"s2:{paper_id}",
            titre=title,
            auteurs=authors,
            annee=year,
            source=self.source_name,
            type=self._map_source_type(paper.get("publicationTypes")),
            abstract=paper.get("abstract") or "",
            url=paper.get("url") or f"https://www.semanticscholar.org/paper/{paper_id}",
            doi=doi,
            mots_cles=keywords[:10],
        )

    @staticmethod
    def _map_source_type(pub_types: Optional[list[str]]) -> SourceType:
        if not pub_types:
            return SourceType.ARTICLE
        lowered = {str(t).lower() for t in pub_types}
        if "editorial" in lowered or "news" in lowered:
            return SourceType.MAGAZINE
        if "journalarticle" in lowered or "conference" in lowered or "review" in lowered:
            return SourceType.ARTICLE
        return SourceType.ARTICLE
