"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  ExternalLink,
  FileText,
  Filter,
  Layers,
  Loader2,
  LogOut,
  Network,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  TrendingUp,
  User as UserIcon,
} from "lucide-react";
import {
  analyzeThemes,
  analyzeTrends,
  clearArticles,
  clearStoredToken,
  collectArticles,
  fetchArticles,
  fetchConfig,
  fetchCurrentUser,
  fetchLatestTrends,
  fetchMicroservicesStatus,
  fetchMlflowRuns,
  fetchThemes,
  getStoredToken,
  summarizeBatch,
  summarizeOne,
  UnauthorizedError,
} from "@/lib/api";
import type {
  ArticleWithSummary,
  ClusteringResult,
  ConfigStatus,
  MicroservicesStatusResponse,
  MlflowRunsResponse,
  TrendReport,
  UserPublic,
} from "@/lib/types";
import { ArticleDetailDrawer } from "@/components/ArticleDetailDrawer";
import { AuthGate } from "@/components/AuthGate";
import {
  PipelineStepper,
  type PipelineStage,
} from "@/components/PipelineStepper";
import { SearchControlPanel } from "@/components/SearchControlPanel";
import { ThemesPanel } from "@/components/ThemesPanel";
import { ThemeToggle } from "@/components/ThemeToggle";
import { TrendsPanel } from "@/components/TrendsPanel";

type ActiveTab = "articles" | "database" | "microservices" | "themes" | "trends";
type SummaryFilter = "all" | "summarized" | "pending";

interface FeedbackBanner {
  kind: "success" | "warning" | "error";
  title: string;
  detail?: string;
}

