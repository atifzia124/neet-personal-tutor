"use client";

/**
 * Live Monitor — who is sitting the paper right now.
 *
 * **Deliberately not invigilation.** There is no tab-switch alarm here and no
 * webcam, and that is a product decision rather than a missing feature. A
 * teacher watching a live grid will act on what it shows, and a focus-loss
 * count has innocent explanations — a notification, a dropped connection, a
 * parent walking in — so acting on it punishes the wrong students. What a
 * teacher can act on honestly during a window is: who never started, and who
 * has gone quiet.
 *
 * Sorted with those two first, for the same reason.
 */

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, EmptyState, PageHeader, Section, Spinner, Stat } from "@/components/ui";

export default function LiveMonitorPage() {
  return (
    <Shell requireRole="teacher">
      <LiveMonitor />
    </Shell>
  );
}

type LiveTest = {
  id: string;
  title: string;
  batch_name: string | null;
  state: string;
  closes_at: string;
  sitting_now: number;
  sat: number;
  expected: number;
};

type LiveStudent = {
  student_id: string;
  full_name: string;
  roll_number: string | null;
  status: "writing" | "idle" | "submitted" | "not started";
  answered: number;
  total: number;
  minutes_left: number | null;
  last_seen_seconds: number | null;
};

type Monitor = {
  test_id: string;
  title: string;
  state: string;
  closes_at: string;
  total_questions: number;
  writing: number;
  idle: number;
  submitted: number;
  not_started: number;
  students: LiveStudent[];
};

const TONE: Record<LiveStudent["status"], "green" | "amber" | "slate" | "red"> = {
  writing: "green",
  idle: "amber",
  submitted: "slate",
  "not started": "red",
};

function LiveMonitor() {
  const params = useSearchParams();
  const [testId, setTestId] = useState<string | null>(params.get("test"));

  const dashboard = useQuery({
    queryKey: ["institute-dashboard"],
    queryFn: () =>
      apiGet<{ live_now: LiveTest[]; upcoming: LiveTest[] }>("/institute/dashboard"),
    refetchInterval: 30_000,
  });

  const live = dashboard.data?.live_now ?? [];

  // Land on the running test without making anyone pick from a list of one.
  useEffect(() => {
    if (!testId && live.length > 0) setTestId(live[0].id);
  }, [testId, live]);

  const monitor = useQuery({
    queryKey: ["live-monitor", testId],
    queryFn: () => apiGet<Monitor>(`/institute/tests/${testId}/live`),
    enabled: !!testId,
    // Ten seconds. Any slower and "not started" is stale advice; any faster and
    // it is a poll loop for a screen nobody watches for more than an hour.
    refetchInterval: 10_000,
  });

  if (dashboard.isLoading) return <Spinner label="Looking for a running test…" />;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Assess"
        title="Live monitor"
        subtitle="Turnout while you can still act on it. Not invigilation."
      />

      {live.length === 0 && !testId ? (
        <EmptyState
          icon="monitor"
          title="No test is running"
          message="This screen fills in during a scheduled window. Until then there is nothing honest to show."
        />
      ) : (
        <>
          {live.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {live.map((t) => (
                <button
                  key={t.id}
                  onClick={() => setTestId(t.id)}
                  className={`rounded-xl border px-3 py-2 text-left text-sm transition ${
                    testId === t.id
                      ? "border-brand-400 bg-brand-50/60"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <span className="block font-medium text-slate-900">{t.title}</span>
                  <span className="block t-caption">{t.batch_name ?? "All batches"}</span>
                </button>
              ))}
            </div>
          )}

          {monitor.isLoading ? (
            <Spinner />
          ) : monitor.data ? (
            <>
              <div className="grid gap-3 sm:grid-cols-4">
                <Stat label="Writing" value={String(monitor.data.writing)} />
                <Stat
                  label="Gone quiet"
                  value={String(monitor.data.idle)}
                  sub="no ping for 2 minutes"
                />
                <Stat label="Submitted" value={String(monitor.data.submitted)} />
                <Stat
                  label="Never started"
                  value={String(monitor.data.not_started)}
                  sub="still reachable"
                />
              </div>

              <Section
                title={monitor.data.title}
                description={`Closes ${new Date(monitor.data.closes_at).toLocaleTimeString(
                  undefined,
                  { hour: "2-digit", minute: "2-digit" },
                )} · ${monitor.data.total_questions} questions · refreshes every 10 seconds`}
                variant="flush"
              >
                <div>
                  {monitor.data.students.map((s) => (
                    <div key={s.student_id} className="row">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-sm font-medium text-slate-900">
                            {s.full_name}
                          </span>
                          {s.roll_number && <span className="t-caption">{s.roll_number}</span>}
                          <Badge tone={TONE[s.status]}>{s.status}</Badge>
                        </div>
                        <div className="t-caption">
                          {s.status === "not started"
                            ? "has not opened the paper"
                            : `${s.answered} of ${s.total} answered`}
                          {s.minutes_left != null ? ` · ${s.minutes_left} min left` : ""}
                          {s.status === "idle" && s.last_seen_seconds != null
                            ? ` · last seen ${Math.round(s.last_seen_seconds / 60)} min ago`
                            : ""}
                        </div>
                      </div>
                      {s.total > 0 && s.status !== "not started" && (
                        <div className="hidden w-28 shrink-0 sm:block">
                          <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                            <div
                              className="h-full rounded-full bg-brand-500"
                              style={{
                                width: `${Math.min(100, (s.answered / s.total) * 100)}%`,
                              }}
                            />
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </Section>
            </>
          ) : null}
        </>
      )}
    </div>
  );
}
