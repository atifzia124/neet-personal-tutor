"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Stat, Bar, Badge, PageHeader } from "@/components/ui";

export default function AnalyticsPage() {
  return (
    <Shell requireRole="student">
      <Analytics />
    </Shell>
  );
}

function Analytics() {
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => apiGet("/analytics/dashboard") });
  const weekly = useQuery({ queryKey: ["weekly"], queryFn: () => apiGet("/analytics/weekly") });
  if (dash.isLoading) return <Spinner />;
  const d = dash.data;
  const w = weekly.data;
  const pred = d.prediction;
  const max = pred.max_score ?? 720;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader title="Analytics" subtitle="Where you stand, what's improving, and what to fix next." />

      {/* ---- prediction ---- */}
      <div className="card bg-gradient-to-br from-white to-brand-50/50">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Predicted NEET score</h2>
          <Badge tone="brand">{pred.model_version}</Badge>
        </div>
        <div className="my-3 flex items-end gap-3">
          <span className="text-6xl font-bold tracking-tight text-brand-700">{pred.predicted_score}</span>
          <span className="pb-2 text-slate-400">/ {max}</span>
          {pred.target_score && <span className="pb-2 text-sm text-slate-500">target {pred.target_score}</span>}
        </div>
        <div className="relative h-3 w-full rounded-full bg-slate-100">
          <div
            className="absolute h-3 rounded-full bg-brand-200"
            style={{
              left: `${(pred.confidence_low / max) * 100}%`,
              width: `${((pred.confidence_high - pred.confidence_low) / max) * 100}%`,
            }}
          />
          <div className="absolute h-3 w-1.5 rounded-full bg-brand-700" style={{ left: `${(pred.predicted_score / max) * 100}%` }} />
          {pred.target_score && (
            <div
              className="absolute -top-1 h-5 w-0.5 bg-emerald-500"
              style={{ left: `${(pred.target_score / max) * 100}%` }}
              title={`target ${pred.target_score}`}
            />
          )}
        </div>
        <p className="mt-2 text-xs text-slate-500">
          Confidence band {pred.confidence_low}–{pred.confidence_high}. {pred.disclaimer}
        </p>
      </div>

      {/* ---- weekly report card ---- */}
      {w && (
        <div className="card">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-semibold">Weekly report card</h2>
            <Badge tone={w.totals.active_days >= 5 ? "green" : w.totals.active_days >= 3 ? "amber" : "red"}>
              {w.totals.active_days}/7 active days
            </Badge>
          </div>
          <div className="grid gap-6 md:grid-cols-[1fr_auto]">
            <div className="flex h-32 items-end gap-2">
              {w.days.map((day: any, i: number) => {
                const maxQ = Math.max(w.daily_goal.target_questions, ...w.days.map((x: any) => x.questions), 1);
                const isToday = i === w.days.length - 1;
                return (
                  <div key={day.date} className="flex flex-1 flex-col items-center gap-1">
                    <span className="text-[10px] text-slate-400">{day.questions || ""}</span>
                    <div className="flex h-20 w-full items-end justify-center">
                      <div
                        className={`w-full max-w-[30px] rounded-md ${
                          day.questions >= w.daily_goal.target_questions
                            ? "bg-emerald-400"
                            : day.questions > 0
                              ? "bg-brand-400"
                              : "bg-slate-100"
                        } ${isToday ? "ring-2 ring-brand-200" : ""}`}
                        style={{ height: `${Math.max((day.questions / maxQ) * 100, 6)}%` }}
                        title={`${day.questions} questions · ${day.minutes} min`}
                      />
                    </div>
                    <span className={`text-[10px] ${isToday ? "font-bold text-brand-600" : "text-slate-400"}`}>{day.weekday}</span>
                  </div>
                );
              })}
            </div>
            <div className="grid min-w-[180px] content-start gap-2 text-sm">
              <ReportRow label="Questions" value={w.totals.questions} delta={w.delta.questions} />
              <ReportRow
                label="Accuracy"
                value={w.totals.accuracy != null ? `${Math.round(w.totals.accuracy * 100)}%` : "—"}
                delta={w.delta.accuracy != null ? Math.round(w.delta.accuracy * 100) : undefined}
                suffix="pp"
              />
              <ReportRow label="Study minutes" value={w.totals.minutes} />
              <ReportRow label="Mocks taken" value={w.mocks_taken} />
              {w.best_day && (
                <div className="mt-1 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-500">
                  Best day: <b className="text-slate-700">{w.best_day.weekday}</b> — {w.best_day.questions} questions
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ---- stats ---- */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Questions" value={d.overall.questions_attempted} />
        <Stat label="Accuracy" value={d.overall.accuracy != null ? `${Math.round(d.overall.accuracy * 100)}%` : "—"} />
        <Stat label="Avg speed" value={d.overall.avg_time_seconds != null ? `${Math.round(d.overall.avg_time_seconds)}s` : "—"} />
        <Stat label="Streak" value={`${d.streak.current} 🔥`} sub={`longest ${d.streak.longest}`} />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="card">
          <h2 className="mb-3 font-semibold">Subject performance</h2>
          {d.subjects?.length ? (
            d.subjects.map((s: any) => (
              <div key={s.subject} className="mb-3">
                <div className="mb-1 flex justify-between text-sm capitalize">
                  <span>{s.subject}</span>
                  <span className="text-slate-500">
                    {s.accuracy != null ? `${Math.round(s.accuracy * 100)}%` : "—"} · {s.attempted} Qs
                  </span>
                </div>
                <Bar value={s.accuracy || 0} />
              </div>
            ))
          ) : (
            <p className="text-sm text-slate-500">No attempts yet.</p>
          )}
        </div>

        <div className="card">
          <h2 className="mb-3 font-semibold">Error breakdown</h2>
          {Object.keys(d.error_breakdown || {}).length ? (
            <ul className="space-y-2 text-sm">
              {Object.entries(d.error_breakdown).map(([cat, n]: any) => (
                <li key={cat} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5">
                  <span className="capitalize">{cat.replace(/_/g, " ")}</span>
                  <Badge tone={cat === "guess" ? "amber" : cat === "misconception" ? "red" : "slate"}>{n}</Badge>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No mistakes to analyze yet — nice.</p>
          )}
        </div>
      </div>

      <div className="card">
        <h2 className="mb-3 font-semibold">Mastery heatmap</h2>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {d.mastery_heatmap?.map((h: any) => (
            <div key={h.chapter_id} className="rounded-xl border border-slate-100 p-3.5">
              <div className="mb-1 text-xs uppercase tracking-wide text-slate-400">{h.subject}</div>
              <div className="mb-2 text-sm font-medium">{h.chapter}</div>
              <Bar
                value={h.avg_mastery}
                color={h.avg_mastery > 0.66 ? "bg-emerald-500" : h.avg_mastery > 0.33 ? "bg-amber-500" : "bg-rose-400"}
              />
              <div className="mt-1 text-xs text-slate-400">{Math.round(h.avg_mastery * 100)}% avg mastery</div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="card">
          <h2 className="mb-3 font-semibold text-rose-600">Weak concepts</h2>
          {d.weak_concepts?.length ? (
            d.weak_concepts.map((wc: any) => (
              <div key={wc.concept_id} className="mb-2.5">
                <div className="mb-1 flex justify-between text-sm">
                  <span className="truncate pr-2">{wc.title}</span>
                  <Badge>{wc.subject}</Badge>
                </div>
                <Bar value={wc.mastery} color="bg-rose-400" />
              </div>
            ))
          ) : (
            <p className="text-sm text-slate-500">None flagged.</p>
          )}
        </div>
        <div className="card">
          <h2 className="mb-3 font-semibold text-emerald-600">Strong concepts</h2>
          {d.strong_concepts?.length ? (
            d.strong_concepts.map((sc: any) => (
              <div key={sc.concept_id} className="mb-2.5">
                <div className="mb-1 flex justify-between text-sm">
                  <span className="truncate pr-2">{sc.title}</span>
                  <Badge>{sc.subject}</Badge>
                </div>
                <Bar value={sc.mastery} color="bg-emerald-500" />
              </div>
            ))
          ) : (
            <p className="text-sm text-slate-500">Keep practicing to build strengths.</p>
          )}
        </div>
      </div>
    </div>
  );
}

function ReportRow({
  label,
  value,
  delta,
  suffix = "",
}: {
  label: string;
  value: React.ReactNode;
  delta?: number;
  suffix?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="text-slate-500">{label}</span>
      <span className="flex items-center gap-1.5 font-semibold text-slate-800">
        {value}
        {delta != null && delta !== 0 && (
          <span className={`text-xs font-medium ${delta > 0 ? "text-emerald-600" : "text-rose-500"}`}>
            {delta > 0 ? "▲" : "▼"}
            {Math.abs(delta)}
            {suffix}
          </span>
        )}
      </span>
    </div>
  );
}
