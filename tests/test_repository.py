"""Tests unitaires pour `ArticleRepository` (SQLite + dédoublonnage)."""

from app.models.repository import ArticleRepository
from app.models.schemas import Article, SourceType


def _make_article(**overrides: object) -> Article:
    base = {
        "id": "arxiv:2401.00001",
        "titre": "Évaluation des Agents LLM en Recherche",
        "auteurs": ["Alice Martin"],
        "annee": 2024,
        "source": "arxiv",
        "type": SourceType.PREPRINT,
        "abstract": "Un résumé scientifique.",
        "url": "https://arxiv.org/abs/2401.00001",
        "doi": "https://doi.org/10.1234/TEST.2024",
        "mots_cles": ["cs.AI"],
    }
    base.update(overrides)
    return Article(**base)  # type: ignore[arg-type]


def test_save_and_get_article(repository: ArticleRepository) -> None:
    art = _make_article()
    assert repository.save_article(art) is True
    assert repository.count() == 1

    loaded = repository.get_by_id("arxiv:2401.00001")
    assert loaded is not None
    assert loaded.titre == art.titre
    assert loaded.doi == "10.1234/test.2024"
    assert loaded.auteurs == ["Alice Martin"]


def test_deduplication_by_doi(repository: ArticleRepository) -> None:
    art1 = _make_article(id="arxiv:1", titre="Titre A", doi="https://doi.org/10.1000/XYZ")
    art2 = _make_article(id="openalex:W1", titre="Titre Différent", doi="10.1000/xyz", source="openalex")

    assert repository.save_article(art1) is True
    assert repository.save_article(art2) is False
    assert repository.count() == 1


def test_deduplication_by_normalized_title_without_doi(repository: ArticleRepository) -> None:
    art1 = _make_article(id="arxiv:1", titre="Évaluation des Agents LLM : Une Étude!", doi=None)
    art2 = _make_article(
        id="openalex:W2",
        titre="evaluation des agents llm une etude",
        doi=None,
        source="openalex",
    )

    inserted, duplicates = repository.save_many([art1, art2])
    assert inserted == 1
    assert duplicates == 1
    assert repository.count() == 1


def test_list_articles_with_filters(repository: ArticleRepository) -> None:
    articles = [
        _make_article(id="a1", titre="Paper 2024", annee=2024, source="arxiv", doi=None),
        _make_article(id="a2", titre="Paper 2025", annee=2025, source="openalex", doi=None),
        _make_article(id="a3", titre="Paper 2026", annee=2026, source="openalex", doi=None),
    ]
    inserted, dups = repository.save_many(articles)
    assert (inserted, dups) == (3, 0)

    only_openalex = repository.list_articles(source="openalex")
    assert [a.id for a in only_openalex] == ["a3", "a2"]

    recent = repository.list_articles(year_from=2025, year_to=2026)
    assert len(recent) == 2
