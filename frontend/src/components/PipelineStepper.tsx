"use client";

import {
  CheckCircle2,
  Database,
  Loader2,
  Radar,
  Sparkles,
  TrendingUp,
} from "lucide-react";

export type PipelineStage =
  | "idle"
  | "collecting"
  | "summarizing"
  | "clustering"
  | "done";

interface PipelineStepperProps {
  stage: PipelineStage;
  totalArticles: number;
  totalSummaries: number;
  totalThemes?: number;
}

export function PipelineStepper({
  stage,
  totalArticles,
  totalSummaries,
  totalThemes = 0,
}: PipelineStepperProps) {
  const steps = [
    {
      id: 1,
      title: "Collecte scientifique",
      subtitle: "Sources académiques",
      icon: Radar,
      status:
        stage === "collecting"
          ? "active"
          : totalArticles > 0 || stage === "summarizing" || stage === "done"
            ? "done"
            : "pending",
    },
    {
      id: 2,
      title: "Indexation & Dédoublonnage",
      subtitle: totalArticles > 0 ? `${totalArticles} articles uniques` : "DOI & titre normalisé",
      icon: Database,
      status:
        stage === "collecting"
          ? "pending"
          : totalArticles > 0
            ? "done"
            : "pending",
    },
    {
      id: 3,
      title: "Résumés structurés",
      subtitle:
        totalSummaries > 0
          ? `${totalSummaries} résumés prêts`
          : "Synthèse en 6 axes",
      icon: Sparkles,
      status:
        stage === "summarizing"
          ? "active"
          : totalSummaries > 0
            ? "done"
            : "pending",
    },
    {
      id: 4,
      title: "Thèmes & Tendances",
      subtitle:
        totalThemes > 0
          ? `${totalThemes} thème(s) détecté(s)`
          : "Regroupement thématique",
      icon: TrendingUp,
      status:
        stage === "clustering"
          ? "active"
          : totalThemes > 0
            ? "done"
            : "pending",
    },
  ] as const;

  return (
    <div className="rounded-2xl border border-white/[0.08] bg-[#111114] p-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map((step) => {
          const Icon = step.icon;
          const isActive = step.status === "active";
          const isDone = step.status === "done";

          return (
            <div
              key={step.id}
              className={`flex items-center gap-3 rounded-xl border px-3.5 py-3 transition-colors ${
                isActive
                  ? "border-indigo-500/50 bg-indigo-500/10"
                  : isDone
                    ? "border-emerald-500/25 bg-emerald-500/[0.05]"
                    : "border-white/[0.06] bg-white/[0.02]"
              }`}
            >
              <div
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${
                  isActive
                    ? "bg-indigo-500/20 text-indigo-300"
                    : isDone
                      ? "bg-emerald-500/15 text-emerald-400"
                      : "bg-white/[0.05] text-zinc-400"
                }`}
              >
                {isActive ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : isDone ? (
                  <CheckCircle2 className="h-4 w-4" />
                ) : (
                  <Icon className="h-4 w-4" />
                )}
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-[11px] font-mono text-zinc-500">
                    0{step.id}
                  </span>
                  <p className="truncate text-xs font-semibold text-zinc-100">
                    {step.title}
                  </p>
                </div>
                <p className="truncate text-[11px] text-zinc-400">
                  {step.subtitle}
                </p>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
