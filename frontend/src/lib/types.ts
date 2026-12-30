export type SourceType = "article" | "preprint" | "magazine" | "documentaire";

export interface Article {
  id: string;
  titre: string;
  auteurs: string[];
  annee: number;
  source: string;
  type: SourceType;
  abstract: string;
  url: string;
  doi: string | null;
  mots_cles: string[];
}

export interface ArticleSummary {
  article_id: string;
  probleme: string;
  methode: string;
  resultats: string;
  limites: string;
  mots_cles: string[];
  contribution_principale: string;
  llm_provider: string;
  llm_model: string;
}

export interface ArticleWithSummary {
  article: Article;
  summary: ArticleSummary | null;
}

export interface ConfigStatus {
  llm_provider: string;
  llm_model: string;
  llm_key_configured: boolean;
  available_sources: string[];
}

export interface ArticlesListResponse {
  items: ArticleWithSummary[];
  total_db: number;
  total_summaries: number;
}

export interface CollectPayload {
  query: string;
  year_from: number;
  year_to: number;
  limit_per_source: number;
  sources: string[];
}

export interface CollectionResult {
  articles: Article[];
  total_recuperes: number;
  total_inseres: number;
  total_doublons: number;
  erreurs_par_source: Record<string, string>;
}

export interface SummarizationResult {
  summaries: ArticleSummary[];
  total_from_cache: number;
  total_generated: number;
  erreurs_par_article: Record<string, string>;
}

export interface SummarizeOneResponse {
  summary: ArticleSummary;
  from_cache: boolean;
  served_by?: string | null;
}

export interface MicroserviceHealthItem {
  service: string;
  url: string;
  status: "online" | "offline";
  instance: string | null;
  circuit_breaker: string;
  fail_counter: number;
  error?: string;
}

export interface MicroservicesStatusResponse {
  gateway: string;
  dns_discovery: string;
  http_client: string;
  config_engine: string;
  services: MicroserviceHealthItem[];
}

export interface ThemeCluster {
  cluster_id: number;
  nom_theme: string;
  synthese: string;
  mots_cles: string[];
  article_ids: string[];
  nb_articles: number;
  articles_par_annee: Record<string, number>;
  methode_clustering: string;
  llm_model: string;
}

export interface ClusteringResult {
  clusters: ThemeCluster[];
  total_vecteurs_indexes: number;
  total_articles_clusterises: number;
  methode_clustering: string;
  embedding_model: string;
}

export interface SemanticSearchHit {
  article_id: string;
  document: string;
  metadata: {
    article_id?: string;
    titre?: string;
    annee?: number;
    source?: string;
  };
  distance: number;
  score: number;
}

export interface SemanticSearchResponse {
  query: string;
  results: SemanticSearchHit[];
}

export interface ThemeTrendStats {
  cluster_id: number;
  nom_theme: string;
  nb_articles_total: number;
  articles_par_annee: Record<string, number>;
  taux_croissance_pct: number;
  statut: "emergent" | "stable" | "declin" | string;
  part_corpus_pct: number;
}

export interface QuantitativeTrendSummary {
  annees: number[];
  total_articles: number;
  articles_par_annee_global: Record<string, number>;
  themes: ThemeTrendStats[];
  themes_emergents: string[];
  themes_en_declin: string[];
}

export interface TrendPredictionItem {
  titre: string;
  description: string;
  horizon: string;
  niveau_confiance: "faible" | "moyen" | "eleve" | string;
  sources: string[];
}

export interface TrendReport {
  domaine: string;
  question: string;
  synthese_executive: string;
  tendances_actuelles: string[];
  themes_emergents: string[];
  themes_en_declin: string[];
  predictions: TrendPredictionItem[];
  niveau_confiance_global: "faible" | "moyen" | "eleve" | string;
  justification_confiance: string;
  citations_verifiees: string[];
  citations_hors_corpus_filtrees: string[];
  stats_quantitatives: QuantitativeTrendSummary;
  llm_model: string;
  rapport_markdown: string;
}

export interface UserPublic {
  id: number;
  email: string;
  full_name: string;
  role: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserPublic;
}

export interface MlflowRunItem {
  run_id: string;
  run_name: string;
  stage: string;
  status: string;
  start_time_ms: number;
  params: Record<string, string>;
  metrics: Record<string, number>;
}

export interface MlflowRunsResponse {
  enabled: boolean;
  experiment_name: string;
  tracking_uri: string;
  ui_url: string;
  runs: MlflowRunItem[];
  error?: string;
}
