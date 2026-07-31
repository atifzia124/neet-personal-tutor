"use client";

/**
 * Solutions — the paper back, question by question.
 *
 * The report tells a student *how* they lost marks: answer changes, pacing,
 * guesses. This tells them *what* they got wrong, which is the part they
 * actually sit down with.
 *
 * Two choices worth defending:
 *
 * **It opens on the wrong answers.** Nobody reviews ninety questions. A student
 * given the whole paper scrolls for a minute and closes it; a student given
 * their eleven mistakes reads all eleven. The full paper is one tap away for
 * anyone who wants it.
 *
 * **Every option carries its reason, not just the right one.** "B is correct"
 * teaches nothing about why they chose C. The per-distractor rationale is the
 * difference between a mark sheet and a lesson — and where the bank has none,
 * the row says so rather than padding it with a restatement of the stem.
 */

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Badge,
  EmptyState,
  PageHeader,
  Section,
  Spinner,
  Stat,
  Tabs,
} from "@/components/ui";

export default function SolutionsPage() {
  return (
    <Shell requireRole="student">
      <Solutions />
    </Shell>
  );
}

type Option = {
  label: string;
  text: string;
  is_correct: boolean;
  chose_it: boolean;
  rationale: string | null;
};

type SolutionQuestion = {
  display_order: number;
  stem: string;
  options: Option[];
  explanation: string | null;
  outcome: "correct" | "wrong" | "skipped";
  seconds: number | null;
  changed: boolean;
};

type Data = {
  attempt_id: string;
  correct: number;
  wrong: number;
  skipped: number;
  questions: SolutionQuestion[];
};

type Report = { mock_attempt_id: string; title: string | null; generated_at: string };

function Solutions() {
  const params = useSearchParams();
  const [attemptId, setAttemptId] = useState<string | null>(params.get("attempt"));
  const [filter, setFilter] = useState<"wrong" | "skipped" | "all">("wrong");

  const reports = useQuery({
    queryKey: ["cbt-reports"],
    queryFn: () => apiGet<Report[]>("/reports"),
  });

  const chosen = attemptId ?? reports.data?.[0]?.mock_attempt_id ?? null;

  const data = useQuery({
    queryKey: ["solutions", chosen],
    queryFn: () => apiGet<Data>(`/exam/attempts/${chosen}/solutions`),
    enabled: !!chosen,
  });

  if (reports.isLoading) return <Spinner label="Finding your papers…" />;

  if (!reports.data?.length)
    return (
      <EmptyState
        icon="read"
        title="No finished papers yet"
        message="Sit a paper and its solutions unlock the moment you submit."
      />
    );

  const rows = (data.data?.questions ?? []).filter((q) =>
    filter === "all" ? true : q.outcome === filter,
  );

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Practise"
        title="Solutions"
        subtitle="What you got wrong, and why your option was tempting."
      />

      {reports.data.length > 1 && (
        <select
          className="input max-w-md"
          value={chosen ?? ""}
          onChange={(e) => setAttemptId(e.target.value)}
        >
          {reports.data.map((r) => (
            <option key={r.mock_attempt_id} value={r.mock_attempt_id}>
              {r.title ?? "Paper"} ·{" "}
              {new Date(r.generated_at).toLocaleDateString(undefined, {
                day: "numeric",
                month: "short",
              })}
            </option>
          ))}
        </select>
      )}

      {data.isLoading ? (
        <Spinner />
      ) : data.data ? (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Correct" value={String(data.data.correct)} />
            <Stat label="Wrong" value={String(data.data.wrong)} sub="worth −1 each" />
            <Stat label="Skipped" value={String(data.data.skipped)} sub="worth 0" />
          </div>

          <Tabs
            value={filter}
            onChange={setFilter}
            tabs={[
              { key: "wrong", label: `Wrong (${data.data.wrong})` },
              { key: "skipped", label: `Skipped (${data.data.skipped})` },
              { key: "all", label: `Everything (${data.data.questions.length})` },
            ]}
          />

          {rows.length === 0 ? (
            <EmptyState
              icon="check"
              title={filter === "wrong" ? "Nothing wrong on this paper" : "Nothing skipped"}
              message="Switch to Everything to read the paper through."
            />
          ) : (
            <div className="space-y-3">
              {rows.map((q) => (
                <QuestionCard key={q.display_order} q={q} />
              ))}
            </div>
          )}

          <div className="t-caption">
            Want to fix the topics behind these?{" "}
            <Link href="/weak-areas" className="link-action">
              Weak areas
            </Link>
          </div>
        </>
      ) : (
        <EmptyState
          icon="read"
          title="Solutions are not available"
          message="They unlock once a paper is submitted."
        />
      )}
    </div>
  );
}

function QuestionCard({ q }: { q: SolutionQuestion }) {
  const tone =
    q.outcome === "correct" ? "green" : q.outcome === "wrong" ? "red" : "amber";
  return (
    <Section variant="flush">
      <div className="space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs tabular-nums text-slate-400">Q{q.display_order}</span>
          <Badge tone={tone}>{q.outcome}</Badge>
          {q.changed && <Badge tone="amber">you changed your answer</Badge>}
          {q.seconds != null && <span className="t-caption">{q.seconds}s</span>}
        </div>

        <p className="text-sm leading-relaxed text-slate-900">{q.stem}</p>

        <div className="space-y-1.5">
          {q.options.map((o) => {
            const style = o.is_correct
              ? "border-success-300 bg-success-50/60"
              : o.chose_it
              ? "border-danger-300 bg-danger-50/60"
              : "border-slate-200 bg-white";
            return (
              <div key={o.label} className={`rounded-lg border px-3 py-2 text-sm ${style}`}>
                <div className="flex items-start gap-2">
                  <span className="font-medium text-slate-600">{o.label}</span>
                  <span className="min-w-0 flex-1 text-slate-800">{o.text}</span>
                  {o.is_correct && <Badge tone="green">correct</Badge>}
                  {o.chose_it && !o.is_correct && <Badge tone="red">you</Badge>}
                </div>
                {/* The reason a wrong option was tempting is the whole lesson.
                    Shown for the one they picked and for the right answer; the
                    other two would be noise. */}
                {o.rationale && (o.chose_it || o.is_correct) && (
                  <p className="mt-1.5 pl-6 text-xs leading-relaxed text-slate-600">
                    {o.rationale}
                  </p>
                )}
              </div>
            );
          })}
        </div>

        {q.explanation && (
          <div className="rounded-xl bg-slate-50 px-3 py-2 text-sm leading-relaxed text-slate-700">
            {q.explanation}
          </div>
        )}
      </div>
    </Section>
  );
}
