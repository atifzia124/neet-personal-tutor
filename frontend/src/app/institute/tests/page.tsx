"use client";

/**
 * Test Series — every scheduled paper in the institute, in one list.
 *
 * The per-batch view already exists inside a batch, and it is the right place
 * to *create* a test. This is the right place to answer a different question:
 * "what have we set this month, and did anyone actually sit it?"
 *
 * Turnout is the column that leads, ahead of the average. A batch average of
 * 402 across nine of forty students is not a batch average, and a screen that
 * prints it without the denominator is lying by omission.
 */

import Link from "next/link";
import { useQueries, useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, EmptyState, PageHeader, Section, Spinner } from "@/components/ui";

export default function TestSeriesPage() {
  return (
    <Shell requireRole="teacher">
      <TestSeries />
    </Shell>
  );
}

type Batch = { id: string; name: string; student_count: number };

type BatchTest = {
  id: string;
  title: string;
  status: string;
  state: string;
  opens_at: string;
  closes_at: string;
  duration_minutes: number;
  total_questions: number | null;
  sat_count: number;
};

function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function TestSeries() {
  const batches = useQuery({
    queryKey: ["institute-batches"],
    queryFn: () => apiGet<Batch[]>("/institute/batches"),
  });

  const lists = useQueries({
    queries: (batches.data ?? []).map((b) => ({
      queryKey: ["batch-tests", b.id],
      queryFn: () => apiGet<BatchTest[]>(`/institute/batches/${b.id}/tests`),
    })),
  });

  if (batches.isLoading) return <Spinner label="Loading your test series…" />;
  const all = (batches.data ?? []).flatMap((b, i) =>
    (lists[i]?.data ?? []).map((t) => ({ ...t, batch: b })),
  );

  if (!batches.data?.length)
    return (
      <EmptyState
        icon="monitor"
        title="No batches yet"
        message="Create a batch first — a scheduled test always belongs to one."
      />
    );

  const live = all.filter((t) => t.state === "live");
  const upcoming = all
    .filter((t) => t.state === "upcoming")
    .sort((a, b) => a.opens_at.localeCompare(b.opens_at));
  const closed = all
    .filter((t) => t.state === "closed")
    .sort((a, b) => b.opens_at.localeCompare(a.opens_at));

  const group = (
    title: string,
    description: string,
    rows: typeof all,
    tone: "green" | "brand" | "slate",
  ) =>
    rows.length > 0 && (
      <Section title={title} description={description} variant="flush">
        <div>
          {rows.map((t) => {
            const turnout =
              t.batch.student_count > 0 ? t.sat_count / t.batch.student_count : null;
            return (
              <div key={t.id} className="row">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-900">
                      {t.title}
                    </span>
                    <Badge tone={tone}>{t.state}</Badge>
                    {turnout !== null && turnout < 0.7 && t.state === "closed" && (
                      <Badge tone="amber">low turnout</Badge>
                    )}
                  </div>
                  <div className="t-caption">
                    {t.batch.name} · {t.total_questions ?? "—"} questions ·{" "}
                    {t.duration_minutes} min · {when(t.opens_at)}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="t-caption tabular-nums">
                    {t.sat_count} of {t.batch.student_count} sat
                  </span>
                  {t.state === "live" && (
                    <Link className="link-action text-xs" href={`/institute/live?test=${t.id}`}>
                      Watch
                    </Link>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </Section>
    );

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Assess"
        title="Test series"
        subtitle="Everything you have scheduled."
      />

      {all.length === 0 ? (
        <EmptyState
          icon="monitor"
          title="Nothing scheduled yet"
          message="Open a batch, go to Tests, and pick where the questions come from."
        />
      ) : (
        <>
          {group("Running now", "Watch turnout while you can still act on it.", live, "green")}
          {group("Coming up", "Published and waiting for the window to open.", upcoming, "brand")}
          {group("Finished", "Sorted newest first.", closed, "slate")}
        </>
      )}
    </div>
  );
}
