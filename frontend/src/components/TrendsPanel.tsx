"use client";

import { useState, type ReactNode } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  Download,
  ExternalLink,
  FileDown,
  Loader2,
  Minus,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { downloadTrendsPdf } from "@/lib/api";
import type {
  Article,
  ArticleWithSummary,
  ThemeTrendStats,
  TrendReport,
} from "@/lib/types";

interface TrendsPanelProps {
  report: TrendReport | null;
  defaultDomain: string;
  items: ArticleWithSummary[];
  totalDb: number;
  selectedArticleIds: string[];
  hasClusters: boolean;
  analyzing: boolean;
  onAnalyze: (domaine: string, question: string) => void;
  onSelectArticle: (articleId: string) => void;
  onClearSelection: () => void;
}

const LINE_COLORS = ["#818cf8", "#38bdf8", "#34d399", "#fbbf24", "#fb7185", "#c084fc"];
const BRACKET_REGEX = /\[([^\]]+)\]/g;
const SINGLE_ID_REGEX = /(?:arxiv|openalex|s2|ieee):[^\s,;\]]+/gi;

function renderCitedText(
  text: string,
  articlesMap: Map<string, Article>,
  onSelectArticle: (id: string) => void
): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  const regex = new RegExp(BRACKET_REGEX.source, "g");

  while ((match = regex.exec(text)) !== null) {
    const inner = match[1];
    const foundIds = inner.match(SINGLE_ID_REGEX);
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
          className="mx-0.5 inline-flex items-center rounded-md bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] font-medium text-emerald-200 ring-1 ring-inset ring-emerald-400/30 transition hover:bg-emerald-500/35"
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

function downloadMarkdown(report: TrendReport) {
  const blob = new Blob([report.rapport_markdown], {
    type: "text/markdown;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `rapport-tendances-${report.domaine.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md`;
  link.click();
  URL.revokeObjectURL(url);
}

function EvolutionLineChart({
  years,
  themes,
}: {
  years: number[];
  themes: ThemeTrendStats[];
}) {
  if (years.length === 0 || themes.length === 0) return null;

  const width = 620;
  const height = 220;
  const padL = 36;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;

  const maxVal = Math.max(
    1,
    ...themes.flatMap((t) =>
      years.map((y) => Number(t.articles_par_annee[String(y)] ?? 0))
    )
  );

  const xFor = (idx: number) =>
    years.length === 1
      ? padL + innerW / 2
      : padL + (idx / (years.length - 1)) * innerW;

  const yFor = (val: number) => padT + innerH - (val / maxVal) * innerH;

  const yTicks = Array.from(new Set([0, Math.ceil(maxVal / 2), maxVal]));

  return (
    <div className="space-y-3">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full overflow-visible"
        role="img"
        aria-label="Évolution du nombre d'articles par thème et par année"
      >
        {/* Lignes de grille horizontales */}
        {yTicks.map((tick) => {
          const y = yFor(tick);
          return (
            <g key={tick}>
              <line
                x1={padL}
                x2={width - padR}
                y1={y}
                y2={y}
                stroke="rgba(255,255,255,0.08)"
                strokeDasharray="4 4"
                className="chart-grid-line"
              />
              <text
                x={padL - 8}
                y={y + 4}
                textAnchor="end"
                className="fill-zinc-500 font-mono text-[10px]"
              >
                {tick}
              </text>
            </g>
          );
        })}

        {/* Axe X (années) */}
        {years.map((year, idx) => (
          <text
            key={year}
            x={xFor(idx)}
            y={height - 10}
            textAnchor="middle"
            className="fill-zinc-400 font-mono text-[11px]"
          >
            {year}
          </text>
        ))}

        {/* Courbes par thème */}
        {themes.map((theme, tIdx) => {
          const color = LINE_COLORS[tIdx % LINE_COLORS.length];
          const points = years.map((y, idx) => ({
            x: xFor(idx),
            y: yFor(Number(theme.articles_par_annee[String(y)] ?? 0)),
            val: Number(theme.articles_par_annee[String(y)] ?? 0),
            year: y,
          }));
          const pathD = points
            .map((pt, i) => `${i === 0 ? "M" : "L"} ${pt.x} ${pt.y}`)
            .join(" ");

          return (
            <g key={theme.cluster_id}>
              {points.length > 1 && (
                <path
                  d={pathD}
                  fill="none"
                  stroke={color}
                  strokeWidth={2.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )}
              {points.map((pt) => (
                <g key={pt.year}>
                  <circle
                    cx={pt.x}
                    cy={pt.y}
                    r={4.5}
                    fill={color}
                    stroke="#111114"
                    strokeWidth={2}
                    className="chart-dot-ring"
                  >
                    <title>
                      {theme.nom_theme} ({pt.year}) : {pt.val} article(s)
                    </title>
                  </circle>
                </g>
              ))}
            </g>
          );
        })}
      </svg>

      {/* Légende */}
      <div className="flex flex-wrap gap-3 pt-1">
        {themes.map((theme, idx) => (
          <div key={theme.cluster_id} className="flex items-center gap-1.5 text-xs text-zinc-300">
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-full"
              style={{ backgroundColor: LINE_COLORS[idx % LINE_COLORS.length] }}
            />
            <span className="max-w-[220px] truncate">{theme.nom_theme}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function TrendsPanel({
  report,
  defaultDomain,
  items,
  totalDb,
  selectedArticleIds,
  hasClusters,
  analyzing,
  onAnalyze,
  onSelectArticle,
  onClearSelection,
}: TrendsPanelProps) {
  const [question, setQuestion] = useState(
    "Vers quoi tend le domaine dans les 1 à 3 prochaines années ?"
  );
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  const articlesMap = new Map(items.map((it) => [it.article.id, it.article]));

  const handleDownloadPdf = async (currentReport: TrendReport) => {
    setDownloadingPdf(true);
    try {
      const slug = currentReport.domaine.toLowerCase().replace(/[^a-z0-9]+/g, "-");
      await downloadTrendsPdf(`rapport-tendances-${slug}.pdf`);
    } finally {
      setDownloadingPdf(false);
    }
  };

  const confidenceStyle = (level: string) => {
    const low = level.toLowerCase();
    if (low === "eleve" || low === "élevé") {
      return "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30";
    }
    if (low === "faible") {
      return "bg-amber-500/15 text-amber-300 ring-amber-500/30";
    }
    return "bg-sky-500/15 text-sky-300 ring-sky-500/30";
  };

  return (
    <div className="space-y-6">
      {/* Barre de lancement RAG + Export */}
      <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-zinc-100">
                Analyse quantitative & Prédictions RAG sourcées (1–3 ans)
              </h3>
            </div>
            <p className="text-xs text-zinc-400">
              Combine statistiques de croissance, synthèses de clusters et passages ChromaDB avec vérification anti-hallucination des citations <code className="font-mono text-emerald-300">[id]</code>.
            </p>
          </div>

          {report && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => downloadMarkdown(report)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.08]"
              >
                <Download className="h-3.5 w-3.5 text-sky-400" />
                Export Markdown
              </button>
              <button
                type="button"
                disabled={downloadingPdf}
                onClick={() => void handleDownloadPdf(report)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.08] disabled:opacity-50"
              >
                {downloadingPdf ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-rose-400" />
                ) : (
                  <FileDown className="h-3.5 w-3.5 text-rose-400" />
                )}
                Export PDF
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3.5 py-2 text-xs">
          {selectedArticleIds.length > 0 ? (
            <>
              <span className="text-indigo-200">
                Sélection ciblée :{" "}
                <strong className="font-semibold">
                  {selectedArticleIds.length} article(s)
                </strong>{" "}
                choisi(s) sur {totalDb}
              </span>
              <button
                type="button"
                onClick={onClearSelection}
                className="text-[11px] font-medium text-zinc-400 underline underline-offset-2 transition hover:text-zinc-100"
              >
                Tout inclure ({totalDb})
              </button>
            </>
          ) : (
            <span className="text-zinc-400">
              Périmètre actuel : <strong className="text-zinc-200">tout le corpus ({totalDb} articles)</strong> — cochez des articles dans <em>Articles &amp; Résumés</em> pour cibler votre analyse.
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-2.5">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Pose une question de prospective sur le corpus..."
            className="min-w-[260px] flex-1 rounded-xl border border-white/[0.1] bg-white/[0.03] px-3.5 py-2 text-xs text-zinc-100 placeholder-zinc-500 outline-none focus:border-emerald-500/60"
          />
          <button
            type="button"
            disabled={analyzing || (!hasClusters && selectedArticleIds.length === 0)}
            onClick={() => onAnalyze(defaultDomain || "Veille scientifique", question)}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-emerald-600/20 transition hover:from-emerald-500 hover:to-teal-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {analyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {analyzing
              ? "Analyse RAG en cours..."
              : selectedArticleIds.length > 0
                ? `Prédire sur ${selectedArticleIds.length} article(s)`
                : "Prédire les tendances (RAG)"}
          </button>
        </div>

        {!hasClusters && selectedArticleIds.length === 0 && (
          <p className="text-xs text-amber-300/90">
            Lance d&apos;abord le clustering dans l&apos;onglet <strong>Thèmes &amp; ChromaDB</strong> (ou sélectionne des articles) pour activer l&apos;analyse de tendances.
          </p>
        )}
      </div>

      {!report ? (
        <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#111114] px-6 py-16 text-center">
          <TrendingUp className="mx-auto mb-3 h-9 w-9 text-emerald-400/70" />
          <p className="text-sm font-semibold text-zinc-200">
            Aucun rapport prédictif généré
          </p>
          <p className="mx-auto mt-1.5 max-w-md text-xs text-zinc-400">
            Clique sur « Prédire les tendances (RAG) » pour calculer les taux de croissance par thème et générer les prédictions argumentées à 1–3 ans avec citations vérifiées.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Graphiques quantitatifs */}
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            {/* Courbe d'évolution annuelle */}
            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <BarChart3 className="h-4 w-4 text-indigo-400" />
                  <h4 className="text-sm font-semibold text-zinc-100">
                    Évolution des thèmes par année
                  </h4>
                </div>
                <span className="font-mono text-[11px] text-zinc-500">
                  {report.stats_quantitatives.total_articles} publications
                </span>
              </div>
              <EvolutionLineChart
                years={report.stats_quantitatives.annees}
                themes={report.stats_quantitatives.themes}
              />
            </div>

            {/* Dynamique & taux de croissance */}
            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-zinc-100">
                  Taux de croissance &amp; Dynamique
                </h4>
                <span className="text-[11px] text-zinc-500">
                  Début → Fin de période
                </span>
              </div>

              <div className="space-y-2.5">
                {report.stats_quantitatives.themes.map((t) => {
                  const isEmergent = t.statut === "emergent";
                  const isDeclin = t.statut === "declin";
                  return (
                    <div
                      key={t.cluster_id}
                      className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-medium text-zinc-100">
                          {t.nom_theme}
                        </span>
                        <div className="flex shrink-0 items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-zinc-200">
                            {t.taux_croissance_pct >= 0 ? "+" : ""}
                            {t.taux_croissance_pct}%
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                              isEmergent
                                ? "bg-emerald-500/15 text-emerald-300"
                                : isDeclin
                                  ? "bg-rose-500/15 text-rose-300"
                                  : "bg-zinc-500/15 text-zinc-300"
                            }`}
                          >
                            {isEmergent ? (
                              <ArrowUpRight className="h-3 w-3" />
                            ) : isDeclin ? (
                              <ArrowDownRight className="h-3 w-3" />
                            ) : (
                              <Minus className="h-3 w-3" />
                            )}
                            {t.statut}
                          </span>
                        </div>
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-zinc-400">
                        <span>
                          {t.nb_articles_total} articles ({t.part_corpus_pct}% du corpus)
                        </span>
                        <span className="font-mono text-[10px] text-zinc-500">
                          {Object.entries(t.articles_par_annee)
                            .map(([y, c]) => `${y}:${c}`)
                            .join(" · ")}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Synthèse exécutive + badge anti-hallucination */}
          <div className="rounded-2xl border border-emerald-500/25 bg-emerald-500/[0.05] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-emerald-400" />
                <h4 className="text-sm font-semibold text-emerald-200">
                  Synthèse exécutive (RAG)
                </h4>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ring-1 ring-inset ${confidenceStyle(
                    report.niveau_confiance_global
                  )}`}
                >
                  Confiance : {report.niveau_confiance_global}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-inset ring-emerald-500/30">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {report.citations_verifiees.length} sources vérifiées
                </span>
              </div>
            </div>

            <p className="text-[13px] leading-6 text-zinc-100">
              {renderCitedText(report.synthese_executive, articlesMap, onSelectArticle)}
            </p>
            {report.justification_confiance && (
              <p className="text-xs italic text-zinc-400">
                {report.justification_confiance}
              </p>
            )}
          </div>

          {/* Tendances actuelles */}
          {report.tendances_actuelles.length > 0 && (
            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3">
              <h4 className="text-sm font-semibold text-zinc-100">
                Tendances actuelles observées dans le corpus
              </h4>
              <ul className="space-y-2">
                {report.tendances_actuelles.map((trend, i) => (
                  <li
                    key={i}
                    className="flex items-start gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5 text-[13px] leading-relaxed text-zinc-200"
                  >
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                    <span>
                      {renderCitedText(trend, articlesMap, onSelectArticle)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Prédictions à 1-3 ans */}
          <div className="space-y-3">
            <h4 className="text-sm font-semibold text-zinc-100">
              Prédictions argumentées à horizon 1–3 ans
            </h4>
            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              {report.predictions.map((pred, idx) => (
                <div
                  key={idx}
                  className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <h5 className="text-sm font-semibold text-zinc-50">
                      {idx + 1}. {pred.titre}
                    </h5>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ring-1 ring-inset ${confidenceStyle(
                        pred.niveau_confiance
                      )}`}
                    >
                      {pred.niveau_confiance}
                    </span>
                  </div>

                  <p className="text-[13px] leading-6 text-zinc-300">
                    {renderCitedText(pred.description, articlesMap, onSelectArticle)}
                  </p>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-2.5 text-[11px]">
                    <span className="font-mono text-zinc-500">
                      Horizon : {pred.horizon}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {pred.sources.map((src) => (
                        <button
                          key={src}
                          type="button"
                          onClick={() => onSelectArticle(src)}
                          className="rounded-md bg-white/[0.05] px-2 py-0.5 font-mono text-[10px] text-indigo-300 transition hover:bg-indigo-500/20"
                        >
                          [{src}]
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Bibliographie vérifiée */}
          {report.citations_verifiees.length > 0 && (
            <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-5 space-y-3">
              <div className="flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-sky-400" />
                <h4 className="text-sm font-semibold text-zinc-100">
                  Bibliographie des sources citées ({report.citations_verifiees.length})
                </h4>
              </div>
              <div className="divide-y divide-white/[0.05]">
                {report.citations_verifiees.map((cid) => {
                  const art = articlesMap.get(cid);
                  return (
                    <div
                      key={cid}
                      className="flex items-center justify-between gap-3 py-2 text-xs"
                    >
                      <button
                        type="button"
                        onClick={() => onSelectArticle(cid)}
                        className="flex min-w-0 flex-1 items-center gap-2.5 text-left text-zinc-300 hover:text-indigo-200"
                      >
                        <span className="shrink-0 font-mono text-[10px] text-emerald-300">
                          [{cid}]
                        </span>
                        <span className="shrink-0 font-mono text-[10px] text-zinc-500">
                          {art?.annee ?? "—"}
                        </span>
                        <span className="truncate">
                          {art ? art.titre : cid}
                        </span>
                      </button>
                      {art?.url && (
                        <a
                          href={art.url}
                          target="_blank"
                          rel="noreferrer"
                          className="shrink-0 text-zinc-500 hover:text-zinc-200"
                          title="Ouvrir la publication"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
