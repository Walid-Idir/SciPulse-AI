"""Service de clustering thématique (KMeans sur embeddings ChromaDB) et synthèses fusionnées LLM."""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any, Callable, Optional

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize

from app.llm.base import BaseLLMProvider, LLMError, LLMResponseFormatError
from app.llm.prompts import load_prompt
from app.models.cluster_repository import ClusterRepository
from app.models.schemas import Article, ArticleSummary, ClusteringResult, ThemeCluster
from app.services.embedder import EmbedderService

logger = logging.getLogger(__name__)


def compute_year_distribution(articles: list[Article]) -> dict[int, int]:
    """Calcule la répartition du nombre d'articles par année (triée chronologiquement)."""
    counts = Counter(art.annee for art in articles)
    return dict(sorted(counts.items()))


def build_cluster_articles_block(
    articles: list[Article],
    summaries_by_id: dict[str, ArticleSummary],
) -> str:
    """Formate les articles d'un cluster pour le prompt de synthèse LLM."""
    blocks: list[str] = []
    for art in articles:
        summary = summaries_by_id.get(art.id)
        if summary is not None:
            blocks.append(
                f"- [{art.id}] ({art.annee}) {art.titre}\n"
                f"  Contribution : {summary.contribution_principale}\n"
                f"  Méthode : {summary.methode}\n"
                f"  Résultats : {summary.resultats}\n"
                f"  Mots-clés : {', '.join(summary.mots_cles)}"
            )
        else:
            blocks.append(
                f"- [{art.id}] ({art.annee}) {art.titre}\n"
                f"  Abstract : {art.abstract[:400]}"
            )
    return "\n\n".join(blocks)


def synthesize_cluster_with_llm(
    *,
    cluster_id: int,
    articles: list[Article],
    summaries_by_id: dict[str, ArticleSummary],
    llm_provider: BaseLLMProvider,
) -> ThemeCluster:
    """Appelle le LLM pour nommer un cluster et fusionner les résumés de ses articles."""
    years = compute_year_distribution(articles)
    system_prompt = load_prompt("synthesize_cluster_system.txt")
    user_template = load_prompt("synthesize_cluster_user.txt")
    user_prompt = user_template.format(
        nb_articles=len(articles),
        cluster_id=cluster_id + 1,
        repartition_annees=", ".join(f"{y}: {c}" for y, c in years.items()),
        articles_bloc=build_cluster_articles_block(articles, summaries_by_id),
    )

    raw_json = llm_provider.generate_json(
        user_prompt,
        system_prompt=system_prompt,
        temperature=0.2,
    )

    nom_theme = str(raw_json.get("nom_theme", "")).strip()
    synthese = str(raw_json.get("synthese", "")).strip()
    raw_keywords = raw_json.get("mots_cles") or []
    if isinstance(raw_keywords, str):
        keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()]
    elif isinstance(raw_keywords, list):
        keywords = [str(k).strip() for k in raw_keywords if str(k).strip()]
    else:
        keywords = []

    if not nom_theme or not synthese:
        raise LLMResponseFormatError(
            f"Réponse JSON incomplète pour la synthèse du cluster {cluster_id}."
        )

    return ThemeCluster(
        cluster_id=cluster_id,
        nom_theme=nom_theme,
        synthese=synthese,
        mots_cles=keywords[:8],
        article_ids=[art.id for art in articles],
        nb_articles=len(articles),
        articles_par_annee=years,
        methode_clustering="kmeans",
        llm_model=llm_provider.model,
    )


def fallback_cluster_synthesis(
    *,
    cluster_id: int,
    articles: list[Article],
    summaries_by_id: dict[str, ArticleSummary],
) -> ThemeCluster:
    """Synthèse de secours déterministe si le LLM est indisponible pour un cluster."""
    years = compute_year_distribution(articles)
    kw_counter: Counter[str] = Counter()
    for art in articles:
        summary = summaries_by_id.get(art.id)
        for kw in (summary.mots_cles if summary else art.mots_cles):
            if kw.strip():
                kw_counter[kw.strip()] += 1
    top_keywords = [kw for kw, _ in kw_counter.most_common(5)]
    theme_name = (
        f"Thème {cluster_id + 1} : {' / '.join(top_keywords[:2])}"
        if top_keywords
        else f"Thème scientifique #{cluster_id + 1}"
    )
    titles_ref = "; ".join(f"{art.titre} [{art.id}]" for art in articles[:4])
    synthese = (
        f"Ce cluster regroupe {len(articles)} publication(s) autour des concepts "
        f"{', '.join(top_keywords) or 'communs du corpus'}, incluant : {titles_ref}."
    )
    return ThemeCluster(
        cluster_id=cluster_id,
        nom_theme=theme_name,
        synthese=synthese,
        mots_cles=top_keywords,
        article_ids=[art.id for art in articles],
        nb_articles=len(articles),
        articles_par_annee=years,
        methode_clustering="kmeans",
        llm_model="fallback",
    )


