"""Collecteur pour l'API publique OpenAlex (REST JSON, sans clé API)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from app.collectors.base import BaseCollector, CollectorError
from app.models.schemas import Article, SourceType


def reconstruct_abstract(inverted_index: Optional[dict[str, list[int]]]) -> str:
    """Reconstruit le texte d'un abstract à partir de l'index inversé OpenAlex."""
    if not inverted_index:
        return ""
    positioned_words: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        for pos in positions:
            positioned_words.append((pos, word))
    positioned_words.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positioned_words)


class OpenAlexCollector(BaseCollector):
    """Collecteur d'articles scientifiques via l'API OpenAlex."""

    source_name = "openalex"
    API_URL = "https://api.openalex.org/works"
    MAX_PER_PAGE = 200

    def __init__(
        self,
        *,
        mailto: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        min_request_interval: float = 0.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            min_request_interval=min_request_interval,
            client=client,
        )
        self.mailto = mailto

    def search(
        self,
        query: str,
        year_from: int,
        year_to: int,
        limit: int = 20,
    ) -> list[Article]:
        """Recherche des publications dans OpenAlex filtrées par années."""
        self._validate_search_params(query, year_from, year_to, limit)

        params: dict[str, Any] = {
            "search": query.strip(),
            "filter": f"publication_year:{year_from}-{year_to}",
            "per-page": min(limit, self.MAX_PER_PAGE),
            "sort": "relevance_score:desc",
        }
        if self.mailto:
            params["mailto"] = self.mailto

        response = self._get(self.API_URL, params=params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise CollectorError(f"[openalex] Réponse JSON invalide : {exc}") from exc

        results = payload.get("results", [])
        articles: list[Article] = []
        for work in results:
            article = self._parse_work(work, year_from=year_from, year_to=year_to)
            if article is not None:
                articles.append(article)
            if len(articles) >= limit:
                break
        return articles

    def _parse_work(
        self, work: dict[str, Any], *, year_from: int, year_to: int
    ) -> Optional[Article]:
        """Convertit un objet JSON `work` OpenAlex en `Article`."""
        raw_id = work.get("id")
        title = work.get("display_name") or work.get("title")
        year = work.get("publication_year")

        if not raw_id or not title or not isinstance(year, int):
            return None
        if year < year_from or year > year_to:
            return None

        short_id = str(raw_id).rstrip("/").split("/")[-1]
        authors = [
            name
            for authorship in work.get("authorships") or []
            if (name := (authorship.get("author") or {}).get("display_name"))
        ]

        abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
        doi = work.get("doi")

        # URL prioritaire : page éditeur (primary_location), sinon DOI, sinon fiche OpenAlex
        primary_loc = work.get("primary_location") or {}
        url = (
            primary_loc.get("landing_page_url")
            or primary_loc.get("pdf_url")
            or doi
            or str(raw_id)
        )

        # Mots-clés issus des `keywords` ou `concepts` OpenAlex
        keywords: list[str] = []
        for kw in work.get("keywords") or []:
            if label := kw.get("display_name"):
                keywords.append(label)
        if not keywords:
            for concept in work.get("concepts") or []:
                if label := concept.get("display_name"):
                    keywords.append(label)

        return Article(
            id=f"openalex:{short_id}",
            titre=title,
            auteurs=authors,
            annee=year,
            source=self.source_name,
            type=self._map_source_type(work.get("type")),
            abstract=abstract,
            url=url,
            doi=doi,
            mots_cles=keywords[:10],
        )

    @staticmethod
    def _map_source_type(raw_type: Optional[str]) -> SourceType:
        """Associe le type OpenAlex au `SourceType` interne."""
        if not raw_type:
            return SourceType.ARTICLE
        mapping = {
            "preprint": SourceType.PREPRINT,
            "article": SourceType.ARTICLE,
            "review": SourceType.ARTICLE,
            "editorial": SourceType.MAGAZINE,
        }
        return mapping.get(raw_type.lower(), SourceType.ARTICLE)
