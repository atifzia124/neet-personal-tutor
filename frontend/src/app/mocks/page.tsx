"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Badge, PageHeader, EmptyState } from "@/components/ui";

export default function MocksPage() {
  return (
    <Shell requireRole="student">
      <Mocks />
    </Shell>
  );
}

/** Per-question exam state, NTA-style. */
type QState = "not_visited" | "not_answered" | "answered" | "marked" | "answered_marked";

function Mocks() {
  const [attempt, setAttempt] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const mocks = useQuery({ queryKey: ["mocks"], queryFn: () => apiGet("/mocks") });
  const history = useQuery({ queryKey: ["mock-history"], queryFn: () => apiGet("/mock-attempts") });

  async function start(id: string) {
    setBusy(true);
    setError("");
    try {
      const a = await apiPost(`/mocks/${id}/start`);
      setAttempt(a);
      setResult(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to start");
    } finally {
      setBusy(false);
    }
  }

  if (attempt) {
    return (
      <ExamMode
        attempt={attempt}
        onSubmitted={(r) => {
          setResult(r);
          setAttempt(null);
          history.refetch();
        }}
        onExit={() => setAttempt(null)}
      />
    );
  }

  if (result) return <MockResult result={result} onBack={() => setResult(null)} />;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        title="Mock Tests"
        subtitle="Full NEET-pattern timed tests in a distraction-free exam interface — just like the real NTA screen."
      />
      {error && <p className="text-sm text-rose-600">{error}</p>}

      {mocks.isLoading ? (
        <Spinner />
      ) : mocks.data?.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {mocks.data.map((m: any) => (
            <div key={m.id} className="card card-hover flex flex-col">
              <div className="mb-1 flex items-center gap-2">
                <h2 className="font-semibold text-slate-900">{m.title}</h2>
                <Badge tone="purple">{m.mock_type}</Badge>
              </div>
              <p className="text-sm text-slate-500">
                {m.total_questions} questions · {m.duration_minutes} min · marking +4 / −{m.negative_marking}
              </p>
              <div className="mt-4 flex items-center gap-3">
                <button className="btn-primary" disabled={busy} onClick={() => start(m.id)}>
                  Start exam mode
                </button>
                <span className="text-xs text-slate-400">timer starts immediately</span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState icon="⏱️" title="No mocks available yet" message="Check back soon." />
      )}

      <div className="card">
        <h2 className="mb-3 font-semibold">Past attempts</h2>
        {history.data?.length ? (
          <ul className="space-y-2 text-sm">
            {history.data.map((h: any) => (
              <li key={h.id} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5">
                <span className="flex items-center gap-3">
                  <Badge tone="green">{h.correct} ✓</Badge>
                  <Badge tone="red">{h.incorrect} ✗</Badge>
                  <Badge>{h.unattempted} skipped</Badge>
                </span>
                <span className="font-bold text-slate-900">
                  {h.score}
                  <span className="font-normal text-slate-400">/{h.max_score}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-slate-500">No mock attempts yet — your scores will appear here.</p>
        )}
      </div>
    </div>
  );
}

/* ================================ EXAM MODE ================================ */

function ExamMode({
  attempt,
  onSubmitted,
  onExit,
}: {
  attempt: any;
  onSubmitted: (r: any) => void;
  onExit: () => void;
}) {
  const questions: any[] = attempt.questions;
  const [idx, setIdx] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string | null>>({});
  const [marked, setMarked] = useState<Set<string>>(new Set());
  const [visited, setVisited] = useState<Set<string>>(new Set([questions[0]?.id]));
  const [secondsLeft, setSecondsLeft] = useState(attempt.duration_minutes * 60);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const submittedRef = useRef(false);

  const q = questions[idx];

  const submit = useCallback(async () => {
    if (submittedRef.current) return;
    submittedRef.current = true;
    setSubmitting(true);
    try {
      const r = await apiPost(`/mock-attempts/${attempt.id}/submit`, {
        answers: questions.map((qq: any) => ({
          question_id: qq.id,
          selected_option_id: answers[qq.id] ?? null,
        })),
        time_used_seconds: attempt.duration_minutes * 60 - secondsLeft,
      });
      onSubmitted(r);
    } catch {
      submittedRef.current = false;
      setSubmitting(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answers, secondsLeft]);

  // countdown + auto-submit
  useEffect(() => {
    const t = setInterval(() => {
      setSecondsLeft((s) => {
        if (s <= 1) {
          clearInterval(t);
          submit();
          return 0;
        }
        return s - 1;
      });
    }, 1000);
    return () => clearInterval(t);
  }, [submit]);

  function goto(i: number) {
    const clamped = Math.max(0, Math.min(questions.length - 1, i));
    setIdx(clamped);
    setVisited((v) => new Set(v).add(questions[clamped].id));
    setPaletteOpen(false);
  }

  function stateOf(qq: any): QState {
    const answered = !!answers[qq.id];
    const isMarked = marked.has(qq.id);
    if (answered && isMarked) return "answered_marked";
    if (isMarked) return "marked";
    if (answered) return "answered";
    return visited.has(qq.id) ? "not_answered" : "not_visited";
  }

  const counts = questions.reduce(
    (acc: Record<QState, number>, qq: any) => {
      acc[stateOf(qq)]++;
      return acc;
    },
    { not_visited: 0, not_answered: 0, answered: 0, marked: 0, answered_marked: 0 }
  );

  const mm = Math.floor(secondsLeft / 60);
  const ss = secondsLeft % 60;
  const low = secondsLeft < 300;

  const paletteColors: Record<QState, string> = {
    not_visited: "border-slate-200 bg-white text-slate-500",
    not_answered: "border-rose-300 bg-rose-50 text-rose-600",
    answered: "border-emerald-300 bg-emerald-500 text-white",
    marked: "border-purple-300 bg-purple-500 text-white",
    answered_marked: "border-purple-300 bg-purple-500 text-white ring-2 ring-emerald-300",
  };

  const palette = (
    <div className="flex h-full flex-col">
      <div className="mb-3 grid grid-cols-2 gap-1.5 text-[11px] text-slate-500">
        <LegendDot className="bg-emerald-500" label={`Answered (${counts.answered + counts.answered_marked})`} />
        <LegendDot className="bg-rose-400" label={`Skipped (${counts.not_answered})`} />
        <LegendDot className="bg-purple-500" label={`Marked (${counts.marked + counts.answered_marked})`} />
        <LegendDot className="border border-slate-300 bg-white" label={`Not seen (${counts.not_visited})`} />
      </div>
      <div className="scrollbar-thin grid flex-1 auto-rows-min grid-cols-5 gap-1.5 overflow-y-auto pr-1">
        {questions.map((qq: any, i: number) => (
          <button
            key={qq.id}
            onClick={() => goto(i)}
            className={`grid h-9 w-full place-items-center rounded-lg border text-xs font-semibold transition ${paletteColors[stateOf(qq)]} ${
              i === idx ? "ring-2 ring-brand-400" : ""
            }`}
          >
            {i + 1}
          </button>
        ))}
      </div>
      <button className="btn-primary mt-3 w-full" disabled={submitting} onClick={() => setConfirming(true)}>
        Submit test
      </button>
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-[#f6f7fb]">
      {/* header */}
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2.5 md:px-6">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold text-slate-900">Mock Test — Exam Mode</div>
          <div className="text-xs text-slate-400">
            Question {idx + 1} of {questions.length}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div
            className={`rounded-xl px-3 py-1.5 font-mono text-sm font-bold tabular-nums ${
              low ? "animate-pulse bg-rose-50 text-rose-600 ring-1 ring-rose-200" : "bg-slate-100 text-slate-700"
            }`}
            title="Time remaining"
          >
            {String(mm).padStart(2, "0")}:{String(ss).padStart(2, "0")}
          </div>
          <button className="btn-ghost !px-3 lg:hidden" onClick={() => setPaletteOpen(!paletteOpen)}>
            {paletteOpen ? "Question" : "Palette"}
          </button>
          <button
            className="hidden text-xs text-slate-400 hover:text-rose-500 md:block"
            onClick={onExit}
            title="Abandon this attempt (answers are not saved)"
          >
            Exit
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* question area */}
        <div className={`scrollbar-thin min-w-0 flex-1 overflow-y-auto p-4 md:p-6 ${paletteOpen ? "hidden lg:block" : ""}`}>
          <div className="mx-auto max-w-2xl">
            <div className="card animate-fade-up" key={q.id}>
              <div className="mb-3 flex items-center gap-2">
                <span className="text-sm font-bold text-slate-400">Q{idx + 1}</span>
                <Badge tone="brand">{q.difficulty.replace("_", " ")}</Badge>
                <Badge>{q.q_type.replace(/_/g, " ")}</Badge>
                {marked.has(q.id) && <Badge tone="purple">marked for review</Badge>}
              </div>
              {q.passage && <p className="mb-3 rounded-xl bg-slate-50 p-3 text-sm leading-relaxed">{q.passage}</p>}
              <p className="mb-4 font-medium leading-relaxed text-slate-900">{q.stem}</p>
              <div className="space-y-2">
                {q.options.map((o: any) => {
                  const sel = answers[q.id] === o.id;
                  return (
                    <button
                      key={o.id}
                      onClick={() => setAnswers((a) => ({ ...a, [q.id]: sel ? null : o.id }))}
                      className={`flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left text-sm transition ${
                        sel
                          ? "border-brand-500 bg-brand-50 ring-1 ring-brand-200"
                          : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                      }`}
                    >
                      <span
                        className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-bold ${
                          sel ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-500"
                        }`}
                      >
                        {o.label}
                      </span>
                      <span className="pt-0.5">{o.text}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* action bar */}
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button className="btn-ghost" disabled={idx === 0} onClick={() => goto(idx - 1)}>
                ← Previous
              </button>
              <button
                className="btn-ghost"
                onClick={() => setAnswers((a) => ({ ...a, [q.id]: null }))}
                disabled={!answers[q.id]}
              >
                Clear response
              </button>
              <button
                className="btn-ghost"
                onClick={() => {
                  setMarked((m) => {
                    const next = new Set(m);
                    if (next.has(q.id)) next.delete(q.id);
                    else next.add(q.id);
                    return next;
                  });
                  goto(idx + 1);
                }}
              >
                {marked.has(q.id) ? "Unmark" : "Mark for review"} & next
              </button>
              <button className="btn-primary ml-auto" onClick={() => goto(idx + 1)} disabled={idx === questions.length - 1}>
                Save & next →
              </button>
            </div>
          </div>
        </div>

        {/* palette: desktop sidebar */}
        <aside className="hidden w-64 shrink-0 border-l border-slate-200 bg-white p-4 lg:block">{palette}</aside>
        {/* palette: mobile panel */}
        {paletteOpen && <div className="flex-1 bg-white p-4 lg:hidden">{palette}</div>}
      </div>

      {/* confirm modal */}
      {confirming && (
        <div className="fixed inset-0 z-[60] grid place-items-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <div className="card w-full max-w-sm animate-fade-up">
            <h3 className="text-lg font-bold text-slate-900">Submit test?</h3>
            <div className="my-4 space-y-1.5 text-sm text-slate-600">
              <div className="flex justify-between">
                <span>Answered</span>
                <b className="text-emerald-600">{counts.answered + counts.answered_marked}</b>
              </div>
              <div className="flex justify-between">
                <span>Marked for review</span>
                <b className="text-purple-600">{counts.marked + counts.answered_marked}</b>
              </div>
              <div className="flex justify-between">
                <span>Unanswered</span>
                <b className="text-rose-500">{counts.not_answered + counts.not_visited}</b>
              </div>
              <div className="flex justify-between">
                <span>Time left</span>
                <b>
                  {String(mm).padStart(2, "0")}:{String(ss).padStart(2, "0")}
                </b>
              </div>
            </div>
            <div className="flex gap-2">
              <button className="btn-ghost flex-1" onClick={() => setConfirming(false)} disabled={submitting}>
                Keep going
              </button>
              <button className="btn-primary flex-1" onClick={submit} disabled={submitting}>
                {submitting ? "Submitting…" : "Submit"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function LegendDot({ className, label }: { className: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={`h-2.5 w-2.5 rounded ${className}`} />
      {label}
    </span>
  );
}

/* ================================= RESULT ================================= */

function MockResult({ result, onBack }: { result: any; onBack: () => void }) {
  const pct = result.max_score ? Math.max(0, result.score) / result.max_score : 0;
  return (
    <div className="mx-auto max-w-xl space-y-4 animate-fade-up">
      <div className="card text-center">
        <div className="text-xs font-medium uppercase tracking-wider text-slate-400">Mock result</div>
        <div className="my-4 text-6xl font-bold tracking-tight text-brand-700">
          {result.score}
          <span className="text-2xl font-semibold text-slate-300">/{result.max_score}</span>
        </div>
        <div className="mx-auto mb-5 h-2 max-w-xs overflow-hidden rounded-full bg-slate-100">
          <div className="h-full rounded-full bg-brand-500" style={{ width: `${Math.round(pct * 100)}%` }} />
        </div>
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div className="rounded-xl bg-emerald-50 py-3">
            <div className="text-xl font-bold text-emerald-600">{result.correct}</div>
            correct
          </div>
          <div className="rounded-xl bg-rose-50 py-3">
            <div className="text-xl font-bold text-rose-600">{result.incorrect}</div>
            incorrect
          </div>
          <div className="rounded-xl bg-slate-50 py-3">
            <div className="text-xl font-bold text-slate-500">{result.unattempted}</div>
            skipped
          </div>
        </div>
        <div className="mt-4 space-y-2 text-left">
          {Object.entries(result.subject_breakdown || {}).map(([subj, b]: any) => (
            <div key={subj} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5 text-sm capitalize">
              <span className="font-medium">{subj}</span>
              <span className="text-slate-500">
                score {b.score} · {b.correct}✓ {b.incorrect}✗
              </span>
            </div>
          ))}
        </div>
        {result.incorrect > 0 && (
          <p className="mt-4 text-sm text-slate-500">
            Your {result.incorrect} wrong answer{result.incorrect > 1 ? "s were" : " was"} added to your{" "}
            <Link href="/notebook" className="font-medium text-brand-600 hover:underline">
              Error Notebook
            </Link>{" "}
            — fix them while they're fresh.
          </p>
        )}
        <div className="mt-5 flex justify-center gap-2">
          <button className="btn-ghost" onClick={onBack}>
            Back to mocks
          </button>
          <Link href="/notebook" className="btn-primary">
            Review mistakes
          </Link>
        </div>
      </div>
    </div>
  );
}
