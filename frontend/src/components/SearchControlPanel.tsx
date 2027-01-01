"use client";

import {
  Cpu,
  Layers,
  Loader2,
  Radar,
  Search,
  Sparkles,
  Zap,
} from "lucide-react";
import type { ConfigStatus } from "@/lib/types";

const QUICK_TOPICS = [
  "LLM agents",
  "Retrieval-Augmented Generation",
  "Multimodal reasoning",
  "AI safety alignment",
];

interface SearchControlPanelProps {
  config: ConfigStatus | null;
  apiOnline: boolean;
  query: string;
  yearFrom: number;
  yearTo: number;
  sourceType: string;
  selectedSources: string[];
  limitPerSource: number;
  forceRefresh: boolean;
  isBusy: boolean;
  onQueryChange: (v: string) => void;
  onYearFromChange: (v: number) => void;
  onYearToChange: (v: number) => void;
  onSourceTypeChange: (v: string) => void;
  onToggleSource: (source: string) => void;
  onLimitChange: (v: number) => void;
  onForceRefreshChange: (v: boolean) => void;
  onCollect: () => void;
  onSummarizeBatch: () => void;
  onRunBoth: () => void;
}

export function SearchControlPanel({
  config,
  apiOnline,
  query,
  yearFrom,
  yearTo,
  sourceType,
  selectedSources,
  limitPerSource,
  forceRefresh,
  isBusy,
  onQueryChange,
  onYearFromChange,
  onYearToChange,
  onSourceTypeChange,
  onToggleSource,
  onLimitChange,
  onForceRefreshChange,
  onCollect,
  onSummarizeBatch,
  onRunBoth,
}: SearchControlPanelProps) {
  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-white/[0.08] bg-[#0d0d11] lg:sticky lg:top-0 lg:h-screen lg:w-80 lg:overflow-y-auto lg:border-b-0 lg:border-r">
      {/* Brand */}
      <div className="border-b border-white/[0.08] px-5 py-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/20">
            <Radar className="h-5 w-5 text-white" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-zinc-50">
              SciPulse AI
            </h1>
            <p className="text-[11px] text-zinc-400">
              Veille Scientifique & Tendances
            </p>
          </div>
        </div>

        {/* Statut API & LLM */}
        <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.025] p-3">
          <div className="flex items-center justify-between text-[11px]">
            <span className="flex items-center gap-1.5 font-medium text-zinc-300">
              <Cpu className="h-3.5 w-3.5 text-indigo-400" />
              Moteur d&apos;analyse
            </span>
            {apiOnline ? (
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                En ligne
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-rose-400">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                Hors ligne
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Formulaire */}
      <div className="space-y-5 px-5 py-5">
        {/* Sujet */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-300">
            Domaine ou sujet de veille
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-zinc-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => onQueryChange(e.target.value)}
              placeholder="Ex. LLM agents, Quantum ML..."
              className="w-full rounded-xl border border-white/[0.1] bg-white/[0.03] py-2 pl-9 pr-3 text-sm text-zinc-100 placeholder-zinc-500 outline-none transition focus:border-indigo-500/70 focus:bg-white/[0.05]"
            />
          </div>
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {QUICK_TOPICS.map((topic) => (
              <button
                key={topic}
                type="button"
                onClick={() => onQueryChange(topic)}
                className="rounded-md border border-white/[0.07] bg-white/[0.02] px-2 py-0.5 text-[11px] text-zinc-400 transition hover:border-indigo-500/40 hover:text-indigo-200"
              >
                {topic}
              </button>
            ))}
          </div>
        </div>

        {/* Plage d'années */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-300">
            Plage d&apos;années
          </label>
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <span className="mb-1 block text-[11px] text-zinc-500">Début</span>
              <input
                type="number"
                min={2000}
                max={2030}
                value={yearFrom}
                onChange={(e) => onYearFromChange(Number(e.target.value))}
                className="w-full rounded-xl border border-white/[0.1] bg-white/[0.03] px-3 py-2 text-sm font-mono text-zinc-100 outline-none focus:border-indigo-500/70"
              />
            </div>
            <div>
              <span className="mb-1 block text-[11px] text-zinc-500">Fin</span>
              <input
                type="number"
                min={2000}
                max={2030}
                value={yearTo}
                onChange={(e) => onYearToChange(Number(e.target.value))}
                className="w-full rounded-xl border border-white/[0.1] bg-white/[0.03] px-3 py-2 text-sm font-mono text-zinc-100 outline-none focus:border-indigo-500/70"
              />
            </div>
          </div>
        </div>

        {/* Type de source */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-300">
            Type de publication
          </label>
          <select
            value={sourceType}
            onChange={(e) => onSourceTypeChange(e.target.value)}
            className="w-full rounded-xl border border-white/[0.1] bg-[#16161b] px-3 py-2 text-sm text-zinc-100 outline-none focus:border-indigo-500/70"
          >
            <option value="all">Tous les types</option>
            <option value="article">Article de revue</option>
            <option value="preprint">Preprint</option>
            <option value="magazine">Magazine</option>
            <option value="documentaire">Documentaire</option>
          </select>
        </div>

        {/* Sources */}
        <div className="space-y-2">
          <label className="flex items-center gap-1.5 text-xs font-medium text-zinc-300">
            <Layers className="h-3.5 w-3.5 text-zinc-400" />
            Sources scientifiques
          </label>
          <div className="grid grid-cols-2 gap-2">
            {[
              { id: "arxiv", label: "arXiv", defaultEnabled: true },
              { id: "openalex", label: "OpenAlex", defaultEnabled: true },
              { id: "semantic_scholar", label: "Semantic S.", defaultEnabled: true },
              { id: "ieee", label: "IEEE Xplore", defaultEnabled: false },
            ].map((src) => {
              const enabled = config
                ? config.available_sources.includes(src.id)
                : src.defaultEnabled;
              const active = enabled && selectedSources.includes(src.id);
              return (
                <button
                  key={src.id}
                  type="button"
                  disabled={!enabled}
                  title={
                    enabled
                      ? `Activer / désactiver ${src.label}`
                      : "Renseignez IEEE_API_KEY dans .env pour activer cette source"
                  }
                  onClick={() => enabled && onToggleSource(src.id)}
                  className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs font-medium transition ${
                    !enabled
                      ? "cursor-not-allowed border-dashed border-white/[0.06] bg-white/[0.01] text-zinc-600"
                      : active
                        ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-200"
                        : "border-white/[0.08] bg-white/[0.02] text-zinc-400 hover:border-white/[0.16]"
                  }`}
                >
                  <span>{src.label}</span>
                  {enabled ? (
                    <span
                      className={`h-2 w-2 rounded-full ${
                        active ? "bg-indigo-400" : "bg-zinc-600"
                      }`}
                    />
                  ) : (
                    <span className="text-[9px] uppercase tracking-wide text-zinc-500">
                      Clé
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Limite par source */}
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-zinc-300">
              Max articles / source
            </span>
            <span className="rounded-md bg-indigo-500/15 px-2 py-0.5 font-mono font-semibold text-indigo-300">
              {limitPerSource}
            </span>
          </div>
          <input
            type="range"
            min={1}
            max={30}
            value={limitPerSource}
            onChange={(e) => onLimitChange(Number(e.target.value))}
            className="w-full accent-indigo-500"
          />
        </div>

        {/* Boutons d'action */}
        <div className="space-y-2.5 pt-1">
          <button
            type="button"
            onClick={onRunBoth}
            disabled={isBusy || !apiOnline}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:from-indigo-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isBusy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Zap className="h-4 w-4" />
            )}
            Collecter + Résumer
          </button>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={onCollect}
              disabled={isBusy || !apiOnline}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.03] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.07] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Radar className="h-3.5 w-3.5 text-sky-400" />
              Collecter
            </button>

            <button
              type="button"
              onClick={onSummarizeBatch}
              disabled={isBusy || !apiOnline}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.03] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/[0.07] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
              Tout résumer
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
