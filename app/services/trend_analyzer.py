"""Analyse quantitative des tendances scientifiques par thème et par année."""

from __future__ import annotations

from collections import Counter

from app.models.schemas import (
    Article,
    QuantitativeTrendSummary,
    ThemeCluster,
    ThemeTrendStats,
)


def compute_growth_rate(yearly_counts: dict[int, int], all_years: list[int]) -> float:
    """Calcule le taux de croissance (%) d'un thème entre le début et la fin de la période."""
    if len(all_years) < 2:
        return 0.0

    first_year = all_years[0]
    last_year = all_years[-1]
    start_val = yearly_counts.get(first_year, 0)
    end_val = yearly_counts.get(last_year, 0)

    if start_val == 0 and end_val == 0:
        return 0.0
    if start_val == 0 and end_val > 0:
        # Thème apparu uniquement récemment : forte croissance marquée
        return round(100.0 * end_val, 1)
    return round(((end_val - start_val) / start_val) * 100.0, 1)


def classify_trend_status(
    *,
    growth_pct: float,
    yearly_counts: dict[int, int],
    all_years: list[int],
) -> str:
    """Classe un thème en 'emergent', 'declin' ou 'stable' selon sa dynamique récente."""
    if len(all_years) < 2:
        return "stable"

    first_year = all_years[0]
    last_year = all_years[-1]
    start_val = yearly_counts.get(first_year, 0)
    end_val = yearly_counts.get(last_year, 0)

    if growth_pct >= 25.0 or (start_val == 0 and end_val >= 2):
        return "emergent"
    if growth_pct <= -25.0 or (start_val >= 2 and end_val == 0):
        return "declin"
    return "stable"


class TrendAnalyzerService:
    """Calcule l'évolution temporelle, les taux de croissance et les dynamiques des thèmes."""

    def analyze(
        self,
        articles: list[Article],
        clusters: list[ThemeCluster],
    ) -> QuantitativeTrendSummary:
        """Produit les statistiques quantitatives globales et par thème."""
        if not articles:
            return QuantitativeTrendSummary()

        global_counts = Counter(art.annee for art in articles)
        all_years = sorted(global_counts.keys())
        total_articles = len(articles)

        theme_stats: list[ThemeTrendStats] = []
        emergents: list[str] = []
        en_declin: list[str] = []

        for cluster in clusters:
            complete_timeline = {
                year: int(cluster.articles_par_annee.get(year, 0))
                for year in all_years
            }
            growth_pct = compute_growth_rate(complete_timeline, all_years)
            statut = classify_trend_status(
                growth_pct=growth_pct,
                yearly_counts=complete_timeline,
                all_years=all_years,
            )
            share_pct = round((cluster.nb_articles / total_articles) * 100.0, 1)

            stat = ThemeTrendStats(
                cluster_id=cluster.cluster_id,
                nom_theme=cluster.nom_theme,
                nb_articles_total=cluster.nb_articles,
                articles_par_annee=complete_timeline,
                taux_croissance_pct=growth_pct,
                statut=statut,
                part_corpus_pct=share_pct,
            )
            theme_stats.append(stat)

            if statut == "emergent":
                emergents.append(cluster.nom_theme)
            elif statut == "declin":
                en_declin.append(cluster.nom_theme)

        # Trie les thèmes par taux de croissance décroissant puis volume décroissant
        theme_stats.sort(
            key=lambda s: (s.taux_croissance_pct, s.nb_articles_total),
            reverse=True,
        )

        return QuantitativeTrendSummary(
            annees=all_years,
            total_articles=total_articles,
            articles_par_annee_global=dict(sorted(global_counts.items())),
            themes=theme_stats,
            themes_emergents=emergents,
            themes_en_declin=en_declin,
        )
