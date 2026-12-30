"""Service de génération de résumés structurés par LLM avec cache SQLite."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from app.llm.base import BaseLLMProvider, LLMError, LLMResponseFormatError
from app.llm.prompts import load_prompt
from app.models.schemas import Article, ArticleSummary, SummarizationResult
from app.models.summary_repository import SummaryRepository

logger = logging.getLogger(__name__)

_REQUIRED_SUMMARY_KEYS = (
    "probleme",
    "methode",
    "resultats",
    "limites",
    "mots_cles",
    "contribution_principale",
)


class SummarizerService:
    """Résume chaque article en JSON structuré et met le résultat en cache SQLite."""

    def __init__(
        self,
        llm_provider: BaseLLMProvider,
        summary_repository: SummaryRepository,
    ) -> None:
        self.llm_provider = llm_provider
        self.summary_repository = summary_repository
        self._system_prompt = load_prompt("summarize_article_system.txt")
        self._user_template = load_prompt("summarize_article_user.txt")

    def summarize_article(
        self,
        article: Article,
        *,
        force_refresh: bool = False,
    ) -> tuple[ArticleSummary, bool]:
        """Résume un article unique (utilise le cache SQLite sauf si `force_refresh=True`).

        Retourne un tuple `(summary, from_cache)`.
        """
        if not force_refresh:
            cached = self.summary_repository.get_by_article_id(article.id)
            if cached is not None:
                return cached, True

        user_prompt = self._build_user_prompt(article)
        raw_json = self.llm_provider.generate_json(
            user_prompt,
            system_prompt=self._system_prompt,
            temperature=0.1,
        )

        summary = self._validate_and_build_summary(article.id, raw_json)
        self.summary_repository.save_summary(summary)
        return summary, False

    def summarize_many(
        self,
        articles: list[Article],
        *,
        force_refresh: bool = False,
    ) -> SummarizationResult:
        """Résume une liste d'articles en isolant les éventuelles erreurs par article."""
        summaries: list[ArticleSummary] = []
        from_cache_count = 0
        generated_count = 0
        errors: dict[str, str] = {}

        for article in articles:
            try:
                summary, from_cache = self.summarize_article(
                    article, force_refresh=force_refresh
                )
                summaries.append(summary)
                if from_cache:
                    from_cache_count += 1
                else:
                    generated_count += 1
            except LLMError as exc:
                logger.error("Échec du résumé pour '%s' : %s", article.id, exc)
                errors[article.id] = str(exc)

        return SummarizationResult(
            summaries=summaries,
            total_from_cache=from_cache_count,
            total_generated=generated_count,
            erreurs_par_article=errors,
        )

    def _build_user_prompt(self, article: Article) -> str:
        """Formate le prompt utilisateur à partir des métadonnées et de l'abstract."""
        auteurs = ", ".join(article.auteurs) if article.auteurs else "Non précisés"
        mots_cles = ", ".join(article.mots_cles) if article.mots_cles else "Aucun"
        abstract = article.abstract.strip() if article.abstract else "Abstract indisponible."

        return self._user_template.format(
            article_id=article.id,
            titre=article.titre,
            auteurs=auteurs,
            annee=article.annee,
            source=article.source,
            mots_cles=mots_cles,
            abstract=abstract,
        )

    def _validate_and_build_summary(
        self, article_id: str, payload: dict[str, Any]
    ) -> ArticleSummary:
        """Valide le JSON retourné par le LLM et instancie `ArticleSummary`."""
        missing = [key for key in _REQUIRED_SUMMARY_KEYS if key not in payload]
        if missing:
            raise LLMResponseFormatError(
                f"Clés manquantes dans le résumé JSON pour '{article_id}' : {missing}"
            )

        try:
            return ArticleSummary(
                article_id=article_id,
                probleme=str(payload["probleme"]).strip(),
                methode=str(payload["methode"]).strip(),
                resultats=str(payload["resultats"]).strip(),
                limites=str(payload["limites"]).strip(),
                mots_cles=payload["mots_cles"],
                contribution_principale=str(payload["contribution_principale"]).strip(),
                llm_provider=self.llm_provider.provider_name,
                llm_model=self.llm_provider.model,
            )
        except ValidationError as exc:
            raise LLMResponseFormatError(
                f"Validation Pydantic échouée pour le résumé de '{article_id}' : {exc}"
            ) from exc