def partition_embeddings_kmeans(
    article_ids: list[str],
    embeddings: list[list[float]],
    *,
    n_clusters: Optional[int] = None,
    max_auto_clusters: int = 6,
) -> dict[int, list[str]]:
    """Regroupe les identifiants d'articles par KMeans sur leurs embeddings normalisés L2.

    Si `n_clusters` est None, sélectionne automatiquement le `k` maximisant le score silhouette.
    """
    n = len(article_ids)
    if n == 0:
        return {}
    if n <= 2 or (n_clusters is not None and n_clusters <= 1):
        return {0: list(article_ids)}

    matrix = normalize(np.asarray(embeddings, dtype=np.float64), norm="l2")

    if n_clusters is not None:
        k = max(1, min(n_clusters, n))
        if k == 1 or k == n:
            if k == 1:
                return {0: list(article_ids)}
            return {idx: [art_id] for idx, art_id in enumerate(article_ids)}
        best_labels = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(matrix)
    else:
        upper = min(max_auto_clusters, n - 1)
        best_k = 2
        best_score = -1.0
        best_labels = None

        for candidate_k in range(2, upper + 1):
            model = KMeans(n_clusters=candidate_k, random_state=42, n_init=10)
            labels = model.fit_predict(matrix)
            # Évite les scores invalides si tous les vecteurs sont identiques
            if len(set(labels.tolist())) < 2:
                continue
            score = float(silhouette_score(matrix, labels, metric="cosine"))
            if score > best_score:
                best_score = score
                best_k = candidate_k
                best_labels = labels

        if best_labels is None:
            return {0: list(article_ids)}
        logger.info("KMeans auto : k=%d retenu (silhouette=%.3f)", best_k, best_score)

    grouped: dict[int, list[str]] = {}
    for art_id, label in zip(article_ids, best_labels.tolist()):
        grouped.setdefault(int(label), []).append(art_id)

    # Réindexe proprement les clusters par taille décroissante (0, 1, 2, ...)
    ordered_groups = sorted(grouped.values(), key=len, reverse=True)
    return {idx: member_ids for idx, member_ids in enumerate(ordered_groups)}


def compute_clustering_silhouette(
    article_ids: list[str],
    embeddings: list[list[float]],
    grouped: dict[int, list[str]],
) -> Optional[float]:
    """Calcule le score silhouette cosinus d'une partition (retourne None si < 2 clusters)."""
    if len(grouped) < 2 or len(article_ids) < 3:
        return None
    label_by_id = {aid: cid for cid, members in grouped.items() for aid in members}
    labels = [label_by_id.get(aid, 0) for aid in article_ids]
    if len(set(labels)) < 2 or len(set(labels)) >= len(article_ids):
        return None
    matrix = normalize(np.asarray(embeddings, dtype=np.float64), norm="l2")
    return float(silhouette_score(matrix, labels, metric="cosine"))


class ClusteringService:
    """Orchestre : indexation ChromaDB -> clustering KMeans -> synthèses LLM -> SQLite."""

    def __init__(
        self,
        *,
        embedder: EmbedderService,
        cluster_repository: ClusterRepository,
        llm_provider: Optional[BaseLLMProvider] = None,
        synthesizer_fn: Optional[
            Callable[[int, list[Article], dict[str, ArticleSummary]], ThemeCluster]
        ] = None,
    ) -> None:
        self.embedder = embedder
        self.cluster_repository = cluster_repository
        self.llm_provider = llm_provider
        self._synthesizer_fn = synthesizer_fn

    def cluster_and_synthesize(
        self,
        articles: list[Article],
        summaries_by_id: dict[str, ArticleSummary],
        *,
        n_clusters: Optional[int] = None,
    ) -> ClusteringResult:
        """Exécute le pipeline complet Phase 3 et sauvegarde les thèmes dans SQLite."""
        if not articles:
            self.cluster_repository.clear_all()
            return ClusteringResult(
                clusters=[],
                total_vecteurs_indexes=self.embedder.count(),
                total_articles_clusterises=0,
                methode_clustering="kmeans",
                embedding_model=self.embedder.model_name,
            )

        # 1. Indexation (upsert) dans ChromaDB
        self.embedder.index_articles(articles, summaries_by_id)

        # 2. Récupération des vecteurs pour les articles ciblés
        target_ids = [art.id for art in articles]
        ids, embeddings, _ = self.embedder.get_embeddings(article_ids=target_ids)
        articles_by_id = {art.id: art for art in articles}

        # 3. Clustering KMeans sur les embeddings normalisés
        grouped = partition_embeddings_kmeans(ids, embeddings, n_clusters=n_clusters)

        # 4. Synthèse fusionnée par cluster (via LLM ou fallback sécurisé)
        clusters: list[ThemeCluster] = []
        for cluster_id, member_ids in grouped.items():
            member_articles = [
                articles_by_id[mid] for mid in member_ids if mid in articles_by_id
            ]
            if not member_articles:
                continue

            theme = self._synthesize_one(cluster_id, member_articles, summaries_by_id)
            clusters.append(theme)

        # 5. Persistance dans SQLite
        self.cluster_repository.replace_all(clusters)

        return ClusteringResult(
            clusters=clusters,
            total_vecteurs_indexes=self.embedder.count(),
            total_articles_clusterises=len(ids),
            methode_clustering="kmeans",
            embedding_model=self.embedder.model_name,
        )

    def _synthesize_one(
        self,
        cluster_id: int,
        articles: list[Article],
        summaries_by_id: dict[str, ArticleSummary],
    ) -> ThemeCluster:
        if self._synthesizer_fn is not None:
            return self._synthesizer_fn(cluster_id, articles, summaries_by_id)

        if self.llm_provider is not None:
            try:
                return synthesize_cluster_with_llm(
                    cluster_id=cluster_id,
                    articles=articles,
                    summaries_by_id=summaries_by_id,
                    llm_provider=self.llm_provider,
                )
            except LLMError as exc:
                logger.warning(
                    "Échec synthèse LLM pour cluster %d (%s) -> fallback utilisé.",
                    cluster_id,
                    exc,
                )

        return fallback_cluster_synthesis(
            cluster_id=cluster_id,
            articles=articles,
            summaries_by_id=summaries_by_id,
        )
