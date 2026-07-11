"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Stat, Bar, PageHeader } from "@/components/ui";

export default function ProgressPage() {
  return (
    <Shell requireRole="student">
      <Progress />
    </Shell>
  );
}

function Progress() {
  const prog = useQuery({ queryKey: ["progress"], queryFn: () => apiGet("/progress") });
  if (prog.isLoading) return <Spinner />;
  const p = prog.data;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader title="Syllabus Progress" subtitle="Coverage and mastery across everything you need for NEET." />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat
          label="Coverage"
          value={`${p.overall_coverage_pct}%`}
          accent="text-brand-700"
          sub={`${p.started_concepts}/${p.total_concepts} concepts started`}
        />
        <Stat label="Mastered" value={p.mastered_concepts} accent="text-emerald-600" sub="≥75% mastery" />
        <Stat label="Avg mastery" value={`${Math.round(p.overall_mastery * 100)}%`} />
        <Stat label="Concepts" value={p.total_concepts} sub="in your syllabus" />
      </div>

      <div className="card">
        <h2 className="mb-4 font-semibold">By subject</h2>
        <div className="space-y-5">
          {p.subjects.map((s: any) => (
            <div key={s.subject}>
              <div className="mb-1 flex items-center justify-between text-sm">
                <span className="font-medium capitalize">{s.subject}</span>
                <span className="text-slate-500">
                  {s.started_concepts}/{s.total_concepts} started · {s.mastered_concepts} mastered
                </span>
              </div>
              <Bar value={s.coverage_pct / 100} />
              <div className="mt-1 flex justify-between text-xs text-slate-400">
                <span>{s.coverage_pct}% coverage</span>
                <span>
                  {Math.round(s.avg_mastery * 100)}% avg mastery · {Math.round(s.avg_retention * 100)}% retention
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
