"""Interface Streamlit — Prototype fonctionnel (Phases 1 & 2 : Collecte + Résumés LLM).

Lancement depuis la racine du projet :
    streamlit run app/ui/streamlit_app.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

# Garantit que le package `app` est importable quel que soit le répertoire de lancement
_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from app.collectors import ArxivCollector, OpenAlexCollector  # noqa: E402
from app.config import Settings  # noqa: E402
from app.llm import LLMError, create_llm_provider  # noqa: E402
from app.models import (  # noqa: E402
    Article,
    ArticleRepository,
    ArticleSummary,
    SourceType,
    SummaryRepository,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.services import CollectionService, SummarizerService  # noqa: E402


def _load_settings() -> Settings:
    """Charge la configuration depuis `.env` (sans cache figé pour refléter les modifs)."""
    return Settings()


def _init_repositories(settings: Settings) -> tuple[ArticleRepository, SummaryRepository]:
    """Initialise SQLite et retourne les dépôts Articles et Résumés."""
    settings.ensure_data_dirs()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    return ArticleRepository(session_factory), SummaryRepository(session_factory)


def _is_llm_key_configured(settings: Settings) -> bool:
    """Vérifie si la clé API du fournisseur actif est renseignée (sans l'afficher)."""
    provider = settings.llm_provider.strip().lower()
    if provider == "ollama":
        return True
    if provider in ("gemini", "google"):
        return bool(settings.gemini_api_key and settings.gemini_api_key.strip())
    if provider == "openai":
        return bool(settings.openai_api_key and settings.openai_api_key.strip())
    if provider == "anthropic":
        return bool(settings.anthropic_api_key and settings.anthropic_api_key.strip())
    return False


def _run_collection(
    *,
    settings: Settings,
    article_repo: ArticleRepository,
    query: str,
    year_from: int,
    year_to: int,
    limit_per_source: int,
    sources: list[str],
) -> list[Article]:
    """Exécute la collecte sur les sources sélectionnées avec retour visuel."""
    collectors = [
        ArxivCollector(
            timeout=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
        ),
        OpenAlexCollector(
            mailto=settings.openalex_email,
            timeout=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
        ),
    ]
    service = CollectionService(repository=article_repo, collectors=collectors)

    progress = st.progress(0, text="Collecte des articles en cours...")
    result = service.collect(
        query=query,
        year_from=year_from,
        year_to=year_to,
        limit_per_source=limit_per_source,
        sources=sources,
    )
    progress.progress(100, text="Collecte terminée.")

    st.success(
        f"Collecte terminée : **{result.total_recuperes}** récupérés, "
        f"**{result.total_inseres}** nouveaux enregistrés dans SQLite, "
        f"**{result.total_doublons}** doublons ignorés."
    )
    for src, err in result.erreurs_par_source.items():
        st.warning(f"Source `{src}` en erreur : {err}")

    return result.articles


def _run_summarization(
    *,
    settings: Settings,
    summary_repo: SummaryRepository,
    articles: list[Article],
    force_refresh: bool,
) -> None:
    """Résume une liste d'articles via le LLM avec barre de progression en temps réel."""
    if not articles:
        st.info("Aucun article à résumer.")
        return

    try:
        llm_provider = create_llm_provider(settings)
    except LLMError as exc:
        st.error(f"Configuration LLM invalide : {exc}")
        return

    service = SummarizerService(llm_provider=llm_provider, summary_repository=summary_repo)

    progress = st.progress(0, text="Initialisation du résumé LLM...")
    status_box = st.empty()
    from_cache = 0
    generated = 0
    errors: dict[str, str] = {}

    total = len(articles)
    for idx, article in enumerate(articles, start=1):
        status_box.caption(f"Traitement ({idx}/{total}) : {article.titre[:90]}...")
        try:
            _, cached = service.summarize_article(article, force_refresh=force_refresh)
            if cached:
                from_cache += 1
            else:
                generated += 1
        except LLMError as exc:
            errors[article.id] = str(exc)

        progress.progress(
            int((idx / total) * 100),
            text=f"Résumés traités : {idx}/{total} ({generated} générés, {from_cache} depuis le cache)",
        )

    status_box.empty()
    st.success(
        f"Résumés terminés : **{generated}** générés par `{settings.llm_model}`, "
        f"**{from_cache}** récupérés du cache SQLite."
    )
    if errors:
        with st.expander(f"⚠️ {len(errors)} erreur(s) lors du résumé"):
            for art_id, msg in errors.items():
                st.error(f"**{art_id}** : {msg}")


def _render_summary_card(summary: ArticleSummary) -> None:
    """Affiche un résumé structuré JSON de façon lisible."""
    st.markdown(f"**Contribution principale** : {summary.contribution_principale}")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Problème**\n\n{summary.probleme}")
        st.markdown(f"**Méthode**\n\n{summary.methode}")
    with col2:
        st.markdown(f"**Résultats**\n\n{summary.resultats}")
        st.markdown(f"**Limites**\n\n{summary.limites}")

    if summary.mots_cles:
        st.markdown("**Mots-clés extraits** : " + " · ".join(f"`{kw}`" for kw in summary.mots_cles))
    if summary.llm_provider or summary.llm_model:
        st.caption(f"Généré par `{summary.llm_provider}` / `{summary.llm_model}` (en cache SQLite)")


def _filter_articles(
    articles: list[Article],
    *,
    source_filter: str,
    type_filter: str,
    text_filter: str,
) -> list[Article]:
    """Filtre la liste d'articles affichée dans l'onglet principal."""
    filtered = articles
    if source_filter != "Toutes":
        filtered = [a for a in filtered if a.source == source_filter]
    if type_filter != "Tous":
        filtered = [a for a in filtered if a.type.value == type_filter]
    if text_filter.strip():
        needle = text_filter.strip().lower()
        filtered = [
            a
            for a in filtered
            if needle in a.titre.lower() or needle in a.abstract.lower()
        ]
    return filtered


def main() -> None:
    """Point d'entrée de l'interface Streamlit."""
    st.set_page_config(
        page_title="Veille Scientifique & Tendances IA",
        page_icon="🔬",
        layout="wide",
    )

    settings = _load_settings()
    article_repo, summary_repo = _init_repositories(settings)

    st.title("🔬 Veille Scientifique & Prédiction de Tendances")
    st.caption(
        "Prototype Phases 1 & 2 — Collecte multi-sources (arXiv, OpenAlex), "
        "dédoublonnage SQLite et résumés structurés par LLM avec cache."
    )

    # ------------------------------------------------------------------
    # Barre latérale : paramètres de recherche & lancement du pipeline
    # ------------------------------------------------------------------
    with st.sidebar:
        st.header("⚙️ Configuration")
        key_ok = _is_llm_key_configured(settings)
        st.markdown(
            f"**LLM actif** : `{settings.llm_provider}` / `{settings.llm_model}`\n\n"
            + ("✅ Clé API détectée dans `.env`" if key_ok else "⚠️ Clé API manquante dans `.env`")
        )
        st.divider()

        st.header("🔎 Recherche scientifique")
        query = st.text_input("Domaine / Sujet", value="LLM agents")

        col_y1, col_y2 = st.columns(2)
        with col_y1:
            year_from = int(
                st.number_input("Année début", min_value=2000, max_value=2030, value=2024, step=1)
            )
        with col_y2:
            year_to = int(
                st.number_input("Année fin", min_value=2000, max_value=2030, value=2026, step=1)
            )

        type_choices = ["Tous"] + [t.value for t in SourceType]
        selected_type = st.selectbox("Type de source (filtre)", options=type_choices, index=0)

        st.markdown("**Sources actives**")
        use_arxiv = st.checkbox("arXiv (sans clé)", value=True)
        use_openalex = st.checkbox("OpenAlex (sans clé)", value=True)
        selected_sources: list[str] = []
        if use_arxiv:
            selected_sources.append("arxiv")
        if use_openalex:
            selected_sources.append("openalex")

        limit_per_source = st.slider(
            "Max articles par source", min_value=1, max_value=50, value=5
        )
        force_refresh = st.checkbox("Forcer la régénération des résumés", value=False)

        st.divider()
        btn_collect = st.button("1️⃣ Collecter les articles", width="stretch")
        btn_summarize = st.button("2️⃣ Résumer les articles filtrés", width="stretch")
        btn_both = st.button(
            "⚡ Collecter + Résumer", type="primary", width="stretch"
        )

    # Validation basique des paramètres avant exécution
    if (btn_collect or btn_both) and year_from > year_to:
        st.error("L'année de début doit être inférieure ou égale à l'année de fin.")
    elif (btn_collect or btn_both) and not selected_sources:
        st.error("Sélectionne au moins une source (arXiv ou OpenAlex).")
    elif (btn_collect or btn_both) and not query.strip():
        st.error("Saisis un domaine ou un sujet de recherche.")
    else:
        collected_now: Optional[list[Article]] = None
        if btn_collect or btn_both:
            collected_now = _run_collection(
                settings=settings,
                article_repo=article_repo,
                query=query,
                year_from=year_from,
                year_to=year_to,
                limit_per_source=limit_per_source,
                sources=selected_sources,
            )

        if btn_both and collected_now is not None:
            _run_summarization(
                settings=settings,
                summary_repo=summary_repo,
                articles=collected_now,
                force_refresh=force_refresh,
            )

    # Chargement de l'état courant depuis SQLite
    all_articles = article_repo.list_articles(year_from=year_from, year_to=year_to)
    summaries_map = {
        s.article_id: s for s in summary_repo.list_summaries()
    }

    if btn_summarize:
        target_articles = _filter_articles(
            all_articles,
            source_filter="Toutes",
            type_filter=selected_type,
            text_filter="",
        )
        _run_summarization(
            settings=settings,
            summary_repo=summary_repo,
            articles=target_articles,
            force_refresh=force_refresh,
        )
        summaries_map = {s.article_id: s for s in summary_repo.list_summaries()}

    # ------------------------------------------------------------------
    # Indicateurs clés
    # ------------------------------------------------------------------
    total_db = article_repo.count()
    total_summaries = summary_repo.count()
    coverage = int((total_summaries / total_db) * 100) if total_db > 0 else 0

    m1, m2, m3 = st.columns(3)
    m1.metric("Articles en base SQLite", total_db)
    m2.metric("Résumés en cache", total_summaries)
    m3.metric("Couverture résumés", f"{coverage}%")

    # ------------------------------------------------------------------
    # Onglets principaux
    # ------------------------------------------------------------------
    tab_articles, tab_themes, tab_trends = st.tabs(
        [
            "📄 Articles & Résumés",
            "🧩 Thèmes (Phase 3)",
            "📈 Tendances & Prédictions (Phase 4)",
        ]
    )

    with tab_articles:
        f_col1, f_col2 = st.columns([1, 2])
        with f_col1:
            source_filter = st.selectbox(
                "Filtrer par source", options=["Toutes", "arxiv", "openalex"]
            )
        with f_col2:
            text_filter = st.text_input("Rechercher dans les titres / abstracts", value="")

        displayed_articles = _filter_articles(
            all_articles,
            source_filter=source_filter,
            type_filter=selected_type,
            text_filter=text_filter,
        )

        if not displayed_articles:
            st.info(
                "Aucun article enregistré pour ces critères. "
                "Clique sur **Collecter les articles** dans la barre latérale."
            )
        else:
            rows = [
                {
                    "ID": art.id,
                    "Titre": art.titre,
                    "Année": art.annee,
                    "Source": art.source,
                    "Type": art.type.value,
                    "Auteurs": ", ".join(art.auteurs[:3])
                    + (" et al." if len(art.auteurs) > 3 else ""),
                    "Résumé LLM": "✅ En cache" if art.id in summaries_map else "⏳ À générer",
                    "URL": art.url,
                }
                for art in displayed_articles
            ]
            df = pd.DataFrame(rows)
            st.dataframe(
                df,
                width="stretch",
                hide_index=True,
                column_config={
                    "URL": st.column_config.LinkColumn("Lien", display_text="Ouvrir"),
                },
            )

            st.subheader("Détails et résumés structurés")
            for art in displayed_articles:
                has_summary = art.id in summaries_map
                badge = "✅" if has_summary else "⏳"
                header = f"{badge} [{art.annee}] {art.titre} ({art.source})"

                with st.expander(header, expanded=False):
                    meta_parts = [f"**ID** : `{art.id}`", f"**Source** : `{art.source}`"]
                    if art.doi:
                        meta_parts.append(f"**DOI** : `{art.doi}`")
                    if art.url:
                        meta_parts.append(f"[Lien vers l'article]({art.url})")
                    st.markdown(" | ".join(meta_parts))

                    if art.auteurs:
                        st.markdown(f"**Auteurs** : {', '.join(art.auteurs)}")

                    st.markdown("**Abstract original**")
                    st.write(art.abstract or "_Abstract indisponible._")

                    st.divider()
                    if has_summary:
                        st.markdown("### 🤖 Résumé structuré (LLM)")
                        _render_summary_card(summaries_map[art.id])
                    else:
                        if st.button(
                            "🤖 Résumer cet article avec le LLM",
                            key=f"summarize_{art.id}",
                        ):
                            _run_summarization(
                                settings=settings,
                                summary_repo=summary_repo,
                                articles=[art],
                                force_refresh=False,
                            )
                            st.rerun()

    with tab_themes:
        st.info(
            "**À venir en Phase 3** : calcul des embeddings (`sentence-transformers`), "
            "stockage dans **ChromaDB**, clustering automatique des articles par thème "
            "et synthèses fusionnées générées par le LLM."
        )

    with tab_trends:
        st.info(
            "**À venir en Phase 4 & 5** : analyse quantitative de croissance par thème/année, "
            "graphiques interactifs **Plotly**, prédictions **RAG** avec citations strictes `[id]` "
            "et export du rapport en **Markdown / PDF**."
        )


if __name__ == "__main__":
    main()
