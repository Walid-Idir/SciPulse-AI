"use client";

import { useState, type ReactNode } from "react";
import {
  BarChart3,
  ChevronDown,
  ChevronUp,
  Cpu,
  Database,
  FileText,
  Layers,
  Loader2,
  Search,
  Sparkles,
  Tag,
} from "lucide-react";
import { semanticSearch } from "@/lib/api";
import type {
  Article,
  ArticleWithSummary,
  ClusteringResult,
  SemanticSearchHit,
} from "@/lib/types";

interface ThemesPanelProps {
  clusteringResult: ClusteringResult | null;
  items: ArticleWithSummary[];
  totalDb: number;
  selectedArticleIds: string[];
  analyzing: boolean;
  onAnalyze: (nClusters: number | null) => void;
  onSelectArticle: (articleId: string) => void;
  onClearSelection: () => void;
}

const CLUSTER_ACCENTS = [
  {
    topBar: "from-indigo-500 to-violet-500",
    badge: "bg-indigo-500/15 text-indigo-300 ring-indigo-500/30",
    box: "border-indigo-500/20 bg-indigo-500/[0.05]",
    title: "text-indigo-300",
    bar: "from-indigo-500 to-violet-500",
    cite: "bg-indigo-500/20 text-indigo-200 hover:bg-indigo-500/35 ring-indigo-400/30",
  },
  {
    topBar: "from-sky-500 to-cyan-400",
    badge: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
    box: "border-sky-500/20 bg-sky-500/[0.05]",
    title: "text-sky-300",
    bar: "from-sky-500 to-cyan-400",
    cite: "bg-sky-500/20 text-sky-200 hover:bg-sky-500/35 ring-sky-400/30",
  },
  {
    topBar: "from-emerald-500 to-teal-400",
    badge: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    box: "border-emerald-500/20 bg-emerald-500/[0.05]",
    title: "text-emerald-300",
    bar: "from-emerald-500 to-teal-400",
    cite: "bg-emerald-500/20 text-emerald-200 hover:bg-emerald-500/35 ring-emerald-400/30",
  },
  {
    topBar: "from-amber-500 to-orange-400",
    badge: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
    box: "border-amber-500/20 bg-amber-500/[0.05]",
    title: "text-amber-300",
    bar: "from-amber-500 to-orange-400",
    cite: "bg-amber-500/20 text-amber-200 hover:bg-amber-500/35 ring-amber-400/30",
  },
  {
    topBar: "from-rose-500 to-pink-400",
    badge: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
    box: "border-rose-500/20 bg-rose-500/[0.05]",
    title: "text-rose-300",
    bar: "from-rose-500 to-pink-400",
    cite: "bg-rose-500/20 text-rose-200 hover:bg-rose-500/35 ring-rose-400/30",
  },
];

const BRACKET_REGEX = /\[([^\]]+)\]/g;
const SINGLE_ID_REGEX = /(?:arxiv|openalex|s2|ieee):[^\s,;\]]+/gi;

/**
 * Transforme les citations `[arxiv:...]` ou `[id1, id2]` en badges cliquables
 * affichant le titre complet au survol et ouvrant le tiroir détail au clic.
 */