export default function DashboardPage() {
  // Authentification JWT
  const [currentUser, setCurrentUser] = useState<UserPublic | null>(null);
  const [checkingAuth, setCheckingAuth] = useState<boolean>(true);

  // Configuration & état API
  const [config, setConfig] = useState<ConfigStatus | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean>(true);
  const [msStatus, setMsStatus] = useState<MicroservicesStatusResponse | null>(null);
  const [mlflowRuns, setMlflowRuns] = useState<MlflowRunsResponse | null>(null);
  const [clusteringResult, setClusteringResult] = useState<ClusteringResult | null>(null);
  const [trendReport, setTrendReport] = useState<TrendReport | null>(null);
  const [analyzingTrends, setAnalyzingTrends] = useState(false);

  // Paramètres de recherche (barre latérale)
  const [query, setQuery] = useState("LLM agents");
  const [yearFrom, setYearFrom] = useState(2024);
  const [yearTo, setYearTo] = useState(2026);
  const [sourceType, setSourceType] = useState("all");
  const [selectedSources, setSelectedSources] = useState<string[]>([
    "arxiv",
    "openalex",
  ]);
  const [limitPerSource, setLimitPerSource] = useState(5);
  const [forceRefresh, setForceRefresh] = useState(false);

  // Données & filtres tableau
  const [items, setItems] = useState<ArticleWithSummary[]>([]);
  const [totalDb, setTotalDb] = useState(0);
  const [totalSummaries, setTotalSummaries] = useState(0);
  const [tableSearch, setTableSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [summaryFilter, setSummaryFilter] = useState<SummaryFilter>("all");

  // UI state
  const [activeTab, setActiveTab] = useState<ActiveTab>("articles");
  const [stage, setStage] = useState<PipelineStage>("idle");
  const [loadingList, setLoadingList] = useState(true);
  const [summarizingId, setSummarizingId] = useState<string | null>(null);
  const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [banner, setBanner] = useState<FeedbackBanner | null>(null);

  // Vérifie la session JWT au chargement
  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    fetchCurrentUser()
      .then((user) => setCurrentUser(user))
      .catch(() => {
        clearStoredToken();
        setCurrentUser(null);
      })
      .finally(() => setCheckingAuth(false));
  }, []);

  const handleLogout = () => {
    clearStoredToken();
    setCurrentUser(null);
    setSelectedArticleId(null);
    setBanner(null);
  };

  const loadState = useCallback(async () => {
    if (!currentUser) return;
    setLoadingList(true);
    try {
      const [cfg, listResp] = await Promise.all([
        fetchConfig(),
        fetchArticles({
          year_from: yearFrom,
          year_to: yearTo,
          type: sourceType,
        }),
      ]);
      setConfig(cfg);
      setApiOnline(true);
      setItems(listResp.items);
      setTotalDb(listResp.total_db);
      setTotalSummaries(listResp.total_summaries);
      fetchMicroservicesStatus()
        .then(setMsStatus)
        .catch(() => setMsStatus(null));
      fetchMlflowRuns()
        .then(setMlflowRuns)
        .catch(() => setMlflowRuns(null));
      fetchThemes()
        .then(setClusteringResult)
        .catch(() => setClusteringResult(null));
      fetchLatestTrends()
        .then(setTrendReport)
        .catch(() => setTrendReport(null));
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        setCurrentUser(null);
        return;
      }
      setApiOnline(false);
      setBanner({
        kind: "error",
        title: "Impossible de joindre le backend FastAPI",
        detail: err instanceof Error ? err.message : undefined,
      });
    } finally {
      setLoadingList(false);
    }
  }, [currentUser, yearFrom, yearTo, sourceType]);

  useEffect(() => {
    if (currentUser) {
      void loadState();
    }
  }, [currentUser, loadState]);

  const toggleSource = (src: string) => {
    setSelectedSources((prev) =>
      prev.includes(src) ? prev.filter((s) => s !== src) : [...prev, src]
    );
  };

  const handleCollect = async (): Promise<string[] | null> => {
    if (!query.trim()) {
      setBanner({ kind: "warning", title: "Saisis un domaine ou sujet de recherche." });
      return null;
    }
    if (selectedSources.length === 0) {
      setBanner({ kind: "warning", title: "Sélectionne au moins une source (arXiv ou OpenAlex)." });
      return null;
    }
    if (yearFrom > yearTo) {
      setBanner({ kind: "warning", title: "L'année de début doit être <= à l'année de fin." });
      return null;
    }

    setBanner(null);
    setStage("collecting");
    try {
      const res = await collectArticles({
        query: query.trim(),
        year_from: yearFrom,
        year_to: yearTo,
        limit_per_source: limitPerSource,
        sources: selectedSources,
      });

      const sourceErrors = Object.entries(res.erreurs_par_source);
      setBanner({
        kind: sourceErrors.length > 0 ? "warning" : "success",
        title: `Collecte terminée : ${res.total_recuperes} récupérés · ${res.total_inseres} nouveaux · ${res.total_doublons} doublons ignorés`,
        detail:
          sourceErrors.length > 0
            ? sourceErrors.map(([s, e]) => `[${s}] ${e}`).join(" | ")
            : undefined,
      });
      await loadState();
      setStage("done");
      return res.articles.map((a) => a.id);
    } catch (err) {
      setStage("idle");
      setBanner({
        kind: "error",
        title: "Erreur lors de la collecte",
        detail: err instanceof Error ? err.message : String(err),
      });
      return null;
    }
  };

  const handleSummarizeBatch = async (articleIds?: string[]) => {
    const targetIds = articleIds ?? filteredItems.map((it) => it.article.id);
    if (targetIds.length === 0) {
      setBanner({ kind: "warning", title: "Aucun article à résumer dans la sélection actuelle." });
      return;
    }

    setBanner(null);
    setStage("summarizing");
    try {
      const res = await summarizeBatch(targetIds, forceRefresh);
      const errEntries = Object.entries(res.erreurs_par_article);
      setBanner({
        kind: errEntries.length > 0 ? "warning" : "success",
        title: `Résumés terminés : ${res.total_generated} générés par LLM · ${res.total_from_cache} servis depuis le cache SQLite`,
        detail:
          errEntries.length > 0
            ? `${errEntries.length} article(s) en erreur : ${errEntries[0][1]}`
            : undefined,
      });
      await loadState();
      setStage("done");
    } catch (err) {
      setStage("idle");
      setBanner({
        kind: "error",
        title: "Échec de la génération des résumés",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const handleRunBoth = async () => {
    const ids = await handleCollect();
    if (ids && ids.length > 0) {
      await handleSummarizeBatch(ids);
    }
  };

  const handleAnalyzeThemes = async (nClusters: number | null) => {
    setBanner(null);
    setStage("clustering");
    try {
      const res = await analyzeThemes(nClusters);
      setClusteringResult(res);
      setStage("done");
      fetchMlflowRuns().then(setMlflowRuns).catch(() => {});
      setBanner({
        kind: "success",
        title: `Clustering terminé : ${res.clusters.length} thème(s) détecté(s) sur ${res.total_articles_clusterises} articles (${res.total_vecteurs_indexes} vecteurs dans ChromaDB).`,
      });
    } catch (err) {
      setStage("idle");
      setBanner({
        kind: "error",
        title: "Erreur lors de l'indexation ChromaDB / Clustering",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const handleAnalyzeTrends = async (domaine: string, question: string) => {
    setBanner(null);
    setAnalyzingTrends(true);
    try {
      const res = await analyzeTrends({ domaine, question, top_k: 8 });
      setTrendReport(res);
      fetchMlflowRuns().then(setMlflowRuns).catch(() => {});
      setBanner({
        kind: "success",
        title: `Rapport RAG généré (${res.predictions.length} prédictions · ${res.citations_verifiees.length} citations vérifiées).`,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        title: "Erreur lors de l'analyse RAG prédictive",
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setAnalyzingTrends(false);
    }
  };

  const handleClearCorpus = async () => {
    setClearing(true);
    setBanner(null);
    try {
      const res = await clearArticles();
      setSelectedArticleId(null);
      setConfirmClear(false);
      setStage("idle");
      await loadState();
      setBanner({
        kind: "success",
        title: `Base réinitialisée : ${res.deleted_articles} article(s) et ${res.deleted_summaries} résumé(s) supprimés.`,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        title: "Impossible de vider le corpus",
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setClearing(false);
    }
  };

  const handleSummarizeSingle = async (articleId: string, refresh: boolean) => {
    setSummarizingId(articleId);
    setBanner(null);
    try {
      const res = await summarizeOne(articleId, refresh);
      setItems((prev) =>
        prev.map((it) =>
          it.article.id === articleId ? { ...it, summary: res.summary } : it
        )
      );
      if (!res.from_cache) {
        await loadState();
      }
      setBanner({
        kind: "success",
        title: res.from_cache
          ? `Résumé récupéré depuis le cache SQLite (${articleId})`
          : `Résumé généré et mis en cache par ${res.summary.llm_model} (${articleId})`,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        title: `Échec du résumé pour ${articleId}`,
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setSummarizingId(null);
    }
  };

  const filteredItems = useMemo(() => {
    return items.filter(({ article, summary }) => {
      if (sourceFilter !== "all" && article.source !== sourceFilter) return false;
      if (summaryFilter === "summarized" && !summary) return false;
      if (summaryFilter === "pending" && summary) return false;
      if (tableSearch.trim()) {
        const needle = tableSearch.trim().toLowerCase();
        const hay = `${article.titre} ${article.abstract} ${article.auteurs.join(" ")} ${article.mots_cles.join(" ")}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
  }, [items, sourceFilter, summaryFilter, tableSearch]);

  const selectedItem = useMemo(
    () => items.find((it) => it.article.id === selectedArticleId) ?? null,
    [items, selectedArticleId]
  );

  const coveragePct = totalDb > 0 ? Math.round((totalSummaries / totalDb) * 100) : 0;
  const isBusy =
    stage === "collecting" || stage === "summarizing" || stage === "clustering";

  if (checkingAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#09090b] text-sm text-zinc-400">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo-400" />
        Vérification de la session...
      </div>
    );
  }

  if (!currentUser) {
    return <AuthGate onAuthenticated={(user) => setCurrentUser(user)} />;
  }

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      {/* Sidebar de contrôle */}
      <SearchControlPanel
        config={config}
        apiOnline={apiOnline}
        query={query}
        yearFrom={yearFrom}
        yearTo={yearTo}
        sourceType={sourceType}
        selectedSources={selectedSources}
        limitPerSource={limitPerSource}
        forceRefresh={forceRefresh}
        isBusy={isBusy}
        onQueryChange={setQuery}
        onYearFromChange={setYearFrom}
        onYearToChange={setYearTo}
        onSourceTypeChange={setSourceType}
        onToggleSource={toggleSource}
        onLimitChange={setLimitPerSource}
        onForceRefreshChange={setForceRefresh}
        onCollect={() => void handleCollect()}
        onSummarizeBatch={() => void handleSummarizeBatch()}
        onRunBoth={() => void handleRunBoth()}
      />

      {/* Zone principale */}
      <main className="flex-1 overflow-y-auto px-5 py-6 sm:px-8">
        <div className="mx-auto max-w-6xl space-y-6">
          {/* En-tête + bouton refresh */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-zinc-50">
                Tableau de bord de veille scientifique
              </h2>
              <p className="mt-0.5 text-sm text-zinc-400">
                Collecte multi-sources dédoublonnée, stockage SQLite et résumés structurés par LLM.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {totalDb > 0 &&
                (confirmClear ? (
                  <div className="flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5">
                    <span className="text-xs font-medium text-rose-200">
                      Tout effacer ?
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleClearCorpus()}
                      disabled={clearing}
                      className="rounded-lg bg-rose-600 px-2.5 py-1 text-xs font-semibold text-white transition hover:bg-rose-500 disabled:opacity-50"
                    >
                      {clearing ? "..." : "Oui"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmClear(false)}
                      className="rounded-lg px-2 py-1 text-xs text-zinc-300 hover:bg-white/[0.08]"
                    >
                      Non
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmClear(true)}
                    disabled={isBusy}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/25 bg-rose-500/[0.07] px-3.5 py-2 text-xs font-medium text-rose-300 transition hover:bg-rose-500/15 disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Réinitialiser (0)
                  </button>
                ))}

              <ThemeToggle />

              <button
                type="button"
                onClick={() => void loadState()}
                disabled={loadingList}
                className="inline-flex items-center gap-2 rounded-xl border border-white/[0.1] bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.07]"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loadingList ? "animate-spin" : ""}`}
                />
                Actualiser
              </button>

              {/* Profil connecté + Déconnexion */}
              <div className="flex items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-1.5">
                <UserIcon className="h-3.5 w-3.5 text-indigo-400" />
                <span className="max-w-[130px] truncate text-xs font-medium text-zinc-200">
                  {currentUser.full_name}
                </span>
                <button
                  type="button"
                  onClick={handleLogout}
                  title="Se déconnecter"
                  className="ml-1 rounded-lg p-1 text-zinc-400 transition hover:bg-rose-500/15 hover:text-rose-300"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* Bannière de retour */}
          {banner && (
            <div
              className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${
                banner.kind === "success"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
                  : banner.kind === "warning"
                    ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
                    : "border-rose-500/30 bg-rose-500/10 text-rose-200"
              }`}
            >
              {banner.kind === "success" ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              ) : (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              )}
              <div className="min-w-0 flex-1">
                <p className="font-medium">{banner.title}</p>
                {banner.detail && (
                  <p className="mt-0.5 text-xs opacity-85">{banner.detail}</p>
                )}
              </div>
              <button
                onClick={() => setBanner(null)}
                className="text-xs opacity-70 hover:opacity-100"
              >
                Fermer
              </button>
            </div>
          )}

          {/* Stepper pipeline */}
          <PipelineStepper
            stage={stage}
            totalArticles={totalDb}
            totalSummaries={totalSummaries}
            totalThemes={clusteringResult?.clusters.length ?? 0}
          />

          {/* KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4">
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>Articles SQLite</span>
                <Database className="h-4 w-4 text-sky-400" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-zinc-50">
                {totalDb}
              </p>
              <p className="mt-1 text-[11px] text-zinc-500">
                Dédoublonnés par DOI / titre
              </p>
            </div>

            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4">
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>Résumés en cache</span>
                <Sparkles className="h-4 w-4 text-indigo-400" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-zinc-50">
                {totalSummaries}
              </p>
              <p className="mt-1 text-[11px] text-zinc-500">
                Jamais recalculés inutilement
              </p>
            </div>

            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4">
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>Couverture LLM</span>
                <FileText className="h-4 w-4 text-emerald-400" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-zinc-50">
                {coveragePct}%
              </p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-400 transition-all duration-500"
                  style={{ width: `${coveragePct}%` }}
                />
              </div>
            </div>

            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4">
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>Sources actives</span>
                <Layers className="h-4 w-4 text-violet-400" />
              </div>
              <p className="mt-2 font-mono text-2xl font-bold text-zinc-50">
                {selectedSources.length}
              </p>
              <p className="mt-1 text-[11px] text-zinc-500">
                {selectedSources.join(", ") || "Aucune"}
              </p>
            </div>
          </div>

          {/* Onglets */}
          <div className="flex flex-wrap items-center gap-2 border-b border-white/[0.08] pb-3">
            {[
              { id: "articles", label: "Articles & Résumés", icon: FileText, count: filteredItems.length },
              { id: "database", label: "Base SQLite", icon: Database, count: totalDb },
              {
                id: "microservices",
                label: "Microservices",
                icon: Network,
                count: msStatus ? msStatus.services.length : null,
              },
              {
                id: "themes",
                label: "Thèmes & ChromaDB",
                icon: Layers,
                count: clusteringResult ? clusteringResult.clusters.length : null,
              },
              {
                id: "trends",
                label: "Tendances & RAG",
                icon: TrendingUp,
                count: trendReport ? trendReport.predictions.length : null,
              },
            ].map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as ActiveTab)}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                    isActive
                      ? "bg-indigo-600/20 text-indigo-200 ring-1 ring-inset ring-indigo-500/40"
                      : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                  {tab.count !== null && (
                    <span className="rounded-md bg-white/[0.08] px-1.5 py-0.5 font-mono text-[10px]">
                      {tab.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Contenu de l'onglet actif */}
          {activeTab === "articles" && (
            <div className="space-y-4">
              {/* Barre de filtres */}
              <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-white/[0.08] bg-[#111114] p-3.5">
                <div className="relative min-w-[220px] flex-1">
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-zinc-500" />
                  <input
                    type="text"
                    value={tableSearch}
                    onChange={(e) => setTableSearch(e.target.value)}
                    placeholder="Filtrer par titre, auteur, mot-clé ou abstract..."
                    className="w-full rounded-xl border border-white/[0.08] bg-white/[0.03] py-2 pl-9 pr-3 text-xs text-zinc-100 placeholder-zinc-500 outline-none focus:border-indigo-500/60"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <Filter className="h-3.5 w-3.5 text-zinc-500" />
                  {[
                    { id: "all", label: "Toutes" },
                    { id: "arxiv", label: "arXiv" },
                    { id: "openalex", label: "OpenAlex" },
                    { id: "semantic_scholar", label: "Semantic S." },
                    { id: "ieee", label: "IEEE" },
                  ].map((src) => (
                    <button
                      key={src.id}
                      onClick={() => setSourceFilter(src.id)}
                      className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                        sourceFilter === src.id
                          ? "bg-white/[0.12] text-zinc-100"
                          : "text-zinc-400 hover:bg-white/[0.05]"
                      }`}
                    >
                      {src.label}
                    </button>
                  ))}
                </div>

                <div className="flex items-center gap-1 rounded-xl border border-white/[0.07] bg-white/[0.02] p-1">
                  {(
                    [
                      ["all", "Tous"],
                      ["summarized", "Résumés"],
                      ["pending", "En attente"],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      onClick={() => setSummaryFilter(key)}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition ${
                        summaryFilter === key
                          ? "bg-indigo-500/20 text-indigo-200"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Liste des articles */}
              {loadingList ? (
                <div className="flex items-center justify-center rounded-2xl border border-white/[0.08] bg-[#111114] py-16 text-sm text-zinc-400">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo-400" />
                  Chargement des articles depuis SQLite...
                </div>
              ) : filteredItems.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#111114] px-6 py-16 text-center">
                  <FileText className="mx-auto mb-3 h-8 w-8 text-zinc-600" />
                  <p className="text-sm font-medium text-zinc-200">
                    Aucun article pour ces critères
                  </p>
                  <p className="mt-1 text-xs text-zinc-500">
                    Lance une collecte depuis la barre latérale pour peupler le corpus scientifique.
                  </p>
                </div>
              ) : (
                <div className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#111114]">
                  <div className="divide-y divide-white/[0.06]">
                    {filteredItems.map(({ article, summary }) => {
                      const isRowSummarizing = summarizingId === article.id;
                      return (
                        <div
                          key={article.id}
                          onClick={() => setSelectedArticleId(article.id)}
                          className="group flex cursor-pointer flex-col gap-3 px-5 py-4 transition hover:bg-white/[0.03] sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 flex-1 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`inline-flex items-center rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                                  article.source === "arxiv"
                                    ? "bg-amber-500/15 text-amber-300"
                                    : article.source === "semantic_scholar"
                                      ? "bg-violet-500/15 text-violet-300"
                                      : article.source === "ieee"
                                        ? "bg-emerald-500/15 text-emerald-300"
                                        : "bg-sky-500/15 text-sky-300"
                                }`}
                              >
                                {article.source === "semantic_scholar"
                                  ? "semantic scholar"
                                  : article.source}
                              </span>
                              <span className="font-mono text-xs text-zinc-400">
                                {article.annee}
                              </span>
                              <span className="text-xs text-zinc-600">·</span>
                              <span className="truncate text-xs text-zinc-400">
                                {article.auteurs.slice(0, 3).join(", ")}
                                {article.auteurs.length > 3 ? " et al." : ""}
                              </span>
                            </div>

                            <h3 className="text-sm font-semibold text-zinc-100 transition group-hover:text-indigo-300">
                              {article.titre}
                            </h3>

                            {summary ? (
                              <p className="line-clamp-2 text-xs leading-relaxed text-zinc-400">
                                <span className="font-medium text-indigo-300">
                                  Contribution :{" "}
                                </span>
                                {summary.contribution_principale}
                              </p>
                            ) : (
                              <p className="line-clamp-1 text-xs text-zinc-500">
                                {article.abstract || "Abstract indisponible."}
                              </p>
                            )}
                          </div>

                          <div
                            className="flex shrink-0 items-center gap-2"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {summary ? (
                              <button
                                type="button"
                                onClick={() => setSelectedArticleId(article.id)}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/20"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Voir résumé
                              </button>
                            ) : (
                              <button
                                type="button"
                                disabled={isRowSummarizing}
                                onClick={() =>
                                  void handleSummarizeSingle(article.id, false)
                                }
                                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/35 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25 disabled:opacity-50"
                              >
                                {isRowSummarizing ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : (
                                  <Sparkles className="h-3.5 w-3.5" />
                                )}
                                Résumer
                              </button>
                            )}

                            {article.url && (
                              <a
                                href={article.url}
                                target="_blank"
                                rel="noreferrer"
                                className="rounded-lg border border-white/[0.08] bg-white/[0.02] p-2 text-zinc-400 transition hover:bg-white/[0.08] hover:text-zinc-100"
                                title="Ouvrir l'article"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === "database" && (
            <div className="space-y-6">
              {/* Table articles */}
              <div className="rounded-2xl border border-white/[0.08] bg-[#111114] overflow-hidden">
                <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
                  <div className="flex items-center gap-2">
                    <Database className="h-4 w-4 text-sky-400" />
                    <h3 className="text-sm font-semibold text-zinc-100">
                      Table <code className="font-mono text-sky-300">articles</code>
                    </h3>
                  </div>
                  <span className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono text-xs text-zinc-300">
                    {items.length} lignes
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.08] bg-white/[0.02] font-mono text-[11px] uppercase text-zinc-400">
                      <tr>
                        <th className="px-4 py-2.5">id</th>
                        <th className="px-4 py-2.5">source</th>
                        <th className="px-4 py-2.5">type</th>
                        <th className="px-4 py-2.5">annee</th>
                        <th className="px-4 py-2.5">titre</th>
                        <th className="px-4 py-2.5">doi</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05] text-zinc-300">
                      {items.map(({ article }) => (
                        <tr
                          key={article.id}
                          onClick={() => setSelectedArticleId(article.id)}
                          className="cursor-pointer transition hover:bg-white/[0.03]"
                        >
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-indigo-300">
                            {article.id}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono">
                            {article.source}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-zinc-400">
                            {article.type}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono">
                            {article.annee}
                          </td>
                          <td className="max-w-md truncate px-4 py-2.5 text-zinc-100">
                            {article.titre}
                          </td>
                          <td className="max-w-[180px] truncate px-4 py-2.5 font-mono text-zinc-500">
                            {article.doi ?? "NULL"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Table article_summaries */}
              <div className="rounded-2xl border border-white/[0.08] bg-[#111114] overflow-hidden">
                <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
                  <div className="flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-indigo-400" />
                    <h3 className="text-sm font-semibold text-zinc-100">
                      Table <code className="font-mono text-indigo-300">article_summaries</code>
                    </h3>
                  </div>
                  <span className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono text-xs text-zinc-300">
                    {items.filter((i) => i.summary !== null).length} lignes
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.08] bg-white/[0.02] font-mono text-[11px] uppercase text-zinc-400">
                      <tr>
                        <th className="px-4 py-2.5">article_id</th>
                        <th className="px-4 py-2.5">llm_provider</th>
                        <th className="px-4 py-2.5">llm_model</th>
                        <th className="px-4 py-2.5">contribution_principale</th>
                        <th className="px-4 py-2.5">mots_cles</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05] text-zinc-300">
                      {items
                        .filter((i) => i.summary !== null)
                        .map(({ article, summary }) => (
                          <tr
                            key={article.id}
                            onClick={() => setSelectedArticleId(article.id)}
                            className="cursor-pointer transition hover:bg-white/[0.03]"
                          >
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-indigo-300">
                              {summary!.article_id}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono">
                              {summary!.llm_provider}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-zinc-400">
                              {summary!.llm_model}
                            </td>
                            <td className="max-w-md truncate px-4 py-2.5 text-zinc-100">
                              {summary!.contribution_principale}
                            </td>
                            <td className="max-w-xs truncate px-4 py-2.5 font-mono text-zinc-400">
                              {summary!.mots_cles.join(", ")}
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {activeTab === "microservices" && (
            <div className="space-y-5">
              {/* Résumé de la topologie */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div className="rounded-xl border border-white/[0.08] bg-[#111114] p-4">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    Passerelle HTTP
                  </p>
                  <p className="mt-1 text-sm font-semibold text-zinc-100">
                    Traefik v3
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Routage, Load Balancing & Rate Limiting
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111114] p-4">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    Découverte DNS
                  </p>
                  <p className="mt-1 text-sm font-semibold text-zinc-100">
                    DNS interne Docker
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    gestion → auth, collecte &amp; analyse par nom
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111114] p-4">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    Client & Résilience
                  </p>
                  <p className="mt-1 text-sm font-semibold text-zinc-100">
                    HTTPX + aiobreaker
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    AsyncClient, timeouts & circuit breaker
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111114] p-4">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    Configuration
                  </p>
                  <p className="mt-1 text-sm font-semibold text-zinc-100">
                    pydantic-settings
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Externalisée par variables d&apos;env (.env)
                  </p>
                </div>
              </div>

              {/* Cartes des microservices */}
              {msStatus ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
                  {msStatus.services.map((svc) => {
                    const isOnline = svc.status === "online";
                    const breakerOpen = svc.circuit_breaker.includes("open");
                    return (
                      <div
                        key={svc.service}
                        className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3"
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <Network className="h-4 w-4 text-indigo-400" />
                            <h3 className="text-sm font-semibold capitalize text-zinc-100">
                              Service {svc.service}
                            </h3>
                          </div>
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                              isOnline
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-rose-500/15 text-rose-300"
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                isOnline ? "bg-emerald-400" : "bg-rose-400"
                              }`}
                            />
                            {isOnline ? "En ligne" : "Hors ligne"}
                          </span>
                        </div>

                        <div className="space-y-1.5 text-xs">
                          <div className="flex justify-between gap-2">
                            <span className="text-zinc-500">Adresse DNS</span>
                            <span className="font-mono text-zinc-300">{svc.url}</span>
                          </div>
                          <div className="flex justify-between gap-2">
                            <span className="text-zinc-500">Instance</span>
                            <span className="font-mono text-indigo-300">
                              {svc.instance ?? "—"}
                            </span>
                          </div>
                          <div className="flex justify-between gap-2">
                            <span className="text-zinc-500">Circuit Breaker</span>
                            <span
                              className={`inline-flex items-center gap-1 font-mono ${
                                breakerOpen
                                  ? "text-rose-300"
                                  : "text-emerald-300"
                              }`}
                            >
                              <ShieldCheck className="h-3.5 w-3.5" />
                              {svc.circuit_breaker} ({svc.fail_counter} échec)
                            </span>
                          </div>
                        </div>

                        {svc.error && (
                          <p className="rounded-lg bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
                            {svc.error}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#111114] p-8 text-center text-sm text-zinc-400">
                  Lance l&apos;architecture microservices (`docker compose up --build` ou les 3 services Python) pour visualiser l&apos;état live des instances et des circuit breakers.
                </div>
              )}

              {/* Section Observabilité Prometheus & Grafana */}
              <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="space-y-0.5">
                    <h3 className="text-sm font-semibold text-zinc-100">
                      Observabilité — Prometheus &amp; Grafana
                    </h3>
                    <p className="font-mono text-[11px] text-zinc-400">
                      Scraping `/metrics` (HTTP, latence p95, cache LLM, Silhouette, citations RAG, circuit breakers)
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <a
                      href="http://localhost:9090"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-amber-500/35 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-200 transition hover:bg-amber-500/25"
                    >
                      Prometheus (:9090)
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                    <a
                      href="http://localhost:3001"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/35 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/25"
                    >
                      Grafana (:3001)
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>
                </div>
              </div>

              {/* Section MLflow Tracking */}
              <div className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#111114]">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] px-5 py-4">
                  <div className="space-y-0.5">
                    <h3 className="text-sm font-semibold text-zinc-100">
                      MLflow Tracking — Expériences Clustering &amp; RAG
                    </h3>
                    <p className="font-mono text-[11px] text-zinc-400">
                      Expérience : {mlflowRuns?.experiment_name ?? "SciPulse-AI-Veille"} ·{" "}
                      {mlflowRuns?.runs.length ?? 0} run(s) enregistré(s)
                    </p>
                  </div>
                  <a
                    href={mlflowRuns?.ui_url || "http://localhost:5000"}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-500/35 bg-indigo-500/15 px-3.5 py-2 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25"
                  >
                    Ouvrir MLflow UI (:5000)
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>

                {!mlflowRuns || mlflowRuns.runs.length === 0 ? (
                  <div className="px-5 py-8 text-center text-xs text-zinc-400">
                    Aucun run MLflow enregistré pour l&apos;instant. Lance un Clustering ou une analyse RAG prédictive pour tracer automatiquement tes métriques et artefacts.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-white/[0.08] bg-white/[0.02] font-mono text-[11px] uppercase text-zinc-400">
                        <tr>
                          <th className="px-4 py-2.5">Run</th>
                          <th className="px-4 py-2.5">Étape</th>
                          <th className="px-4 py-2.5">Métriques clés</th>
                          <th className="px-4 py-2.5">Durée</th>
                          <th className="px-4 py-2.5">Statut</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.05] text-zinc-300">
                        {mlflowRuns.runs.map((run) => (
                          <tr key={run.run_id} className="hover:bg-white/[0.02]">
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-indigo-300">
                              {run.run_name}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5">
                              <span
                                className={`rounded-md px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                                  run.stage === "rag_trends"
                                    ? "bg-emerald-500/15 text-emerald-300"
                                    : "bg-sky-500/15 text-sky-300"
                                }`}
                              >
                                {run.stage}
                              </span>
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[11px] text-zinc-400">
                              {run.stage === "clustering" ? (
                                <>
                                  k={run.metrics.nb_clusters ?? "—"} · articles=
                                  {run.metrics.nb_articles_clusterises ?? "—"}
                                  {run.metrics.silhouette_score !== undefined
                                    ? ` · silhouette=${run.metrics.silhouette_score}`
                                    : ""}
                                </>
                              ) : (
                                <>
                                  prédictions={run.metrics.nb_predictions ?? "—"} · citations=
                                  {run.metrics.citations_verifiees ?? "—"} · fiabilité=
                                  {run.metrics.taux_citations_valides_pct ?? 100}%
                                </>
                              )}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-zinc-400">
                              {run.metrics.duration_seconds !== undefined
                                ? `${run.metrics.duration_seconds}s`
                                : "—"}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-emerald-300">
                              {run.status}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "themes" && (
            <ThemesPanel
              clusteringResult={clusteringResult}
              items={items}
              totalDb={totalDb}
              analyzing={stage === "clustering"}
              onAnalyze={(k) => void handleAnalyzeThemes(k)}
              onSelectArticle={(id) => setSelectedArticleId(id)}
            />
          )}

          {activeTab === "trends" && (
            <TrendsPanel
              report={trendReport}
              defaultDomain={query}
              items={items}
              hasClusters={(clusteringResult?.clusters.length ?? 0) > 0}
              analyzing={analyzingTrends}
              onAnalyze={(dom, q) => void handleAnalyzeTrends(dom, q)}
              onSelectArticle={(id) => setSelectedArticleId(id)}
            />
          )}
        </div>
      </main>

      {/* Tiroir latéral de détail d'un article */}
      <ArticleDetailDrawer
        item={selectedItem}
        summarizingId={summarizingId}
        onClose={() => setSelectedArticleId(null)}
        onSummarize={(id, refresh) => void handleSummarizeSingle(id, refresh)}
      />
    </div>
  );
}
