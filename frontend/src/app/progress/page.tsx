"use client";

/**
 * Progress — the single answer to "where do I stand?".
 *
 * This page absorbed three separate destinations (Progress, Analytics,
 * Syllabus). They asked the same question at three zoom levels, and having them
 * as siblings in the sidebar meant the student had to guess which one held the
 * number they wanted. They are now tabs, ordered coarse → fine:
 *
 *   Overview  — the headline: predicted score, coverage, strengths and gaps
 *   Trends    — movement over time: the week, accuracy, speed, error mix
 *   Syllabus  — the full tree, for when you want to look something up
 */

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Badge,
  Bar,
  Callout,
  EmptyState,
  Icon,
  MasteryBar,
  MetricRow,
  PageHeader,
  Section,
  Spinner,
  Stat,
  Tabs,
} from "@/components/ui";

type TabKey = "overview" | "trends" | "syllabus";

const TABS: { key: TabKey; label: string; icon: "chart" | "trend" | "layers" }[] = [
  { key: "overview", label: "Overview", icon: "chart" },
  { key: "trends", label: "Trends", icon: "trend" },
  { key: "syllabus", label: "Syllabus", icon: "layers" },
];

export default function ProgressPage() {
  return (
    <Shell requireRole="student">
      <Suspense fallback={<Spinner />}>
        <ProgressView />
      </Suspense>
    </Shell>
  );
}

function ProgressView() {
  const router = useRouter();
  const params = useSearchParams();
  const initial = (params.get("tab") as TabKey) || "overview";
  const [tab, setTab] = useState<TabKey>(TABS.some((t) => t.key === initial) ? initial : "overview");

  // Keep the tab in the URL so a student can bookmark or share "my trends".
  useEffect(() => {
    router.replace(tab === "overview" ? "/progress" : `/progress?tab=${tab}`, { scroll: false });
  }, [tab, router]);

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Track"
        title="Progress"
        subtitle="Coverage, mastery and momentum — everything that answers “where do I actually stand?”"
      />
      <Tabs tabs={TABS} value={tab} onChange={setTab} />

      {tab === "overview" && <Overview />}
      {tab === "trends" && <Trends />}
      {tab === "syllabus" && <SyllabusTree />}
    </div>
  );
}

/* ================================ overview =============================== */