function renderCitedSynthesis(
  text: string,
  articlesMap: Map<string, Article>,
  citeClass: string,
  onSelectArticle: (id: string) => void
): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  const regex = new RegExp(BRACKET_REGEX.source, "g");

  while ((match = regex.exec(text)) !== null) {
    const foundIds = match[1].match(SINGLE_ID_REGEX);
    if (!foundIds || foundIds.length === 0) {
      continue;
    }
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    foundIds.forEach((rawId, idx) => {
      const cleaned = rawId.trim().replace(/[.,;]+$/, "");
      const art = articlesMap.get(cleaned);
      const shortLabel = cleaned.includes(":")
        ? cleaned.split(":")[1].slice(0, 10)
        : cleaned.slice(0, 10);

      nodes.push(
        <button
          key={`${cleaned}-${match!.index}-${idx}`}
          type="button"
          title={art ? `${art.titre} (${art.annee})` : cleaned}
          onClick={() => onSelectArticle(cleaned)}
          className={`mx-0.5 inline-flex items-center rounded-md px-1.5 py-0.5 font-mono text-[10px] font-medium ring-1 ring-inset transition ${citeClass}`}
        >
          {shortLabel}
        </button>
      );
    });
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

export function ThemesPanel({
  clusteringResult,
  items,
  totalDb,
  selectedArticleIds,
  analyzing,
  onAnalyze,
  onSelectArticle,
  onClearSelection,
}: ThemesPanelProps) {
  const [nClustersOption, setNClustersOption] = useState<string>("auto");
  const [semanticQuery, setSemanticQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [semanticHits, setSemanticHits] = useState<SemanticSearchHit[] | null>(
    null
  );
  const [searchError, setSearchError] = useState<string | null>(null);
  const [expandedClusters, setExpandedClusters] = useState<Record<number, boolean>>({});

  const articlesMap = new Map(items.map((it) => [it.article.id, it.article]));
  const clusters = clusteringResult?.clusters ?? [];
  const totalClustered = clusteringResult?.total_articles_clusterises ?? 0;

  const handleRunClustering = () => {
    const parsed = nClustersOption === "auto" ? null : Number(nClustersOption);
    onAnalyze(parsed);
  };

  const toggleClusterExpand = (clusterId: number) => {
    setExpandedClusters((prev) => ({ ...prev, [clusterId]: !prev[clusterId] }));
  };

  const handleSemanticSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!semanticQuery.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      const res = await semanticSearch(semanticQuery.trim(), 5);
      setSemanticHits(res.results);
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : String(err));
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Barre de contrôle Embeddings + ChromaDB + Clustering */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-white/[0.08] bg-[#111114] p-5">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-indigo-400" />
            <h3 className="text-sm font-semibold text-zinc-100">
              Embeddings, ChromaDB & Clustering thématique
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <Database className="h-3.5 w-3.5 text-sky-400" />
              ChromaDB :{" "}
              <strong className="font-mono text-zinc-200">
                {clusteringResult?.total_vecteurs_indexes ?? 0}
              </strong>{" "}
              vecteurs
            </span>
            <span>·</span>
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-zinc-400">
              <Cpu className="h-3.5 w-3.5 text-violet-400" />
              {clusteringResult?.embedding_model ||
                "paraphrase-multilingual-MiniLM-L12-v2"}
            </span>
          </div>
          {selectedArticleIds.length > 0 && (
            <div className="mt-2 inline-flex flex-wrap items-center gap-2 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-[11px] text-indigo-200">
              <span>
                Périmètre ciblé : <strong>{selectedArticleIds.length}</strong> article(s) sélectionné(s)
              </span>
              <button
                type="button"
                onClick={onClearSelection}
                className="underline decoration-indigo-400/60 underline-offset-2 hover:text-white"
              >
                Utiliser tout le corpus ({totalDb})
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={nClustersOption}
            onChange={(e) => setNClustersOption(e.target.value)}
            disabled={analyzing}
            className="rounded-xl border border-white/[0.1] bg-[#16161b] px-3 py-2 text-xs text-zinc-200 outline-none focus:border-indigo-500/70"
          >
            <option value="auto">Nb de thèmes : Auto (Silhouette)</option>
            <option value="2">2 thèmes</option>
            <option value="3">3 thèmes</option>
            <option value="4">4 thèmes</option>
            <option value="5">5 thèmes</option>
            <option value="6">6 thèmes</option>
          </select>

          <button
            type="button"
            onClick={handleRunClustering}
            disabled={analyzing || totalDb === 0}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:from-indigo-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {analyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {analyzing
              ? "Indexation & Clustering..."
              : "Indexer ChromaDB + Clusteriser"}
          </button>
        </div>
      </div>

      {/* Recherche sémantique dans ChromaDB */}
      {(clusteringResult?.total_vecteurs_indexes ?? 0) > 0 && (
        <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4 space-y-3">
          <form onSubmit={handleSemanticSearch} className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[240px]">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-zinc-500" />
              <input
                type="text"
                value={semanticQuery}
                onChange={(e) => setSemanticQuery(e.target.value)}
                placeholder="Recherche sémantique dans ChromaDB (ex. mémoire agentique, sécurité des agents...)"
                className="w-full rounded-xl border border-white/[0.08] bg-white/[0.03] py-2 pl-9 pr-3 text-xs text-zinc-100 placeholder-zinc-500 outline-none focus:border-indigo-500/60"
              />
            </div>
            <button
              type="submit"
              disabled={searching || !semanticQuery.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-500/35 bg-indigo-500/15 px-3.5 py-2 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25 disabled:opacity-50"
            >
              {searching ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Search className="h-3.5 w-3.5" />
              )}
              Rechercher (Cosinus)
            </button>
          </form>

          {searchError && (
            <p className="text-xs text-rose-300">{searchError}</p>
          )}

          {semanticHits !== null && (
            <div className="space-y-2 pt-1">
              <div className="flex items-center justify-between">
                <p className="text-[11px] font-medium text-zinc-400">
                  Top {semanticHits.length} résultats vectoriels ChromaDB :
                </p>
                <button
                  type="button"
                  onClick={() => setSemanticHits(null)}
                  className="text-[11px] text-zinc-500 hover:text-zinc-300"
                >
                  Fermer
                </button>
              </div>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                {semanticHits.map((hit) => (
                  <button
                    key={hit.article_id}
                    type="button"
                    onClick={() => onSelectArticle(hit.article_id)}
                    className="flex items-start justify-between gap-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-left transition hover:border-indigo-500/40 hover:bg-white/[0.04]"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-xs font-medium text-zinc-100">
                        {hit.metadata.titre || hit.article_id}
                      </p>
                      <p className="mt-0.5 font-mono text-[10px] text-zinc-500">
                        {hit.article_id} · {hit.metadata.annee ?? "—"}
                      </p>
                    </div>
                    <span className="shrink-0 rounded-md bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
                      {Math.round(hit.score * 100)}%
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Liste des clusters thématiques (items-start supprime tout vide vertical) */}
      {clusters.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#111114] px-6 py-16 text-center">
          <Layers className="mx-auto mb-3 h-9 w-9 text-indigo-400/70" />
          <p className="text-sm font-semibold text-zinc-200">
            Aucun thème calculé pour le moment
          </p>
          <p className="mx-auto mt-1.5 max-w-md text-xs text-zinc-400">
            Clique sur « Indexer ChromaDB + Clusteriser » pour calculer les embeddings de tes résumés, regrouper les articles par thème (KMeans) et générer les synthèses fusionnées via le LLM.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
          {clusters.map((cluster, idx) => {
            const accent = CLUSTER_ACCENTS[idx % CLUSTER_ACCENTS.length];
            const yearEntries = Object.entries(cluster.articles_par_annee).sort(
              ([a], [b]) => Number(a) - Number(b)
            );
            const maxYearCount = Math.max(
              1,
              ...yearEntries.map(([, count]) => count)
            );
            const sharePct =
              totalClustered > 0
                ? Math.round((cluster.nb_articles / totalClustered) * 100)
                : 0;

            const isExpanded = !!expandedClusters[cluster.cluster_id];
            const visibleIds = isExpanded
              ? cluster.article_ids
              : cluster.article_ids.slice(0, 4);
            const hiddenCount = cluster.article_ids.length - visibleIds.length;

            return (
              <article
                key={cluster.cluster_id}
                className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#111114] shadow-lg shadow-black/20"
              >
                {/* Bandeau d'accent supérieur */}
                <div className={`h-1 w-full bg-gradient-to-r ${accent.topBar}`} />

                <div className="space-y-4 p-5">
                  {/* En-tête du thème */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center rounded-md px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ring-1 ring-inset ${accent.badge}`}
                        >
                          Thème #{cluster.cluster_id + 1} · {cluster.methode_clustering}
                        </span>
                        <span className="font-mono text-[11px] text-zinc-500">
                          {sharePct}% du corpus
                        </span>
                      </div>
                      <h4 className="text-base font-semibold leading-snug text-zinc-50">
                        {cluster.nom_theme}
                      </h4>
                    </div>
                    <span className="shrink-0 rounded-xl border border-white/[0.1] bg-white/[0.04] px-3 py-1 font-mono text-xs font-semibold text-zinc-100">
                      {cluster.nb_articles} article{cluster.nb_articles > 1 ? "s" : ""}
                    </span>
                  </div>

                  {/* Synthèse fusionnée avec badges de citations cliquables */}
                  <div className={`rounded-xl border p-4 ${accent.box}`}>
                    <div
                      className={`mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider ${accent.title}`}
                    >
                      <span className="inline-flex items-center gap-1.5">
                        <Sparkles className="h-3.5 w-3.5" />
                        Synthèse fusionnée
                      </span>
                      <span className="font-normal normal-case text-[10px] text-zinc-400">
                        Clique sur une citation pour ouvrir l&apos;article
                      </span>
                    </div>
                    <p className="text-[13px] leading-6 text-zinc-200">
                      {renderCitedSynthesis(
                        cluster.synthese,
                        articlesMap,
                        accent.cite,
                        onSelectArticle
                      )}
                    </p>
                  </div>

                  {/* Répartition annuelle compacte */}
                  {yearEntries.length > 0 && (
                    <div className="rounded-xl border border-white/[0.06] bg-white/[0.015] p-3.5 space-y-2">
                      <div className="flex items-center justify-between text-[11px] font-medium text-zinc-400">
                        <span className="inline-flex items-center gap-1.5">
                          <BarChart3 className="h-3.5 w-3.5 text-sky-400" />
                          Évolution par année
                        </span>
                        <span className="font-mono text-[10px] text-zinc-500">
                          {yearEntries[0][0]}
                          {yearEntries.length > 1
                            ? ` → ${yearEntries[yearEntries.length - 1][0]}`
                            : ""}
                        </span>
                      </div>
                      <div className="space-y-1.5">
                        {yearEntries.map(([year, count]) => (
                          <div key={year} className="flex items-center gap-3 text-xs">
                            <span className="w-10 font-mono text-zinc-400">
                              {year}
                            </span>
                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                              <div
                                className={`h-full rounded-full bg-gradient-to-r ${accent.bar}`}
                                style={{
                                  width: `${Math.max(10, Math.round((count / maxYearCount) * 100))}%`,
                                }}
                              />
                            </div>
                            <span className="w-6 text-right font-mono font-semibold text-zinc-200">
                              {count}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Mots-clés */}
                  {cluster.mots_cles.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Tag className="h-3.5 w-3.5 text-zinc-500" />
                      {cluster.mots_cles.map((kw) => (
                        <span
                          key={kw}
                          className="rounded-full border border-white/[0.07] bg-white/[0.03] px-2.5 py-0.5 text-[11px] text-zinc-300"
                        >
                          {kw}
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Articles membres (4 visibles + déplier/replier) */}
                  <div className="border-t border-white/[0.07] pt-3.5 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <p className="text-[11px] font-medium text-zinc-400">
                        Sources du thème ({cluster.article_ids.length})
                      </p>
                      {cluster.article_ids.length > 4 && (
                        <button
                          type="button"
                          onClick={() => toggleClusterExpand(cluster.cluster_id)}
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-300 hover:text-indigo-200"
                        >
                          {isExpanded ? (
                            <>
                              Réduire
                              <ChevronUp className="h-3.5 w-3.5" />
                            </>
                          ) : (
                            <>
                              Voir +{hiddenCount} autre{hiddenCount > 1 ? "s" : ""}
                              <ChevronDown className="h-3.5 w-3.5" />
                            </>
                          )}
                        </button>
                      )}
                    </div>

                    <div className="space-y-1">
                      {visibleIds.map((artId) => {
                        const art = articlesMap.get(artId);
                        return (
                          <button
                            key={artId}
                            type="button"
                            onClick={() => onSelectArticle(artId)}
                            className="group flex w-full items-center gap-2.5 rounded-lg border border-transparent px-2.5 py-1.5 text-left text-xs text-zinc-300 transition hover:border-white/[0.08] hover:bg-white/[0.04] hover:text-zinc-100"
                          >
                            <FileText className="h-3.5 w-3.5 shrink-0 text-zinc-500 group-hover:text-indigo-400" />
                            <span className="shrink-0 rounded bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                              {art?.annee ?? "—"}
                            </span>
                            <span className="min-w-0 flex-1 truncate">
                              {art ? art.titre : artId}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
