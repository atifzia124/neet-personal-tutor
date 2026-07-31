"use client";

/**
 * Weak Areas — a destination, not a tab.
 *
 * This was buried inside Progress, which is the screen a student opens to feel
 * something rather than to do something. Weakness deserves its own place
 * because the correct response to it is an action, and the action is one tap
 * from here: a paper built from exactly these chapters.
 *
 * **Ranked by marks at risk, never by accuracy.** A chapter worth 4 marks at
 * 40% and one worth 20 marks at 60% are not the same problem, and an
 * accuracy-ordered list sends a student to the wrong one every single time.
 * That is the whole argument for this screen existing.
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Badge,
  Callout,
  EmptyState,
  PageHeader,
  Section,
  Spinner,
  Stat,
} from "@/components/ui";

export default function WeakAreasPage() {
  return (
    <Shell requireRole="student">
      <WeakAreas />
    </Shell>
  );
}

type Chapter = {
  chapter_id?: string;
  chapter?: string;
  title?: string;
  ncert_class?: string;
  weightage_marks?: number;
  accuracy?: number | null;
  attempted?: number;
  marks_at_risk?: number;
};

type Data = { chapters: Chapter[]; total_marks_at_risk: number };

/** Below this many attempts, an accuracy is noise dressed as a diagnosis. */
const ENOUGH_ATTEMPTS = 10;

function WeakAreas() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const q = useQuery({
    queryKey: ["weak-areas"],
    queryFn: () => apiGet<Data>("/weak-areas"),
  });

  async function targetedPaper() {
    setBusy(true);
    setError("");
    try {
      await apiPost("/papers/targeted", {});
      router.push("/exams");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not build that paper — try the Exams page.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (q.isLoading) return <Spinner label="Working out what to fix…" />;
  const rows = (q.data?.chapters ?? []).filter((c) => (c.marks_at_risk ?? 0) > 0);

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Track"
        title="Weak areas"
        subtitle="Ordered by what fixing it is worth."
      />

      {error && <Callout tone="danger">{error}</Callout>}

      {rows.length === 0 ? (
        <EmptyState
          icon="target"
          title="Nothing to show yet"
          message="Answer a few chapters' worth of questions and this fills in. It needs evidence before it will name a weakness."
        />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <Stat
              label="Marks at risk"
              value={`~${q.data?.total_marks_at_risk ?? 0}`}
              sub="across every weighted chapter"
            />
            <div className="card flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-sm font-medium text-slate-900">Fix the top of this list</div>
                <p className="t-caption">A paper drawn from exactly these chapters.</p>
              </div>
              <button className="btn-primary shrink-0 text-sm" disabled={busy} onClick={targetedPaper}>
                {busy ? "Building…" : "Build it"}
              </button>
            </div>
          </div>

          <Section
            title="Where the marks are going"
            description="What each chapter would cost you if the paper went the way your practice has."
            variant="flush"
          >
            <div>
              {rows.map((c, i) => {
                const thin = (c.attempted ?? 0) < ENOUGH_ATTEMPTS;
                const pct = c.accuracy != null ? Math.round(c.accuracy * 100) : null;
                return (
                  <div key={c.chapter_id ?? i} className="row">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">
                          {c.chapter ?? c.title ?? "—"}
                        </span>
                        {c.weightage_marks != null && (
                          <Badge>~{c.weightage_marks} marks in NEET</Badge>
                        )}
                      </div>
                      <div className="t-caption">
                        {/* Withheld, not caveated. A percentage from four
                            answers reads as a fact about the student. */}
                        {thin
                          ? `only ${c.attempted ?? 0} answered — too few to judge`
                          : `${pct}% correct over ${c.attempted} questions`}
                      </div>
                    </div>
                    {c.marks_at_risk != null && (
                      <Badge tone={c.marks_at_risk >= 8 ? "red" : "amber"}>
                        ~{Math.round(c.marks_at_risk)} marks
                      </Badge>
                    )}
                  </div>
                );
              })}
            </div>
          </Section>

        </>
      )}
    </div>
  );
}
