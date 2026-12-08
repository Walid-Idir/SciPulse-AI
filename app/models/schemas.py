"""Modèles Pydantic et utilitaires de normalisation pour les articles."""

from __future__ import annotations

import re
import unicodedata
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class SourceType(str, Enum):
    """Types de sources pris en charge par l'application."""

    ARTICLE = "article"
    PREPRINT = "preprint"
    MAGAZINE = "magazine"
    DOCUMENTAIRE = "documentaire"


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    """Normalise un DOI (minuscules, sans préfixe d'URL ni espaces)."""
    if not doi:
        return None
    cleaned = doi.strip().lower()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
    ):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def normalize_title(title: str) -> str:
    """Normalise un titre pour le dédoublonnage (sans accents, ponctuation, casse)."""
    decomposed = unicodedata.normalize("NFKD", title)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    alnum_only = re.sub(r"[^a-z0-9]+", " ", without_accents.lower())
    return " ".join(alnum_only.split())


class Article(BaseModel):
    """Représentation unifiée d'un article scientifique issu d'un collecteur."""

    id: str = Field(..., min_length=1, description="Identifiant unique de l'article (ex. arxiv:2401.00001)")
    titre: str = Field(..., min_length=1, description="Titre de l'article")
    auteurs: list[str] = Field(default_factory=list, description="Liste des auteurs")
    annee: int = Field(..., ge=1900, le=2100, description="Année de publication")
    source: str = Field(..., min_length=1, description="Nom de la source (ex. arxiv, openalex)")
    type: SourceType = Field(default=SourceType.ARTICLE, description="Type de publication")
    abstract: str = Field(default="", description="Résumé textuel de l'article")
    url: str = Field(default="", description="URL vers la page ou le PDF de l'article")
    doi: Optional[str] = Field(default=None, description="Digital Object Identifier normalisé")
    mots_cles: list[str] = Field(default_factory=list, description="Mots-clés ou catégories thématiques")

    @field_validator("titre", "source", mode="before")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        if isinstance(value, str):
            return " ".join(value.split())
        return value

    @field_validator("abstract", mode="before")
    @classmethod
    def _clean_abstract(cls, value: Optional[str]) -> str:
        if not value:
            return ""
        return " ".join(str(value).split())

    @field_validator("doi", mode="before")
    @classmethod
    def _clean_doi(cls, value: Optional[str]) -> Optional[str]:
        return normalize_doi(value)

    @property
    def doi_normalise(self) -> Optional[str]:
        """Retourne le DOI normalisé s'il existe."""
        return normalize_doi(self.doi)

    @property
    def titre_normalise(self) -> str:
        """Retourne le titre normalisé pour la détection de doublons."""
        return normalize_title(self.titre)


class CollectionResult(BaseModel):
    """Bilan d'une opération de collecte multi-sources."""

    articles: list[Article] = Field(default_factory=list)
    total_recuperes: int = 0
    total_inseres: int = 0
    total_doublons: int = 0
    erreurs_par_source: dict[str, str] = Field(default_factory=dict)


