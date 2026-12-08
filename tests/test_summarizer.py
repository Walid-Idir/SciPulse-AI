"""Tests unitaires pour `SummarizerService` et le cache SQLite des résumés."""

import json
from typing import Optional

import pytest

from app.llm.base import BaseLLMProvider, LLMNetworkError, LLMResponseFormatError
from app.models.repository import ArticleRepository
from app.models.schemas import Article
from app.models.summary_repository import SummaryRepository
from app.services.summarizer import SummarizerService


class FakeLLMProvider(BaseLLMProvider):
    """Fournisseur LLM factice comptant le nombre d'appels effectués."""

    provider_name = "gemini"

    def __init__(self, payload: dict[str, object] | None = None, fail: bool = False) -> None:
        super().__init__(model="gemini-3.5-flash-lite", backoff_factor=0.0)
        self.payload = payload or {
            "probleme": "Manque de fiabilité factuelle dans les synthèses scientifiques.",
            "methode": "Pipeline RAG avec citations obligatoires et clustering thématique.",
            "resultats": "Réduction des hallucinations de 42% sur le corpus évalué.",
            "limites": "Dépend de la couverture des bases OpenAlex et arXiv.",
            "mots_cles": ["RAG", "veille scientifique", "LLM"],
            "contribution_principale": "Architecture de veille scientifique sourcée et vérifiable.",
        }
        self.fail = fail
        self.call_count = 0

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        self.call_count += 1
        if self.fail:
            raise LLMNetworkError("Erreur réseau simulée")
        return json.dumps(self.payload)


def _sample_article(article_id: str = "arxiv:2501.00001") -> Article:
    return Article(
        id=article_id,
        titre="Grounded Scientific Trend Prediction with RAG",
        auteurs=["Alice Martin", "Bob Dupont"],
        annee=2025,
        source="arxiv",
        abstract="We introduce a RAG pipeline that predicts scientific trends with strict citations.",
        mots_cles=["cs.AI", "RAG"],
    )


def test_summarize_article_caches_in_sqlite(
    repository: ArticleRepository,
    summary_repository: SummaryRepository,
) -> None:
    article = _sample_article()
    repository.save_article(article)

    fake_llm = FakeLLMProvider()
    service = SummarizerService(fake_llm, summary_repository)

    # 1er appel : appelle le LLM et stocke en cache
    summary1, from_cache1 = service.summarize_article(article)
    assert from_cache1 is False
    assert fake_llm.call_count == 1
    assert summary1.article_id == article.id
    assert summary1.llm_provider == "gemini"
    assert summary1.llm_model == "gemini-3.5-flash-lite"
    assert summary1.mots_cles == ["RAG", "veille scientifique", "LLM"]
    assert summary_repository.count() == 1

    # 2e appel : lit depuis le cache SQLite SANS rappeler le LLM
    summary2, from_cache2 = service.summarize_article(article)
    assert from_cache2 is True
    assert fake_llm.call_count == 1
    assert summary2.contribution_principale == summary1.contribution_principale

    # 3e appel avec force_refresh=True : régénère via le LLM
    summary3, from_cache3 = service.summarize_article(article, force_refresh=True)
    assert from_cache3 is False
    assert fake_llm.call_count == 2
    assert summary3.article_id == article.id
    assert summary_repository.count() == 1


def test_summarize_many_mixes_cache_and_generation(
    repository: ArticleRepository,
    summary_repository: SummaryRepository,
) -> None:
    art1 = _sample_article("arxiv:2501.00001")
    art2 = _sample_article("arxiv:2501.00002")
    art2 = art2.model_copy(update={"titre": "Second Scientific Paper"})
    repository.save_many([art1, art2])

    fake_llm = FakeLLMProvider()
    service = SummarizerService(fake_llm, summary_repository)

    # Pré-remplit le cache pour art1 uniquement
    service.summarize_article(art1)
    assert fake_llm.call_count == 1

    result = service.summarize_many([art1, art2])
    assert len(result.summaries) == 2
    assert result.total_from_cache == 1
    assert result.total_generated == 1
    assert result.erreurs_par_article == {}
    assert fake_llm.call_count == 2


def test_summarize_raises_on_missing_json_keys(
    repository: ArticleRepository,
    summary_repository: SummaryRepository,
) -> None:
    article = _sample_article()
    repository.save_article(article)

    incomplete_llm = FakeLLMProvider(payload={"probleme": "Seulement un champ"})
    service = SummarizerService(incomplete_llm, summary_repository)

    with pytest.raises(LLMResponseFormatError):
        service.summarize_article(article)
    assert summary_repository.count() == 0


def test_summarize_many_isolates_llm_errors(
    repository: ArticleRepository,
    summary_repository: SummaryRepository,
) -> None:
    article = _sample_article()
    repository.save_article(article)

    failing_llm = FakeLLMProvider(fail=True)
    service = SummarizerService(failing_llm, summary_repository)

    result = service.summarize_many([article])
    assert result.summaries == []
    assert article.id in result.erreurs_par_article
