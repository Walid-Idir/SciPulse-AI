"""Service RAG prédictif : combine ChromaDB, statistiques quantitatives et LLM avec vérification stricte des citations."""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

from app.llm.base import BaseLLMProvider, LLMError, LLMResponseFormatError
from app.llm.prompts import load_prompt
from app.models.schemas import (
    Article,
    QuantitativeTrendSummary,
    ThemeCluster,
    TrendPredictionItem,
    TrendReport,
)

logger = logging.getLogger(__name__)

_BRACKET_BLOCK_PATTERN = re.compile(r"\[([^\]]+)\]")
_SINGLE_ID_PATTERN = re.compile(r"(?:arxiv|openalex|s2|ieee):[^\s,;\]\)]+", re.IGNORECASE)


def extract_citations(text: str) -> list[str]:
    """Extrait la liste ordonnée et dédoublonnée des identifiants cités `[id]` ou `[id1, id2]`."""
    seen: set[str] = set()
    ordered: list[str] = []
    for block in _BRACKET_BLOCK_PATTERN.findall(text):
        for match in _SINGLE_ID_PATTERN.findall(block):
            cleaned = match.strip().rstrip(".,;")
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                ordered.append(cleaned)
    return ordered


def verify_and_filter_citations(
    raw_ids: list[str],
    valid_corpus_ids: set[str],
) -> tuple[list[str], list[str]]:
    """Sépare les citations authentiques du corpus des éventuelles citations hors-corpus."""
    verified: list[str] = []
    invalid: list[str] = []
    # Correspondance insensible à la casse pour préserver la casse exacte du corpus
    canonical_map = {vid.lower(): vid for vid in valid_corpus_ids}

    for cid in raw_ids:
        key = cid.strip().lower()
        if key in canonical_map:
            real_id = canonical_map[key]
            if real_id not in verified:
                verified.append(real_id)
        else:
            if cid not in invalid:
                invalid.append(cid)
    return verified, invalid


def format_stats_block(stats: QuantitativeTrendSummary) -> str:
    """Formate les statistiques quantitatives en texte lisible pour le LLM."""
    years_str = ", ".join(
        f"{year}: {count} article(s)"
        for year, count in stats.articles_par_annee_global.items()
    )
    lines = [
        f"- Total d'articles dans le corpus : {stats.total_articles}",
        f"- Répartition annuelle globale : {years_str or 'Aucune'}",
        f"- Thèmes émergents détectés quantitativement : {', '.join(stats.themes_emergents) or 'Aucun'}",
        f"- Thèmes en déclin détectés quantitativement : {', '.join(stats.themes_en_declin) or 'Aucun'}",
        "- Détail par thème :",
    ]
    for theme in stats.themes:
        timeline = ", ".join(f"{y}:{c}" for y, c in theme.articles_par_annee.items())
        lines.append(
            f"  * {theme.nom_theme} — {theme.nb_articles_total} articles ({theme.part_corpus_pct}%), "
            f"croissance={theme.taux_croissance_pct:+.1f}%, statut={theme.statut}, timeline=[{timeline}]"
        )
    return "\n".join(lines)


def format_clusters_block(clusters: list[ThemeCluster]) -> str:
    """Formate les synthèses fusionnées des clusters pour le prompt RAG."""
    if not clusters:
        return "Aucun cluster calculé."
    blocks: list[str] = []
    for c in clusters:
        blocks.append(
            f"### Thème : {c.nom_theme} ({c.nb_articles} articles)\n"
            f"Articles membres : {', '.join(f'[{aid}]' for aid in c.article_ids)}\n"
            f"Mots-clés : {', '.join(c.mots_cles)}\n"
            f"Synthèse : {c.synthese}"
        )
    return "\n\n".join(blocks)


def format_rag_docs_block(rag_hits: list[dict[str, Any]]) -> str:
    """Formate les résumés récupérés depuis ChromaDB avec leurs identifiants et scores."""
    if not rag_hits:
        return "Aucun document vectoriel supplémentaire."
    blocks: list[str] = []
    for hit in rag_hits:
        art_id = hit.get("article_id", "")
        meta = hit.get("metadata") or {}
        score = hit.get("score", 0.0)
        doc = str(hit.get("document", "")).strip()
        blocks.append(
            f"[{art_id}] (année={meta.get('annee', '?')}, source={meta.get('source', '?')}, similarité={score})\n"
            f"{doc[:900]}"
        )
    return "\n\n---\n\n".join(blocks)


