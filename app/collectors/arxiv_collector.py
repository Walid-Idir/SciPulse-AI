"""Collecteur pour l'API publique arXiv (Atom XML, sans clé API)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Optional

from app.collectors.base import BaseCollector, CollectorError
from app.models.schemas import Article, SourceType

_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_ARXIV_NS = "{http://arxiv.org/schemas/atom}"
_ARXIV_VERSION_RE = re.compile(r"v\d+$")


class ArxivCollector(BaseCollector):
    """Collecteur d'articles scientifiques via l'API Atom d'arXiv."""

    source_name = "arxiv"
    API_URL = "https://export.arxiv.org/api/query"

    def search(
        self,
        query: str,
        year_from: int,
        year_to: int,
        limit: int = 20,
    ) -> list[Article]:
        """Recherche des preprints sur arXiv filtrés par sujet et plage d'années."""
        self._validate_search_params(query, year_from, year_to, limit)

        cleaned_query = query.strip().replace('"', "")
        date_filter = f"submittedDate:[{year_from}01010000 TO {year_to}12312359]"
        search_query = f'all:"{cleaned_query}" AND {date_filter}'

        params = {
            "search_query": search_query,
            "start": 0,
            "max_results": limit,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }

        response = self._get(self.API_URL, params=params)
        return self._parse_atom_feed(response.text, year_from=year_from, year_to=year_to)

    def _parse_atom_feed(
        self, xml_content: str, *, year_from: int, year_to: int
    ) -> list[Article]:
        """Parse le flux Atom XML retourné par arXiv en liste d'`Article`."""
        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as exc:
            raise CollectorError(f"[arxiv] Réponse XML invalide : {exc}") from exc

        articles: list[Article] = []
        for entry in root.findall(f"{_ATOM_NS}entry"):
            article = self._parse_entry(entry, year_from=year_from, year_to=year_to)
            if article is not None:
                articles.append(article)
        return articles

    def _parse_entry(
        self, entry: ET.Element, *, year_from: int, year_to: int
    ) -> Optional[Article]:
        """Convertit une balise `<entry>` arXiv en objet `Article`."""
        raw_id = self._get_text(entry, f"{_ATOM_NS}id")
        title = self._get_text(entry, f"{_ATOM_NS}title")
        published = self._get_text(entry, f"{_ATOM_NS}published")

        if not raw_id or not title or not published:
            return None

        try:
            year = int(published[:4])
        except ValueError:
            return None

        if year < year_from or year > year_to:
            return None

        # Extraction de l'identifiant canonique (ex. "2401.12345v2" -> "arxiv:2401.12345")
        short_id = raw_id.rstrip("/").split("/")[-1]
        canonical_id = _ARXIV_VERSION_RE.sub("", short_id)

        authors = [
            name
            for author in entry.findall(f"{_ATOM_NS}author")
            if (name := self._get_text(author, f"{_ATOM_NS}name"))
        ]
        abstract = self._get_text(entry, f"{_ATOM_NS}summary") or ""
        doi = self._get_text(entry, f"{_ARXIV_NS}doi")

        categories = [
            term
            for cat in entry.findall(f"{_ATOM_NS}category")
            if (term := cat.attrib.get("term"))
        ]

        return Article(
            id=f"arxiv:{canonical_id}",
            titre=title,
            auteurs=authors,
            annee=year,
            source=self.source_name,
            type=SourceType.PREPRINT,
            abstract=abstract,
            url=raw_id,
            doi=doi,
            mots_cles=categories,
        )

    @staticmethod
    def _get_text(parent: ET.Element, tag: str) -> Optional[str]:
        """Retourne le texte nettoyé d'un sous-élément XML s'il existe."""
        elem = parent.find(tag)
        if elem is None or elem.text is None:
            return None
        cleaned = " ".join(elem.text.split())
        return cleaned or None