class ArticleSummary(BaseModel):
    """Résumé structuré généré par LLM pour un article scientifique."""

    article_id: str = Field(..., min_length=1, description="Identifiant de l'article résumé")
    probleme: str = Field(..., description="Problème scientifique abordé")
    methode: str = Field(..., description="Approche ou méthodologie proposée")
    resultats: str = Field(..., description="Principaux résultats obtenus")
    limites: str = Field(..., description="Limites identifiées par les auteurs ou dans l'abstract")
    mots_cles: list[str] = Field(default_factory=list, description="Mots-clés extraits par le LLM")
    contribution_principale: str = Field(..., description="Contribution majeure de l'article")
    llm_provider: str = Field(default="", description="Fournisseur LLM utilisé (ex. gemini)")
    llm_model: str = Field(default="", description="Modèle LLM utilisé (ex. gemini-3.5-flash-lite)")

    @field_validator("mots_cles", mode="before")
    @classmethod
    def _normalize_keywords(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [kw.strip() for kw in value.split(",") if kw.strip()]
        if isinstance(value, list):
            return [str(kw).strip() for kw in value if str(kw).strip()]
        return []

    def to_embedding_text(self) -> str:
        """Construit un texte synthétique prêt pour l'indexation vectorielle (Phase 3)."""
        keywords = ", ".join(self.mots_cles)
        return (
            f"Contribution : {self.contribution_principale}\n"
            f"Problème : {self.probleme}\n"
            f"Méthode : {self.methode}\n"
            f"Résultats : {self.resultats}\n"
            f"Limites : {self.limites}\n"
            f"Mots-clés : {keywords}"
        )


class SummarizationResult(BaseModel):
    """Bilan d'un lot de résumés d'articles."""

    summaries: list[ArticleSummary] = Field(default_factory=list)
    total_from_cache: int = 0
    total_generated: int = 0
    erreurs_par_article: dict[str, str] = Field(default_factory=dict)


class ThemeCluster(BaseModel):
    """Représentation d'un thème détecté par clustering et synthétisé par le LLM."""

    cluster_id: int = Field(..., ge=0, description="Identifiant numérique du cluster")
    nom_theme: str = Field(..., min_length=1, description="Nom lisible du thème généré par le LLM")
    synthese: str = Field(..., description="Synthèse fusionnée des articles du cluster")
    mots_cles: list[str] = Field(default_factory=list, description="Mots-clés représentatifs du thème")
    article_ids: list[str] = Field(default_factory=list, description="Identifiants des articles membres")
    nb_articles: int = Field(default=0, ge=0, description="Nombre total d'articles dans le thème")
    articles_par_annee: dict[int, int] = Field(
        default_factory=dict,
        description="Répartition du nombre d'articles par année (ex. {2024: 2, 2025: 5})",
    )
    methode_clustering: str = Field(default="kmeans", description="Algorithme utilisé (kmeans ou bertopic)")
    llm_model: str = Field(default="", description="Modèle LLM ayant généré la synthèse")


class ClusteringResult(BaseModel):
    """Bilan complet de l'indexation ChromaDB + clustering + synthèses fusionnées."""

    clusters: list[ThemeCluster] = Field(default_factory=list)
    total_vecteurs_indexes: int = 0
    total_articles_clusterises: int = 0
    methode_clustering: str = "kmeans"
    embedding_model: str = ""


class ThemeTrendStats(BaseModel):
    """Statistiques quantitatives d'évolution d'un thème dans le temps."""

    cluster_id: int
    nom_theme: str
    nb_articles_total: int
    articles_par_annee: dict[int, int] = Field(default_factory=dict)
    taux_croissance_pct: float = Field(
        default=0.0,
        description="Taux de croissance (%) entre le début et la fin de la période",
    )
    statut: str = Field(
        default="stable",
        description="Dynamique détectée : 'emergent' | 'stable' | 'declin'",
    )
    part_corpus_pct: float = Field(default=0.0, description="Part du thème dans le corpus (%)")


class QuantitativeTrendSummary(BaseModel):
    """Vue quantitative globale du corpus par année et par thème."""

    annees: list[int] = Field(default_factory=list)
    total_articles: int = 0
    articles_par_annee_global: dict[int, int] = Field(default_factory=dict)
    themes: list[ThemeTrendStats] = Field(default_factory=list)
    themes_emergents: list[str] = Field(default_factory=list)
    themes_en_declin: list[str] = Field(default_factory=list)


class TrendPredictionItem(BaseModel):
    """Prédiction argumentée à 1-3 ans appuyée par des citations vérifiées."""

    titre: str
    description: str
    horizon: str = "1-3 ans"
    niveau_confiance: str = "moyen"
    sources: list[str] = Field(default_factory=list)


class TrendReport(BaseModel):
    """Rapport final combinant statistiques quantitatives et RAG prédictif sourcé."""

    domaine: str
    question: str = ""
    synthese_executive: str
    tendances_actuelles: list[str] = Field(default_factory=list)
    themes_emergents: list[str] = Field(default_factory=list)
    themes_en_declin: list[str] = Field(default_factory=list)
    predictions: list[TrendPredictionItem] = Field(default_factory=list)
    niveau_confiance_global: str = "moyen"
    justification_confiance: str = ""
    citations_verifiees: list[str] = Field(default_factory=list)
    citations_hors_corpus_filtrees: list[str] = Field(default_factory=list)
    stats_quantitatives: QuantitativeTrendSummary
    llm_model: str = ""
    rapport_markdown: str = ""


class UserPublic(BaseModel):
    """Profil public d'un utilisateur authentifié (sans hash de mot de passe)."""

    id: int
    email: str
    full_name: str
    role: str = "researcher"


class RegisterRequest(BaseModel):
    """Données d'inscription d'un nouvel utilisateur."""

    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        cleaned = str(value).strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Adresse e-mail invalide.")
        return cleaned


class LoginRequest(BaseModel):
    """Données de connexion utilisateur."""

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return str(value).strip().lower()


class AuthResponse(BaseModel):
    """Réponse renvoyée après connexion ou inscription (JWT Bearer + profil)."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic
