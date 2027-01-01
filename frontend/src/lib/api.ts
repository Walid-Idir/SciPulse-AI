import type {
  ArticlesListResponse,
  AuthResponse,
  ClusteringResult,
  CollectPayload,
  CollectionResult,
  ConfigStatus,
  MicroservicesStatusResponse,
  MlflowRunsResponse,
  SemanticSearchResponse,
  SummarizationResult,
  SummarizeOneResponse,
  TrendReport,
  UserPublic,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL !== undefined
    ? process.env.NEXT_PUBLIC_API_URL
    : "http://localhost:8000";

const TOKEN_STORAGE_KEY = "scipulse_jwt_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export class UnauthorizedError extends Error {
  constructor(message = "Session expirée ou non authentifiée.") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

async function request<T>(
  path: string,
  init?: RequestInit,
  options?: { skipAuth?: boolean }
): Promise<T> {
  const token = options?.skipAuth ? null : getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string>) ?? {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });

  if (!response.ok) {
    let detail = `Erreur API HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = String(body.detail[0].msg);
      }
    } catch {
      // Ignore JSON parse error on non-JSON error body
    }
    if (response.status === 401 && !options?.skipAuth) {
      clearStoredToken();
      throw new UnauthorizedError(detail);
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await request<AuthResponse>(
    "/api/auth/login",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    { skipAuth: true }
  );
  setStoredToken(res.access_token);
  return res;
}

export async function registerUser(payload: {
  email: string;
  full_name: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await request<AuthResponse>(
    "/api/auth/register",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    { skipAuth: true }
  );
  setStoredToken(res.access_token);
  return res;
}

export function fetchCurrentUser(): Promise<UserPublic> {
  return request<UserPublic>("/api/auth/me");
}

export function fetchConfig(): Promise<ConfigStatus> {
  return request<ConfigStatus>("/api/config");
}

export function fetchArticles(params?: {
  source?: string;
  type?: string;
  year_from?: number;
  year_to?: number;
  q?: string;
}): Promise<ArticlesListResponse> {
  const sp = new URLSearchParams();
  if (params?.source && params.source !== "all") sp.set("source", params.source);
  if (params?.type && params.type !== "all") sp.set("type", params.type);
  if (params?.year_from) sp.set("year_from", String(params.year_from));
  if (params?.year_to) sp.set("year_to", String(params.year_to));
  if (params?.q && params.q.trim()) sp.set("q", params.q.trim());

  const qs = sp.toString();
  return request<ArticlesListResponse>(`/api/articles${qs ? `?${qs}` : ""}`);
}

export function collectArticles(payload: CollectPayload): Promise<CollectionResult> {
  return request<CollectionResult>("/api/collect", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function summarizeBatch(
  articleIds: string[] | null,
  forceRefresh = false
): Promise<SummarizationResult> {
  return request<SummarizationResult>("/api/summarize", {
    method: "POST",
    body: JSON.stringify({
      article_ids: articleIds,
      force_refresh: forceRefresh,
    }),
  });
}

export function summarizeOne(
  articleId: string,
  forceRefresh = false
): Promise<SummarizeOneResponse> {
  const encodedId = encodeURIComponent(articleId);
  return request<SummarizeOneResponse>(`/api/articles/${encodedId}/summarize`, {
    method: "POST",
    body: JSON.stringify({ force_refresh: forceRefresh }),
  });
}

export function clearArticles(): Promise<{
  deleted_articles: number;
  deleted_summaries: number;
}> {
  return request("/api/articles", { method: "DELETE" });
}

export function fetchMicroservicesStatus(): Promise<MicroservicesStatusResponse> {
  return request<MicroservicesStatusResponse>("/api/microservices/status");
}

export function fetchMlflowRuns(limit = 15): Promise<MlflowRunsResponse> {
  return request<MlflowRunsResponse>(`/api/mlflow/runs?limit=${limit}`);
}

export function fetchThemes(): Promise<ClusteringResult> {
  return request<ClusteringResult>("/api/themes");
}

export function analyzeThemes(
  nClusters: number | null = null,
  articleIds?: string[]
): Promise<ClusteringResult> {
  return request<ClusteringResult>("/api/themes/analyze", {
    method: "POST",
    body: JSON.stringify({
      n_clusters: nClusters,
      article_ids: articleIds && articleIds.length > 0 ? articleIds : undefined,
    }),
  });
}

export function semanticSearch(
  q: string,
  limit = 5
): Promise<SemanticSearchResponse> {
  const sp = new URLSearchParams({ q, limit: String(limit) });
  return request<SemanticSearchResponse>(`/api/search/semantic?${sp.toString()}`);
}

export function fetchLatestTrends(): Promise<TrendReport | null> {
  return request<TrendReport | null>("/api/trends");
}

export function analyzeTrends(payload: {
  domaine: string;
  question: string;
  top_k?: number;
  article_ids?: string[];
}): Promise<TrendReport> {
  return request<TrendReport>("/api/trends/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function downloadTrendsPdf(filename: string): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {};
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const response = await fetch(`${API_BASE}/api/trends/export/pdf`, {
    method: "GET",
    headers,
    cache: "no-store",
  });
  if (response.status === 401) {
    clearStoredToken();
    throw new UnauthorizedError("Session expirée. Veuillez vous reconnecter.");
  }
  if (!response.ok) {
    throw new Error(`Erreur lors de l'export PDF (HTTP ${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