def render_report_markdown(
    report: TrendReport,
    articles_by_id: dict[str, Article],
) -> str:
    """Génère le rapport final complet au format Markdown (prêt pour export .md / PDF)."""
    lines: list[str] = [
        f"# Rapport de Veille Scientifique & Tendances — {report.domaine}",
        "",
        f"> **Question analysée** : {report.question or 'Vers quoi tend le domaine ?'}  ",
        f"> **Niveau de confiance global** : `{report.niveau_confiance_global.upper()}` — {report.justification_confiance}  ",
        f"> **Corpus analysé** : {report.stats_quantitatives.total_articles} articles · "
        f"{len(report.citations_verifiees)} source(s) vérifiée(s) citée(s)",
        "",
        "---",
        "",
        "## 1. Synthèse exécutive",
        "",
        report.synthese_executive,
        "",
        "## 2. Analyse quantitative par thème",
        "",
        "| Thème | Articles | Part du corpus | Croissance | Dynamique | Répartition annuelle |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ]

    for theme in report.stats_quantitatives.themes:
        timeline = ", ".join(f"{y}: {c}" for y, c in theme.articles_par_annee.items())
        lines.append(
            f"| {theme.nom_theme} | {theme.nb_articles_total} | {theme.part_corpus_pct}% | "
            f"{theme.taux_croissance_pct:+.1f}% | **{theme.statut}** | {timeline} |"
        )

    lines.extend(["", "## 3. Tendances actuelles", ""])
    for trend in report.tendances_actuelles:
        lines.append(f"- {trend}")

    if report.themes_emergents:
        lines.extend(["", "## 4. Thèmes émergents", ""])
        for item in report.themes_emergents:
            lines.append(f"- 🚀 {item}")

    if report.themes_en_declin:
        lines.extend(["", "## 5. Thèmes en déclin ou ralentissement", ""])
        for item in report.themes_en_declin:
            lines.append(f"- 📉 {item}")

    lines.extend(["", "## 6. Prédictions à 1–3 ans (RAG sourcé)", ""])
    for idx, pred in enumerate(report.predictions, start=1):
        sources_md = ", ".join(f"`[{src}]`" for src in pred.sources) or "_Aucune_"
        lines.extend(
            [
                f"### {idx}. {pred.titre}",
                f"- **Horizon** : {pred.horizon} · **Confiance** : `{pred.niveau_confiance}`",
                f"- **Sources** : {sources_md}",
                "",
                pred.description,
                "",
            ]
        )

    lines.extend(["---", "", "## 7. Bibliographie des sources vérifiées", ""])
    cited_ids = report.citations_verifiees or list(articles_by_id.keys())
    for aid in cited_ids:
        art = articles_by_id.get(aid)
        if art is None:
            continue
        authors = ", ".join(art.auteurs[:3]) + (" et al." if len(art.auteurs) > 3 else "")
        link = f" — [Lien]({art.url})" if art.url else ""
        doi = f" · DOI: `{art.doi}`" if art.doi else ""
        lines.append(f"- **`[{art.id}]`** ({art.annee}) *{art.titre}* — {authors}{doi}{link}")

    return "\n".join(lines).strip() + "\n"


def predict_trends_with_llm(
    *,
    domaine: str,
    question: str,
    articles: list[Article],
    clusters: list[ThemeCluster],
    stats: QuantitativeTrendSummary,
    rag_hits: list[dict[str, Any]],
    llm_provider: BaseLLMProvider,
) -> TrendReport:
    """Exécute la génération RAG prédictive avec vérification anti-hallucination des citations."""
    articles_by_id = {a.id: a for a in articles}
    valid_ids = set(articles_by_id.keys())

    system_prompt = load_prompt("predict_trends_system.txt")
    user_template = load_prompt("predict_trends_user.txt")

    allowed_ids_block = "\n".join(
        f"- [{a.id}] ({a.annee}) {a.titre}" for a in articles
    )
    user_prompt = user_template.format(
        domaine=domaine,
        question=question,
        allowed_ids=allowed_ids_block,
        stats_block=format_stats_block(stats),
        clusters_block=format_clusters_block(clusters),
        rag_docs_block=format_rag_docs_block(rag_hits),
    )

    raw_json = llm_provider.generate_json(
        user_prompt,
        system_prompt=system_prompt,
        temperature=0.2,
    )

    synthese_exec = str(raw_json.get("synthese_executive", "")).strip()
    if not synthese_exec:
        raise LLMResponseFormatError("Le rapport RAG ne contient pas de 'synthese_executive'.")

    tendances_actuelles = [
        str(t).strip()
        for t in (raw_json.get("tendances_actuelles") or [])
        if str(t).strip()
    ]
    themes_emergents = [
        str(t).strip()
        for t in (raw_json.get("themes_emergents") or stats.themes_emergents)
        if str(t).strip()
    ]
    themes_en_declin = [
        str(t).strip()
        for t in (raw_json.get("themes_en_declin") or stats.themes_en_declin)
        if str(t).strip()
    ]

    all_mentioned_ids: list[str] = []
    all_mentioned_ids.extend(extract_citations(synthese_exec))
    for t in tendances_actuelles:
        all_mentioned_ids.extend(extract_citations(t))

    predictions: list[TrendPredictionItem] = []
    for item in raw_json.get("predictions") or []:
        if not isinstance(item, dict):
            continue
        titre = str(item.get("titre", "")).strip()
        desc = str(item.get("description", "")).strip()
        if not titre or not desc:
            continue
        raw_sources = [str(s).strip("[] ") for s in (item.get("sources") or []) if str(s).strip()]
        inline_sources = extract_citations(desc)
        verified_pred_sources, invalid_pred = verify_and_filter_citations(
            raw_sources + inline_sources, valid_ids
        )
        all_mentioned_ids.extend(raw_sources + inline_sources)
        if invalid_pred:
            logger.warning("Citations hors-corpus filtrées dans une prédiction : %s", invalid_pred)

        conf = str(item.get("niveau_confiance", "moyen")).strip().lower()
        if conf not in ("faible", "moyen", "eleve"):
            conf = "moyen"

        predictions.append(
            TrendPredictionItem(
                titre=titre,
                description=desc,
                horizon=str(item.get("horizon", "1-3 ans")).strip() or "1-3 ans",
                niveau_confiance=conf,
                sources=verified_pred_sources,
            )
        )

    verified_global, invalid_global = verify_and_filter_citations(all_mentioned_ids, valid_ids)

    conf_global = str(raw_json.get("niveau_confiance_global", "moyen")).strip().lower()
    if conf_global not in ("faible", "moyen", "eleve"):
        conf_global = "moyen"

    report = TrendReport(
        domaine=domaine,
        question=question,
        synthese_executive=synthese_exec,
        tendances_actuelles=tendances_actuelles,
        themes_emergents=themes_emergents,
        themes_en_declin=themes_en_declin,
        predictions=predictions,
        niveau_confiance_global=conf_global,
        justification_confiance=str(
            raw_json.get(
                "justification_confiance",
                f"Basé sur {stats.total_articles} articles vérifiés du corpus.",
            )
        ).strip(),
        citations_verifiees=verified_global,
        citations_hors_corpus_filtrees=invalid_global,
        stats_quantitatives=stats,
        llm_model=llm_provider.model,
    )
    report.rapport_markdown = render_report_markdown(report, articles_by_id)
    return report


def fallback_trend_report(
    *,
    domaine: str,
    question: str,
    articles: list[Article],
    clusters: list[ThemeCluster],
    stats: QuantitativeTrendSummary,
) -> TrendReport:
    """Rapport de secours basé uniquement sur les statistiques si le LLM est indisponible."""
    articles_by_id = {a.id: a for a in articles}
    sample_ids = [a.id for a in articles[:3]]
    cite_str = " ".join(f"[{aid}]" for aid in sample_ids)

    predictions: list[TrendPredictionItem] = []
    for theme in stats.themes[:3]:
        cluster = next((c for c in clusters if c.cluster_id == theme.cluster_id), None)
        sources = cluster.article_ids[:3] if cluster else sample_ids
        predictions.append(
            TrendPredictionItem(
                titre=f"Évolution de « {theme.nom_theme} »",
                description=(
                    f"Ce thème représente {theme.part_corpus_pct}% du corpus avec une croissance "
                    f"de {theme.taux_croissance_pct:+.1f}% (statut : {theme.statut}), appuyé par "
                    f"{', '.join(f'[{s}]' for s in sources)}."
                ),
                horizon="1-3 ans",
                niveau_confiance="faible",
                sources=sources,
            )
        )

    report = TrendReport(
        domaine=domaine,
        question=question,
        synthese_executive=(
            f"Analyse quantitative de secours sur {stats.total_articles} publications "
            f"réparties sur {len(clusters)} thème(s) {cite_str}."
        ),
        tendances_actuelles=[
            f"{t.nom_theme} ({t.nb_articles_total} articles, {t.taux_croissance_pct:+.1f}%)"
            for t in stats.themes
        ],
        themes_emergents=stats.themes_emergents,
        themes_en_declin=stats.themes_en_declin,
        predictions=predictions,
        niveau_confiance_global="faible",
        justification_confiance="Rapport généré en mode secours sans inférence LLM.",
        citations_verifiees=list({s for p in predictions for s in p.sources}),
        citations_hors_corpus_filtrees=[],
        stats_quantitatives=stats,
        llm_model="fallback",
    )
    report.rapport_markdown = render_report_markdown(report, articles_by_id)
    return report
