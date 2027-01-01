"use client";

import {
  AlertTriangle,
  Award,
  BookOpen,
  Calendar,
  ExternalLink,
  FlaskConical,
  Hash,
  Loader2,
  RefreshCw,
  Sparkles,
  Target,
  Users,
  X,
} from "lucide-react";
import type { ArticleWithSummary } from "@/lib/types";

interface ArticleDetailDrawerProps {
  item: ArticleWithSummary | null;
  summarizingId: string | null;
  onClose: () => void;
  onSummarize: (articleId: string, forceRefresh: boolean) => void;
}

export function ArticleDetailDrawer({
  item,
  summarizingId,
  onClose,
  onSummarize,
}: ArticleDetailDrawerProps) {
  if (!item) return null;

  const { article, summary } = item;
  const isBusy = summarizingId === article.id;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm">
      <div
        className="fixed inset-0"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-white/[0.1] bg-[#0e0e12] shadow-2xl">
        {/* En-tête */}
        <div className="flex items-start justify-between gap-4 border-b border-white/[0.08] px-6 py-5">
          <div className="min-w-0 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium uppercase tracking-wider ${
                  article.source === "arxiv"
                    ? "bg-amber-500/15 text-amber-300 ring-1 ring-inset ring-amber-500/25"
                    : article.source === "semantic_scholar"
                      ? "bg-violet-500/15 text-violet-300 ring-1 ring-inset ring-violet-500/25"
                      : article.source === "ieee"
                        ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-inset ring-emerald-500/25"
                        : "bg-sky-500/15 text-sky-300 ring-1 ring-inset ring-sky-500/25"
                }`}
              >
                {article.source === "semantic_scholar"
                  ? "semantic scholar"
                  : article.source}
              </span>
              <span className="inline-flex items-center gap-1 rounded-md bg-white/[0.05] px-2 py-0.5 text-[11px] font-mono text-zinc-300">
                <Calendar className="h-3 w-3 text-zinc-400" />
                {article.annee}
              </span>
              <span className="rounded-md bg-white/[0.05] px-2 py-0.5 text-[11px] font-mono text-zinc-400">
                {article.id}
              </span>
            </div>
            <h2 className="text-lg font-semibold leading-snug text-zinc-50">
              {article.titre}
            </h2>
          </div>

          <button
            onClick={onClose}
            className="rounded-lg border border-white/[0.08] bg-white/[0.03] p-2 text-zinc-400 transition hover:bg-white/[0.08] hover:text-zinc-100"
            aria-label="Fermer le panneau"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Contenu scrollable */}
        <div className="flex-1 space-y-6 overflow-y-auto px-6 py-6">
          {/* Métadonnées */}
          <div className="space-y-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
            <div className="flex items-start gap-2.5 text-sm text-zinc-300">
              <Users className="mt-0.5 h-4 w-4 shrink-0 text-zinc-500" />
              <span>
                {article.auteurs.length > 0
                  ? article.auteurs.join(", ")
                  : "Auteurs non précisés"}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
              {article.doi && (
                <span className="inline-flex items-center gap-1.5 rounded-md bg-white/[0.04] px-2.5 py-1 font-mono text-zinc-300">
                  <Hash className="h-3 w-3 text-zinc-500" />
                  DOI: {article.doi}
                </span>
              )}
              {article.url && (
                <a
                  href={article.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-md bg-indigo-500/15 px-2.5 py-1 font-medium text-indigo-300 transition hover:bg-indigo-500/25"
                >
                  Ouvrir la source
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          </div>

          {/* Section Résumé structuré LLM */}
          <section className="space-y-4">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-400" />
                <h3 className="text-sm font-semibold text-zinc-100">
                  Résumé structuré par LLM
                </h3>
              </div>

              {summary ? (
                <button
                  onClick={() => onSummarize(article.id, true)}
                  disabled={isBusy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.08] disabled:opacity-50"
                >
                  {isBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="h-3.5 w-3.5" />
                  )}
                  Régénérer
                </button>
              ) : (
                <button
                  onClick={() => onSummarize(article.id, false)}
                  disabled={isBusy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
                >
                  {isBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  Générer avec le LLM
                </button>
              )}
            </div>

            {summary ? (
              <div className="space-y-3">
                {/* Contribution principale */}
                <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/[0.08] p-4">
                  <div className="mb-1.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-300">
                    <Award className="h-3.5 w-3.5" />
                    Contribution principale
                  </div>
                  <p className="text-sm leading-relaxed text-zinc-100">
                    {summary.contribution_principale}
                  </p>
                </div>

                {/* Grille 2x2 */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      <Target className="h-3.5 w-3.5 text-rose-400" />
                      Problème
                    </div>
                    <p className="text-sm leading-relaxed text-zinc-300">
                      {summary.probleme}
                    </p>
                  </div>

                  <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      <FlaskConical className="h-3.5 w-3.5 text-sky-400" />
                      Méthode
                    </div>
                    <p className="text-sm leading-relaxed text-zinc-300">
                      {summary.methode}
                    </p>
                  </div>

                  <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      <Award className="h-3.5 w-3.5 text-emerald-400" />
                      Résultats
                    </div>
                    <p className="text-sm leading-relaxed text-zinc-300">
                      {summary.resultats}
                    </p>
                  </div>

                  <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                      Limites
                    </div>
                    <p className="text-sm leading-relaxed text-zinc-300">
                      {summary.limites}
                    </p>
                  </div>
                </div>

                {/* Mots-clés LLM + modèle */}
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/[0.06] bg-white/[0.015] px-4 py-3">
                  <div className="flex flex-wrap gap-1.5">
                    {summary.mots_cles.map((kw) => (
                      <span
                        key={kw}
                        className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 text-xs font-medium text-indigo-200"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                  <span className="text-[11px] font-mono text-zinc-500">
                    {summary.llm_provider}/{summary.llm_model} · cache SQLite
                  </span>
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-white/[0.12] bg-white/[0.015] px-5 py-8 text-center">
                <Sparkles className="mx-auto mb-2.5 h-6 w-6 text-zinc-500" />
                <p className="text-sm font-medium text-zinc-300">
                  Aucun résumé généré pour cet article
                </p>
                <p className="mt-1 text-xs text-zinc-500">
                  Clique sur « Générer avec le LLM » pour extraire le JSON structuré et le mettre en cache dans SQLite.
                </p>
              </div>
            )}
          </section>

          {/* Abstract original */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-zinc-400" />
              <h3 className="text-sm font-semibold text-zinc-100">
                Abstract original
              </h3>
            </div>
            <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4 text-sm leading-relaxed text-zinc-300">
              {article.abstract || "Abstract indisponible pour cette publication."}
            </div>

            {article.mots_cles.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {article.mots_cles.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-md border border-white/[0.08] bg-white/[0.03] px-2 py-0.5 text-[11px] font-mono text-zinc-400"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            )}
          </section>
        </div>
      </aside>
    </div>
  );
}