function Overview() {
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => apiGet("/analytics/dashboard") });
  const prog = useQuery({ queryKey: ["progress"], queryFn: () => apiGet("/progress") });

  if (dash.isLoading || prog.isLoading) return <Spinner label="Loading your progress…" />;
  const d = dash.data;
  const p = prog.data;
  const pred = d?.prediction;
  const max = pred?.max_score ?? 720;

  return (
    <div className="space-y-6">
      {/* The prediction is the emotional centre of this page, so it gets the
          only hero treatment — and it is framed as a band, never a promise. */}
      {pred && (
        <Section variant="card" className="bg-gradient-to-br from-white to-brand-50/60">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="t-eyebrow">Predicted score</p>
              <div className="mt-2 flex items-end gap-2.5">
                <span className="text-[3.25rem] font-semibold leading-none tracking-[-0.03em] tabular-nums text-brand-700">
                  {pred.predicted_score}
                </span>
                <span className="pb-1.5 text-sm text-slate-400">/ {max}</span>
                {pred.target_score && (
                  <span className="pb-1.5 text-sm text-slate-500">target {pred.target_score}</span>
                )}
              </div>
            </div>
            <Badge tone="brand">{pred.model_version}</Badge>
          </div>

          <div className="relative mt-5 h-2.5 w-full rounded-full bg-slate-100">
            <div
              className="absolute h-2.5 rounded-full bg-brand-200"
              style={{
                left: `${(pred.confidence_low / max) * 100}%`,
                width: `${((pred.confidence_high - pred.confidence_low) / max) * 100}%`,
              }}
            />
            <div
              className="absolute h-2.5 w-1.5 rounded-full bg-brand-700"
              style={{ left: `${(pred.predicted_score / max) * 100}%` }}
            />
            {pred.target_score && (
              <div
                className="absolute -top-1 h-[1.125rem] w-0.5 rounded bg-success-500"
                style={{ left: `${(pred.target_score / max) * 100}%` }}
                title={`target ${pred.target_score}`}
              />
            )}
          </div>
          <p className="mt-2.5 t-caption">
            Band {pred.confidence_low}–{pred.confidence_high}. {pred.disclaimer}
          </p>
        </Section>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat
          label="Coverage"
          value={`${p.overall_coverage_pct}%`}
          tone="brand"
          sub={`${p.started_concepts}/${p.total_concepts} concepts started`}
        />
        <Stat label="Mastered" value={p.mastered_concepts} tone="success" sub="at 75% mastery or above" />
        <Stat label="Avg mastery" value={`${Math.round(p.overall_mastery * 100)}%`} />
        <Stat
          label="Accuracy"
          value={d.overall.accuracy != null ? `${Math.round(d.overall.accuracy * 100)}%` : "—"}
          sub={`${d.overall.questions_attempted} questions attempted`}
        />
      </div>

      <Section title="By subject">
        <div className="space-y-5">
          {p.subjects.map((s: any) => (
            <div key={s.subject}>
              <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
                <span className="font-medium capitalize text-slate-800">{s.subject}</span>
                <span className="t-caption">
                  {s.started_concepts}/{s.total_concepts} started · {s.mastered_concepts} mastered
                </span>
              </div>
              <Bar value={s.coverage_pct / 100} />
              <div className="mt-1.5 flex justify-between text-xs text-slate-400">
                <span>{s.coverage_pct}% coverage</span>
                <span>
                  {Math.round(s.avg_mastery * 100)}% avg mastery ·{" "}
                  {Math.round(s.avg_retention * 100)}% retention
                </span>
              </div>
            </div>
          ))}
        </div>
      </Section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Weakest concepts" description="Fix these first — they cost the most marks.">
          <ConceptList items={d.weak_concepts} emptyMessage="Nothing flagged yet." />
        </Section>
        <Section title="Strongest concepts" description="Protect these with spaced revision.">
          <ConceptList items={d.strong_concepts} emptyMessage="Keep practising to build strengths." />
        </Section>
      </div>

      <Section title="Mastery by chapter">
        {d.mastery_heatmap?.length ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {d.mastery_heatmap.map((h: any) => (
              <div key={h.chapter_id} className="card-muted">
                <div className="t-eyebrow">{h.subject}</div>
                <div className="mb-2.5 mt-1.5 text-sm font-medium text-slate-800">{h.chapter}</div>
                <MasteryBar value={h.avg_mastery} />
                <div className="mt-1.5 text-xs text-slate-400">
                  {Math.round(h.avg_mastery * 100)}% avg mastery
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="t-body">No chapter data yet.</p>
        )}
      </Section>
    </div>
  );
}

function ConceptList({ items, emptyMessage }: { items: any[]; emptyMessage: string }) {
  if (!items?.length) return <p className="t-body">{emptyMessage}</p>;
  return (
    <div className="space-y-3">
      {items.map((c: any) => (
        <div key={c.concept_id}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate text-slate-700">{c.title}</span>
            <span className="shrink-0 text-xs font-medium tabular-nums text-slate-500">
              {Math.round(c.mastery * 100)}%
            </span>
          </div>
          <MasteryBar value={c.mastery} />
        </div>
      ))}
    </div>
  );
}

/* ================================= trends ================================ */

function Trends() {
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => apiGet("/analytics/dashboard") });
  const weekly = useQuery({ queryKey: ["weekly"], queryFn: () => apiGet("/analytics/weekly") });

  if (dash.isLoading || weekly.isLoading) return <Spinner label="Loading your trends…" />;
  const d = dash.data;
  const w = weekly.data;

  return (
    <div className="space-y-6">
      {w && (
        <Section
          title="This week"
          action={
            <Badge
              tone={w.totals.active_days >= 5 ? "green" : w.totals.active_days >= 3 ? "amber" : "red"}
            >
              {w.totals.active_days}/7 active days
            </Badge>
          }
        >
          <div className="grid gap-6 md:grid-cols-[1fr_15rem]">
            <WeekChart days={w.days} goal={w.daily_goal?.target_questions ?? 20} />
            <div className="grid content-start gap-2.5">
              <MetricRow label="Questions" value={w.totals.questions} delta={w.delta.questions} />
              <MetricRow
                label="Accuracy"
                value={w.totals.accuracy != null ? `${Math.round(w.totals.accuracy * 100)}%` : "—"}
                delta={w.delta.accuracy != null ? Math.round(w.delta.accuracy * 100) : undefined}
                suffix="pp"
              />
              <MetricRow label="Study minutes" value={w.totals.minutes} />
              <MetricRow label="Mocks taken" value={w.mocks_taken} />
              {w.best_day && (
                <div className="mt-1 rounded-xl bg-slate-50 px-3 py-2 t-caption">
                  Best day <b className="text-slate-700">{w.best_day.weekday}</b> —{" "}
                  {w.best_day.questions} questions
                </div>
              )}
            </div>
          </div>
        </Section>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Questions" value={d.overall.questions_attempted} />
        <Stat
          label="Accuracy"
          value={d.overall.accuracy != null ? `${Math.round(d.overall.accuracy * 100)}%` : "—"}
        />
        <Stat
          label="Avg speed"
          value={
            d.overall.avg_time_seconds != null ? `${Math.round(d.overall.avg_time_seconds)}s` : "—"
          }
          sub="per question"
        />
        <Stat
          label="Streak"
          value={
            <span className="inline-flex items-center gap-1.5">
              {d.streak.current}
              <Icon name="flame" size={20} className="text-warning-500" />
            </span>
          }
          sub={`longest ${d.streak.longest} days`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Subject performance">
          {d.subjects?.length ? (
            <div className="space-y-3.5">
              {d.subjects.map((s: any) => (
                <div key={s.subject}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="capitalize text-slate-700">{s.subject}</span>
                    <span className="t-caption">
                      {s.accuracy != null ? `${Math.round(s.accuracy * 100)}%` : "—"} · {s.attempted}{" "}
                      Qs
                    </span>
                  </div>
                  <Bar value={s.accuracy || 0} />
                </div>
              ))}
            </div>
          ) : (
            <p className="t-body">No attempts yet.</p>
          )}
        </Section>

        <Section
          title="Why you get things wrong"
          description="A wrong answer and a lucky guess look identical in a score. They don't here."
        >
          {Object.keys(d.error_breakdown || {}).length ? (
            <ul className="space-y-2">
              {Object.entries(d.error_breakdown).map(([cat, n]: any) => (
                <li
                  key={cat}
                  className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5 text-sm"
                >
                  <span className="capitalize text-slate-700">{cat.replace(/_/g, " ")}</span>
                  <Badge tone={cat === "guess" ? "amber" : cat === "misconception" ? "red" : "slate"}>
                    {n}
                  </Badge>
                </li>
              ))}
            </ul>
          ) : (
            <p className="t-body">No mistakes to analyse yet.</p>
          )}
        </Section>
      </div>
    </div>
  );
}

function WeekChart({ days, goal }: { days: any[]; goal: number }) {
  const max = Math.max(goal, ...days.map((d) => d.questions), 1);
  return (
    <div className="flex h-36 items-end gap-2">
      {days.map((d, i) => {
        const isToday = i === days.length - 1;
        return (
          <div key={d.date} className="flex flex-1 flex-col items-center gap-1.5">
            <span className="text-[10px] tabular-nums text-slate-400">{d.questions || ""}</span>
            <div className="flex w-full flex-1 items-end justify-center">
              <div
                className={`w-full max-w-[1.875rem] rounded-md transition-all ${
                  d.questions >= goal
                    ? "bg-success-400"
                    : d.questions > 0
                      ? "bg-brand-400"
                      : "bg-slate-100"
                } ${isToday ? "ring-2 ring-brand-200 ring-offset-1" : ""}`}
                style={{ height: `${Math.max((d.questions / max) * 100, 5)}%` }}
                title={`${d.questions} questions · ${d.minutes} min`}
              />
            </div>
            <span
              className={`text-[10px] ${isToday ? "font-semibold text-brand-600" : "text-slate-400"}`}
            >
              {d.weekday}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/* ================================ syllabus =============================== */

function SyllabusTree() {
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: () => apiGet("/content/subjects") });
  const [open, setOpen] = useState<string | null>(null);

  if (subjects.isLoading) return <Spinner label="Loading the syllabus…" />;
  if (!subjects.data?.length)
    return (
      <EmptyState icon="layers" title="No syllabus loaded" message="Content is still being seeded." />
    );

  return (
    <div className="space-y-3">
      <Callout tone="info">
        Everything the tutor teaches is grounded in this tree — if a concept isn&apos;t here, the
        tutor declines rather than inventing an answer.
      </Callout>
      {subjects.data.map((s: any) => (
        <div key={s.id} className="card-flush">
          <button
            className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left transition hover:bg-slate-50"
            onClick={() => setOpen(open === s.id ? null : s.id)}
            aria-expanded={open === s.id}
          >
            <span className="flex items-center gap-2">
              <span className="t-heading capitalize">
                {s.name}
                {s.branch !== "not_applicable" ? ` · ${s.branch}` : ""}
              </span>
              <Badge tone="brand">{s.neet_weightage_marks} marks</Badge>
            </span>
            <Icon
              name="chevronDown"
              className={`text-slate-400 transition-transform ${open === s.id ? "rotate-180" : ""}`}
            />
          </button>
          {open === s.id && (
            <div className="space-y-2 border-t border-slate-100 p-4">
              <Chapters subjectId={s.id} />
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function Chapters({ subjectId }: { subjectId: string }) {
  const chapters = useQuery({
    queryKey: ["chapters", subjectId],
    queryFn: () => apiGet(`/content/subjects/${subjectId}/chapters`),
  });
  if (chapters.isLoading) return <Spinner />;
  return <>{chapters.data?.map((ch: any) => <ChapterRow key={ch.id} chapter={ch} />)}</>;
}

function ChapterRow({ chapter }: { chapter: any }) {
  const [open, setOpen] = useState(false);
  const concepts = useQuery({
    queryKey: ["concepts", chapter.id],
    queryFn: () => apiGet(`/content/chapters/${chapter.id}/concepts`),
    enabled: open,
  });
  return (
    <div className="card-muted !p-0">
      <button
        className="flex w-full items-center justify-between gap-3 px-3.5 py-3 text-left text-sm font-medium text-slate-800"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        <span>
          {chapter.title}{" "}
          <span className="text-xs font-normal text-slate-400">
            ({chapter.ncert_class.replace("_", " ")})
          </span>
        </span>
        <Icon
          name="chevronDown"
          size={15}
          className={`text-slate-400 transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open && (
        <ul className="space-y-2 px-3.5 pb-3.5">
          {concepts.isLoading ? (
            <Spinner />
          ) : (
            concepts.data?.map((c: any) => (
              <li key={c.id} className="rounded-xl border border-slate-200/70 bg-white p-3.5 text-sm">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="font-medium text-slate-800">{c.title}</span>
                  {c.difficulty_baseline && <Badge>difficulty {c.difficulty_baseline}/5</Badge>}
                </div>
                {c.summary && <p className="mt-1 leading-relaxed text-slate-500">{c.summary}</p>}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
