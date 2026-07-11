"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Stat, Bar, Badge, ProgressRing } from "@/components/ui";

export default function DashboardPage() {
  return (
    <Shell requireRole="student">
      <Dashboard />
    </Shell>
  );
}

function Dashboard() {
  const profile = useQuery({ queryKey: ["profile"], queryFn: () => apiGet("/students/me/profile") });
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => apiGet("/analytics/dashboard") });
  const weekly = useQuery({ queryKey: ["weekly"], queryFn: () => apiGet("/analytics/weekly") });
  const plan = useQuery({ queryKey: ["plan-today"], queryFn: () => apiGet("/planner/today") });
  const notebook = useQuery({ queryKey: ["notebook-summary"], queryFn: () => apiGet("/notebook/summary") });

  if (profile.isLoading || dash.isLoading) return <Spinner label="Loading your dashboard…" />;

  const p = profile.data;
  const d = dash.data;
  const w = weekly.data;
  const pred = d?.prediction;
  const goal = w?.daily_goal;
  const goalPct = goal ? goal.done_today / Math.max(1, goal.target_questions) : 0;

  return (
    <div className="space-y-6 animate-fade-up">
      {/* ---- hero ---- */}
      <div className="card flex flex-wrap items-center justify-between gap-6 bg-gradient-to-br from-white via-white to-brand-50/60">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Hi {p?.full_name?.split(" ")[0] || "there"} 👋
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            {p?.days_to_exam != null
              ? `${p.days_to_exam} days to your NEET target date — every session counts.`
              : "Set your exam date in your profile to unlock the countdown."}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Badge tone="amber">🔥 {p?.current_streak_days ?? 0}-day streak</Badge>
            {(d?.revisions_due ?? 0) > 0 && <Badge tone="brand">{d.revisions_due} revisions due</Badge>}
            {(notebook.data?.mistakes ?? 0) > 0 && (
              <Badge tone="red">{notebook.data.mistakes} mistakes to fix</Badge>
            )}
          </div>
        </div>
        <div className="flex items-center gap-4">
          <div className="text-center">
            <ProgressRing
              value={goalPct}
              size={84}
              label={goal ? `${goal.done_today}/${goal.target_questions}` : "—"}
              sublabel="today"
            />
            <div className="mt-1 text-xs font-medium text-slate-500">
              {goal?.met_today ? "Daily goal met 🎉" : "Daily goal"}
            </div>
          </div>
          <Link href="/practice" className="btn-primary">
            Start practicing
          </Link>
        </div>
      </div>

      {/* ---- nudge ---- */}
      {w && goal && !goal.met_today && goal.done_today === 0 && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-amber-200/70 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <span>
            You haven't practiced yet today.
            {p?.current_streak_days ? ` Keep your ${p.current_streak_days}-day streak alive —` : ""} even 10
            questions move the needle.
          </span>
          <Link href="/practice" className="shrink-0 font-semibold text-amber-700 hover:underline">
            Practice now →
          </Link>
        </div>
      )}

      {/* ---- stats ---- */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat
          label="Predicted Biology"
          value={pred ? pred.predicted_score : "—"}
          accent="text-brand-700"
          sub={pred ? `band ${pred.confidence_low}–${pred.confidence_high} / ${pred.max_score ?? 720}` : "practice to unlock"}
        />
        <Stat label="Target" value={p?.target_score ?? "—"} sub="your Biology goal" />
        <Stat
          label="Streak"
          value={`${p?.current_streak_days ?? 0} 🔥`}
          sub={`longest ${p?.longest_streak_days ?? 0} days`}
        />
        <Stat
          label="Questions done"
          value={d?.overall?.questions_attempted ?? 0}
          sub={d?.overall?.accuracy != null ? `${Math.round(d.overall.accuracy * 100)}% accuracy` : "—"}
        />
      </div>

      {/* ---- this week + plan ---- */}
      <div className="grid gap-4 md:grid-cols-2">
        <div className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold">This week</h2>
            <Link href="/analytics" className="text-sm font-medium text-brand-600 hover:underline">
              Full report
            </Link>
          </div>
          {w ? <WeekChart days={w.days} goal={goal?.target_questions ?? 20} /> : <Spinner />}
          {w && (
            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
              <span>
                <b className="text-slate-700">{w.totals.questions}</b> questions
              </span>
              <span>
                <b className="text-slate-700">
                  {w.totals.accuracy != null ? `${Math.round(w.totals.accuracy * 100)}%` : "—"}
                </b>{" "}
                accuracy
              </span>
              <span>
                <b className="text-slate-700">{w.totals.active_days}</b>/7 active days
              </span>
              {w.delta.questions !== 0 && (
                <span className={w.delta.questions > 0 ? "text-emerald-600" : "text-rose-500"}>
                  {w.delta.questions > 0 ? "▲" : "▼"} {Math.abs(w.delta.questions)} vs last week
                </span>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold">Today's plan</h2>
            <Link href="/planner" className="text-sm font-medium text-brand-600 hover:underline">
              Open
            </Link>
          </div>
          {plan.isLoading ? (
            <Spinner />
          ) : plan.data?.items?.length ? (
            <ul className="space-y-2.5">
              {plan.data.items.slice(0, 5).map((it: any) => (
                <li key={it.id} className="flex items-center justify-between text-sm">
                  <span className="flex min-w-0 items-center gap-2">
                    <TypeDot type={it.item_type} />
                    <span className={`truncate ${it.status === "completed" ? "text-slate-400 line-through" : ""}`}>
                      {it.title}
                    </span>
                  </span>
                  <span className="shrink-0 text-xs text-slate-400">{it.estimated_minutes}m</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No plan yet — it generates automatically.</p>
          )}
        </div>
      </div>

      {/* ---- weak areas ---- */}
      <div className="card">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-semibold">Weak areas to fix</h2>
          <Link href="/analytics" className="text-sm font-medium text-brand-600 hover:underline">
            Analytics
          </Link>
        </div>
        {d?.weak_concepts?.length ? (
          <div className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {d.weak_concepts.slice(0, 6).map((wc: any) => (
              <div key={wc.concept_id}>
                <div className="mb-1 flex items-center justify-between text-sm">
                  <span className="truncate pr-2">{wc.title}</span>
                  <Badge tone="red">{Math.round(wc.mastery * 100)}%</Badge>
                </div>
                <Bar value={wc.mastery} color="bg-rose-400" />
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-slate-500">No weak areas flagged yet. Do some practice and I'll pinpoint them.</p>
        )}
      </div>

      {/* ---- quick actions ---- */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <QuickCard href="/tutor" emoji="💬" title="Ask the AI Tutor" desc="Grounded, cited answers to any Biology doubt." />
        <QuickCard href="/mocks" emoji="⏱️" title="Take a Mock" desc="Full NEET-pattern timed test in exam mode." />
        <QuickCard
          href="/notebook"
          emoji="📕"
          title="Error Notebook"
          desc={`${notebook.data?.mistakes ?? 0} mistakes waiting to be conquered.`}
        />
        <QuickCard
          href="/revision"
          emoji="🔁"
          title="Revise"
          desc={`${d?.revisions_due ?? 0} concept(s) due for spaced review.`}
        />
      </div>
    </div>
  );
}

function WeekChart({ days, goal }: { days: any[]; goal: number }) {
  const max = Math.max(goal, ...days.map((d) => d.questions), 1);
  return (
    <div className="flex h-28 items-end gap-2">
      {days.map((d, i) => {
        const h = Math.round((d.questions / max) * 100);
        const isToday = i === days.length - 1;
        return (
          <div key={d.date} className="group flex flex-1 flex-col items-center gap-1">
            <div className="relative flex h-20 w-full items-end justify-center">
              <div
                className={`w-full max-w-[26px] rounded-md transition-all ${
                  d.questions >= goal
                    ? "bg-emerald-400"
                    : d.questions > 0
                      ? "bg-brand-400"
                      : "bg-slate-100"
                } ${isToday ? "ring-2 ring-brand-200" : ""}`}
                style={{ height: `${Math.max(h, 6)}%` }}
                title={`${d.questions} questions · ${d.minutes} min`}
              />
            </div>
            <span className={`text-[10px] ${isToday ? "font-bold text-brand-600" : "text-slate-400"}`}>
              {d.weekday}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function TypeDot({ type }: { type: string }) {
  const map: Record<string, string> = {
    learn_concept: "bg-brand-500",
    practice: "bg-amber-500",
    revision: "bg-emerald-500",
    mock_test: "bg-purple-500",
    break: "bg-slate-300",
  };
  return <span className={`h-2 w-2 shrink-0 rounded-full ${map[type] || "bg-slate-300"}`} />;
}

function QuickCard({ href, title, desc, emoji }: { href: string; title: string; desc: string; emoji: string }) {
  return (
    <Link href={href} className="card card-hover block">
      <div className="mb-2 text-xl">{emoji}</div>
      <h3 className="font-semibold text-slate-900">{title}</h3>
      <p className="mt-1 text-sm text-slate-500">{desc}</p>
    </Link>
  );
}
