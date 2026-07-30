"use client";

/**
 * Today — the page a student opens every morning.
 *
 * The previous version stacked nine equal-weight cards, so nothing was
 * obviously the next thing to do. It is now ranked, and the ranking is the
 * design:
 *
 *   1. **One decision.** A single hero with the daily goal and one primary
 *      button. On the bus, before bed, half-awake — the student should not have
 *      to choose what to study.
 *   2. **What needs you.** Only the counts that imply an action (revisions due,
 *      mistakes to fix, days to exam) and only when they're non-zero. A row of
 *      zeroes is noise.
 *   3. **Today's plan**, because that is the answer to "then what?".
 *   4. **Everything else**, quieter: the week, weak areas, shortcuts.
 *
 * Tone follows the roadmap guardrail — a lapsed streak is met with a lowered
 * bar, never guilt.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Bar,
  Callout,
  Icon,
  IconName,
  MasteryBar,
  ProgressRing,
  Section,
  Spinner,
} from "@/components/ui";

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
  const readiness = useQuery({ queryKey: ["readiness"], queryFn: () => apiGet("/analytics/readiness") });

  if (profile.isLoading || dash.isLoading) return <Spinner label="Loading your day…" />;

  const p = profile.data;
  const d = dash.data;
  const w = weekly.data;
  const goal = w?.daily_goal;
  const done = goal?.done_today ?? 0;
  const target = Math.max(1, goal?.target_questions ?? 20);
  const goalPct = done / target;
  const lapsed = !!goal && !goal.met_today && done === 0;

  return (
    <div className="animate-fade-up space-y-6">
      {/* ---------------------------- 1. one decision --------------------- */}
      <section className="overflow-hidden rounded-3xl border border-slate-200/70 bg-white shadow-e1">
        <div className="flex flex-wrap items-center justify-between gap-6 bg-gradient-to-br from-white via-white to-brand-50/70 p-6 md:p-7">
          <div className="min-w-0">
            <p className="t-eyebrow">
              {p?.days_to_exam != null ? `${p.days_to_exam} days to your exam` : "Today"}
            </p>
            <h1 className="mt-2 t-display">
              {greeting()}, {p?.full_name?.split(" ")[0] || "there"}
            </h1>
            <p className="mt-1.5 max-w-md t-body">
              {done >= target
                ? "You've hit today's goal. Anything more is a bonus."
                : done > 0
                  ? `${target - done} more question${target - done === 1 ? "" : "s"} to hit today's goal.`
                  : "Your plan already knows what matters most. Just press start."}
            </p>

            <div className="mt-5 flex flex-wrap items-center gap-3">
              <Link href="/practice" className="btn-primary">
                Start practising
                <Icon name="arrowRight" size={15} />
              </Link>
              {(p?.current_streak_days ?? 0) > 0 && (
                <span className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-500">
                  <Icon name="flame" size={16} className="text-warning-500" />
                  {p.current_streak_days}-day streak
                </span>
              )}
            </div>
          </div>

          <ProgressRing
            value={goalPct}
            size={104}
            stroke={9}
            label={`${done}/${target}`}
            sublabel="today"
          />
        </div>
      </section>

      {/* Re-entry after a lapse: lower the bar, never scold. */}
      {lapsed && (
        <Callout
          tone="warning"
          action={
            <Link href="/practice" className="btn-ghost btn-sm">
              Practise now
            </Link>
          }
        >
          Nothing done yet today
          {p?.current_streak_days ? ` — your ${p.current_streak_days}-day streak is still alive` : ""}.
          Even ten questions counts.
        </Callout>
      )}

      {/* A confident wrong answer outranks everything else on this page: the
          student will not revise it, because they do not know it is wrong. */}
      {readiness.data?.quadrant?.insight?.code === "dangerous_misconceptions" && (
        <Callout
          tone="danger"
          title={readiness.data.quadrant.insight.title}
          action={
            <Link href="/progress" className="btn-ghost btn-sm">
              See which
            </Link>
          }
        >
          {readiness.data.quadrant.insight.detail}
        </Callout>
      )}

      {/* --------------------------- 2. what needs you -------------------- */}
      <NeedsYou
        revisions={d?.revisions_due ?? 0}
        mistakes={notebook.data?.mistakes ?? 0}
        weakCount={d?.weak_concepts?.length ?? 0}
        marksAtRisk={readiness.data?.marks_at_risk?.total_marks_at_risk ?? 0}
        topChapter={readiness.data?.marks_at_risk?.chapters?.[0] ?? null}
      />

      {/* --------------------------- 3. today's plan ---------------------- */}
      <Section
        title="Today's plan"
        description="Built from your weak areas, due revisions and time available."
        href="/planner"
        actionLabel="Open plan"
        variant="flush"
      >
        {plan.isLoading ? (
          <div className="px-5 pb-5">
            <Spinner />
          </div>
        ) : plan.data?.items?.length ? (
          <div>
            {plan.data.items.slice(0, 5).map((it: any) => (
              <div key={it.id} className="row">
                <span className="flex min-w-0 items-center gap-2.5 text-sm">
                  <TypeDot type={it.item_type} />
                  <span
                    className={`truncate ${
                      it.status === "completed" ? "text-slate-400 line-through" : "text-slate-700"
                    }`}
                  >
                    {it.title}
                  </span>
                </span>
                <span className="shrink-0 text-xs tabular-nums text-slate-400">
                  {it.estimated_minutes}m
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="px-5 pb-5 t-body">No plan yet — one generates automatically.</p>
        )}
      </Section>

      {/* --------------------------- 4. quieter context ------------------- */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Section
          title="This week"
          href="/progress?tab=trends"
          actionLabel="Full report"
          description={
            w
              ? `${w.totals.questions} questions · ${w.totals.active_days}/7 active days`
              : undefined
          }
        >
          {w ? <WeekChart days={w.days} goal={target} /> : <Spinner />}
        </Section>

        <Section
          title="Weak areas"
          description="Where your marks are leaking."
          href="/progress"
          actionLabel="See all"
        >
          {d?.weak_concepts?.length ? (
            <div className="space-y-3">
              {d.weak_concepts.slice(0, 5).map((wc: any) => (
                <div key={wc.concept_id}>
                  <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
                    <span className="truncate text-slate-700">{wc.title}</span>
                    <span className="shrink-0 text-xs font-medium tabular-nums text-slate-500">
                      {Math.round(wc.mastery * 100)}%
                    </span>
                  </div>
                  <MasteryBar value={wc.mastery} />
                </div>
              ))}
            </div>
          ) : (
            <p className="t-body">
              Nothing flagged yet. Practise a little and weak areas get pinpointed here.
            </p>
          )}
        </Section>
      </div>

      <Section title="Jump to" variant="plain">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <QuickCard href="/tutor" icon="chat" title="AI Tutor" desc="Grounded, cited answers." />
          <QuickCard href="/read" icon="read" title="Read" desc="NCERT with the tutor alongside." />
          <QuickCard href="/exams" icon="monitor" title="Exams" desc="Full CBT-mode paper." />
          <QuickCard
            href="/revision"
            icon="refresh"
            title="Revision"
            desc={`${d?.revisions_due ?? 0} due for review.`}
          />
        </div>
      </Section>
    </div>
  );
}

/* ------------------------------------------------------------------ pieces */

/**
 * Only renders the items that imply an action, and only when non-zero. Four
 * cards reading "0" told the student nothing and cost them a screenful.
 */
function NeedsYou({
  revisions,
  mistakes,
  weakCount,
  marksAtRisk,
  topChapter,
}: {
  revisions: number;
  mistakes: number;
  weakCount: number;
  marksAtRisk: number;
  topChapter: { title: string; marks_at_risk: number } | null;
}) {
  const items = [
    // Ranked first because it is the only one that says what to *do* next
    // rather than how much is outstanding.
    marksAtRisk > 0 &&
      topChapter && {
        href: "/progress",
        icon: "trend" as IconName,
        count: Math.round(marksAtRisk),
        label: `marks at risk · start with ${topChapter.title}`,
        tone: "text-danger-600",
      },
    revisions > 0 && {
      href: "/revision",
      icon: "refresh" as IconName,
      count: revisions,
      label: `concept${revisions === 1 ? "" : "s"} due for revision`,
      tone: "text-brand-700",
    },
    mistakes > 0 && {
      href: "/notebook",
      icon: "book" as IconName,
      count: mistakes,
      label: `mistake${mistakes === 1 ? "" : "s"} to clear`,
      tone: "text-danger-600",
    },
    weakCount > 0 && {
      href: "/progress",
      icon: "spark" as IconName,
      count: weakCount,
      label: `weak concept${weakCount === 1 ? "" : "s"} flagged`,
      tone: "text-warning-600",
    },
  ].filter(Boolean) as {
    href: string;
    icon: IconName;
    count: number;
    label: string;
    tone: string;
  }[];

  if (!items.length) return null;

  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {items.map((it) => (
        <Link key={it.href} href={it.href} className="card card-hover flex items-center gap-3.5">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-slate-50 text-slate-400">
            <Icon name={it.icon} size={19} />
          </span>
          <span className="min-w-0">
            <span className={`block text-xl font-semibold tabular-nums ${it.tone}`}>{it.count}</span>
            <span className="block t-caption">{it.label}</span>
          </span>
        </Link>
      ))}
    </div>
  );
}

function WeekChart({ days, goal }: { days: any[]; goal: number }) {
  const max = Math.max(goal, ...days.map((d) => d.questions), 1);
  return (
    <div className="flex h-28 items-end gap-2">
      {days.map((d, i) => {
        const isToday = i === days.length - 1;
        return (
          <div key={d.date} className="flex flex-1 flex-col items-center gap-1.5">
            <div className="flex w-full flex-1 items-end justify-center">
              <div
                className={`w-full max-w-[1.625rem] rounded-md transition-all ${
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

function TypeDot({ type }: { type: string }) {
  const map: Record<string, string> = {
    learn_concept: "bg-brand-500",
    practice: "bg-warning-500",
    revision: "bg-success-500",
    mock_test: "bg-purple-500",
    break: "bg-slate-300",
  };
  return <span className={`h-2 w-2 shrink-0 rounded-full ${map[type] || "bg-slate-300"}`} />;
}

function QuickCard({
  href,
  title,
  desc,
  icon,
}: {
  href: string;
  title: string;
  desc: string;
  icon: IconName;
}) {
  return (
    <Link href={href} className="card card-hover block">
      <span className="mb-3 grid h-9 w-9 place-items-center rounded-xl bg-slate-50 text-slate-500">
        <Icon name={icon} size={18} />
      </span>
      <h3 className="t-heading">{title}</h3>
      <p className="mt-1 t-caption">{desc}</p>
    </Link>
  );
}

function greeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}
