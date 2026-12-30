"""Tests unitaires pour `MLflowTrackerService` (Clustering + RAG Tracking)."""

from pathlib import Path

from app.models.schemas import (
    ClusteringResult,
    QuantitativeTrendSummary,
    ThemeCluster,
    TrendPredictionItem,
    TrendReport,
)
from app.services.mlflow_tracker import MLflowTrackerService


def test_mlflow_tracker_logs_clustering_and_rag_runs(tmp_path: Path) -> None:
    db_file = tmp_path / "mlflow_test.db"
    artifacts_dir = tmp_path / "mlruns_test"
    tracker = MLflowTrackerService(
        enabled=True,
        tracking_uri=f"sqlite:///{db_file.as_posix()}",
        artifact_root=str(artifacts_dir),
        experiment_name="Test-SciPulse",
    )

    clustering_result = ClusteringResult(
        clusters=[
            ThemeCluster(
                cluster_id=0,
                nom_theme="Sécurité des agents",
                synthese="Synthèse [arxiv:1].",
                article_ids=["arxiv:1", "arxiv:2"],
                nb_articles=2,
                articles_par_annee={2025: 1, 2026: 1},
            )
        ],
        total_vecteurs_indexes=2,
        total_articles_clusterises=2,
        methode_clustering="kmeans",
        embedding_model="paraphrase-multilingual-MiniLM-L12-v2",
    )
    run_id_1 = tracker.log_clustering_run(
        clustering_result,
        requested_k=None,
        silhouette=0.7123,
        duration_seconds=1.25,
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
    )
    assert run_id_1 is not None

    trend_report = TrendReport(
        domaine="LLM agents",
        question="Vers quoi tend le domaine ?",
        synthese_executive="Croissance forte [arxiv:1].",
        tendances_actuelles=["Zero-trust [arxiv:1]"],
        themes_emergents=["Sécurité des agents"],
        predictions=[
            TrendPredictionItem(
                titre="Standardisation sécurité",
                description="Garde-fous natifs [arxiv:1].",
                sources=["arxiv:1"],
            )
        ],
        niveau_confiance_global="moyen",
        citations_verifiees=["arxiv:1"],
        citations_hors_corpus_filtrees=[],
        stats_quantitatives=QuantitativeTrendSummary(
            annees=[2025, 2026],
            total_articles=2,
            articles_par_annee_global={2025: 1, 2026: 1},
        ),
        llm_model="gemini-3.5-flash-lite",
        rapport_markdown="# Rapport Test\n",
    )
    run_id_2 = tracker.log_rag_trends_run(
        trend_report,
        top_k=5,
        duration_seconds=2.4,
        llm_provider="gemini",
    )
    assert run_id_2 is not None

    listed = tracker.list_recent_runs(limit=10)
    assert listed["enabled"] is True
    assert len(listed["runs"]) == 2
    stages = {r["stage"] for r in listed["runs"]}
    assert stages == {"clustering", "rag_trends"}

    rag_run = next(r for r in listed["runs"] if r["stage"] == "rag_trends")
    assert rag_run["metrics"]["citations_verifiees"] == 1.0
    assert rag_run["metrics"]["taux_citations_valides_pct"] == 100.0
