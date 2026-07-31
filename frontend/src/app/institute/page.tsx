"use client";

/**
 * The institute dashboard — what a head of department opens the app to find.
 *
 * This used to be a bare list of batches, which answers a question nobody asks
 * first. Somebody signing in at 9am wants three things, in this order:
 *
 *  1. **Is a test running right now, and is anyone missing it?** Turnout is the
 *     only thing on this page that can still be fixed today. A student who has
 *     not started with forty minutes left can be phoned; the same student
 *     tomorrow is just a gap in the data.
 *  2. **Which topic is costing us the most marks?** Ranked by marks at risk
 *     rather than accuracy, because a 4-mark chapter at 40% and a 20-mark
 *     chapter at 60% are not the same problem.
 *  3. **Who needs pulling aside on Monday?**
 *
 * The batch list is still here, at the bottom, where a navigational aid belongs.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Badge,
  Callout,
  EmptyState,
  Icon,
  PageHeader,
  Section,
  Spinner,
  Stat,
} from "@/components/ui";

export default function InstituteDashboardPage() {
  return (
    <Shell requireRole="teacher">
      <Dashboard />
    </Shell>
  );
}

type LiveTest = {
  id: string;
  title: string;
  batch_id: string | null;
  batch_name: string | null;
  opens_at: string;
  closes_at: string;
  state: string;
  sitting_now: number;
  sat: number;
  expected: number;
};

type DashboardData = {
  organisation: string;
  batches: {
    id: string;
    name: string;
    students: number;
    average_score: number | null;
    completion_rate: number | null;
  }[];
  students: number;
  seats: number | null;
  tests_this_week: number;
  live_now: LiveTest[];
  upcoming: LiveTest[];
  weak_chapters: { chapter?: string; title?: string; marks_at_risk?: number }[];
  needs_attention: { full_name?: string; reason?: string; detail?: string }[];
};

function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function Dashboard() {
  const d = useQuery({
    queryKey: ["institute-dashboard"],
    queryFn: () => apiGet<DashboardData>("/institute/dashboard"),
    // A live monitor that is a minute stale is worse than none, because a
    // teacher will act on it. Cheap query, so poll it.
    refetchInterval: 30_000,
  });

  if (d.isLoading) return <Spinner label="Loading your institute…" />;
  const data = d.data;
  if (!data) return null;

  const overSeats = data.seats != null && data.students > data.seats;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Institute"
        title={data.organisation || "Your institute"}
        subtitle="What is running, what is slipping, and who to talk to."
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Students" value={String(data.students)} />
        <Stat
          label="Seats in use"
          value={data.seats != null ? `${data.students} / ${data.seats}` : "—"}
          sub={overSeats ? "over your seat count" : undefined}
        />
        <Stat label="Tests this week" value={String(data.tests_this_week)} />
      </div>

      {/* --------------------------------------------------------- live now */}
      {data.live_now.length > 0 && (
        <Section
          title="Running now"
          description="Still changeable today."
          variant="flush"
        >
          <div>
            {data.live_now.map((t) => {
              const missing = Math.max(0, t.expected - t.sat - t.sitting_now);
              return (
                <div key={t.id} className="row">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium text-slate-900">
                        {t.title}
                      </span>
                      <Badge tone="green">live</Badge>
                      {missing > 0 && (
                        <Badge tone="amber">
                          {missing} not started
                        </Badge>
                      )}
                    </div>
                    <div className="t-caption">
                      {t.batch_name ?? "All batches"} · {t.sitting_now} writing · {t.sat}{" "}
                      submitted · closes {when(t.closes_at)}
                    </div>
                  </div>
                  <Link className="link-action shrink-0 text-xs" href={`/institute/live?test=${t.id}`}>
                    Watch
                  </Link>
                </div>
              );
            })}
          </div>
        </Section>
      )}

      {data.upcoming.length > 0 && (
        <Section title="Coming up" variant="flush">
          <div>
            {data.upcoming.map((t) => (
              <div key={t.id} className="row">
                <div className="min-w-0">
                  <span className="block truncate text-sm font-medium text-slate-900">
                    {t.title}
                  </span>
                  <span className="block t-caption">
                    {t.batch_name ?? "All batches"} · opens {when(t.opens_at)}
                  </span>
                </div>
                <Badge tone="brand">upcoming</Badge>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* ------------------------------------------------------- the insight */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Section
          title="Costing you the most marks"
          description="Ranked by what fixing it would earn."
          variant="flush"
        >
          {data.weak_chapters.length ? (
            <div>
              {data.weak_chapters.map((c, i) => (
                <div key={i} className="row">
                  <span className="min-w-0 truncate text-sm text-slate-800">
                    {c.chapter ?? c.title ?? "—"}
                  </span>
                  {c.marks_at_risk != null && (
                    <Badge tone="amber">~{Math.round(c.marks_at_risk)} marks</Badge>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon="chart"
              title="Not enough sittings yet"
              message="This fills in once a batch of five or more has sat a test."
            />
          )}
        </Section>

        <Section
          title="Needs attention"
          description="Guessing, confidently wrong, or absent."
          variant="flush"
        >
          {data.needs_attention.length ? (
            <div>
              {data.needs_attention.map((s, i) => (
                <div key={i} className="row">
                  <div className="min-w-0">
                    <span className="block truncate text-sm text-slate-800">
                      {s.full_name ?? "—"}
                    </span>
                    <span className="block t-caption">{s.detail ?? s.reason ?? ""}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon="users"
              title="Nobody flagged"
              message="Withheld until there is enough evidence to be fair to the student."
            />
          )}
        </Section>
      </div>

      {/* ------------------------------------------------------------ batches */}
      <Section
        title="Batches"
        action={
          <Link className="link-action text-xs" href="/institute/batches">
            Manage
          </Link>
        }
        variant={data.batches.length ? "flush" : undefined}
      >
        {data.batches.length ? (
          <div>
            {data.batches.map((b) => (
              <Link key={b.id} href="/institute/batches" className="row hover:bg-slate-50">
                <div className="min-w-0">
                  <span className="block truncate text-sm font-medium text-slate-900">
                    {b.name}
                  </span>
                  <span className="block t-caption">
                    {b.students} student{b.students === 1 ? "" : "s"}
                    {b.average_score != null ? ` · avg ${b.average_score}` : ""}
                    {b.completion_rate != null
                      ? ` · ${Math.round(b.completion_rate * 100)}% turnout`
                      : ""}
                  </span>
                </div>
                <Icon name="chevronRight" size={16} />
              </Link>
            ))}
          </div>
        ) : (
          <EmptyState
            icon="users"
            title="No batches yet"
            message="Create one, then upload your student list."
          />
        )}
      </Section>

      {overSeats && (
        <Callout tone="warning">
          You are using {data.students} of {data.seats} seats. Nothing stops working — but
          it is worth a conversation before renewal.
        </Callout>
      )}
    </div>
  );
}
