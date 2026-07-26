"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, api, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, PageHeader, BookmarkButton } from "@/components/ui";

export default function PracticePage() {
  return (
    <Shell requireRole="student">
      <Practice />
    </Shell>
  );
}

type Q = {
  id: string;
  stem: string;
  passage: string | null;
  difficulty: string;
  q_type: string;
  concept_id: string;
  estimated_seconds: number | null;
  options: { id: string; label: string; text: string }[];
};

function Practice() {
  const qc = useQueryClient();
  const [session, setSession] = useState<any>(null);
  const [q, setQ] = useState<Q | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);
  const [stats, setStats] = useState({ done: 0, correct: 0 });
  const [startedAt, setStartedAt] = useState(Date.now());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<any>(null);
  const [bmBusy, setBmBusy] = useState(false);

  const subjects = useQuery({ queryKey: ["subjects"], queryFn: () => apiGet("/content/subjects") });
  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: () => apiGet("/bookmarks") });
  const bookmarkedIds = new Set((bookmarks.data ?? []).map((b: any) => b.question_id));

  // Deep-link from Books/reader: /practice?concept=<id> auto-starts that concept.
  useEffect(() => {
    const cid = new URLSearchParams(window.location.search).get("concept");
    if (cid) start("concept", undefined, cid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function start(mode: string, subjectId?: string, conceptId?: string) {
    setError("");
    setBusy(true);
    try {
      const s = await apiPost("/practice/sessions", conceptId
        ? { mode: "concept", concept_id: conceptId }
        : { mode: subjectId ? "custom" : mode, subject_id: subjectId ?? null });
      setSession(s);
      setQ(s.question);
      setSelected(null);
      setResult(null);
      setSummary(null);
      setStats({ done: 0, correct: 0 });
      setStartedAt(Date.now());
      if (!s.question) setError("No questions available for this selection yet.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start session");
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!q || !session) return;
    setBusy(true);
    try {
      const time = Math.round((Date.now() - startedAt) / 1000);
      const r = await apiPost(`/practice/sessions/${session.id}/attempts`, {
        question_id: q.id,
        selected_option_id: selected,
        time_taken_seconds: time,
      });
      setResult(r);
      setStats((s) => ({ done: s.done + 1, correct: s.correct + (r.is_correct ? 1 : 0) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit");
    } finally {
      setBusy(false);
    }
  }

  function next() {
    if (!result?.next_question) return finish();
    setQ(result.next_question);
    setSelected(null);
    setResult(null);
    setStartedAt(Date.now());
  }

  async function finish() {
    if (!session) return;
    const s = await apiPost(`/practice/sessions/${session.id}/complete`);
    setSummary(s);
    setSession(null);
    setQ(null);
    qc.invalidateQueries({ queryKey: ["weekly"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  }

  async function toggleBookmark() {
    if (!q) return;
    setBmBusy(true);
    try {
      await api(`/bookmarks/${q.id}`, { method: "PUT" });
      await bookmarks.refetch();
    } finally {
      setBmBusy(false);
    }
  }

  /* ---------------- summary ---------------- */
  if (summary) {
    const pct = summary.question_count ? Math.round((summary.correct_count / summary.question_count) * 100) : 0;
    return (
      <div className="mx-auto max-w-lg animate-fade-up">
        <div className="card text-center">
          <div className="mb-1 text-4xl">{pct >= 80 ? "" : pct >= 50 ? "" : ""}</div>
          <h1 className="text-xl font-bold text-slate-900">Session complete</h1>
          <div className="my-6 grid grid-cols-3 gap-4">
            <div>
              <div className="text-3xl font-bold text-slate-900">{summary.question_count}</div>
              <div className="text-xs text-slate-500">questions</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-emerald-600">{summary.correct_count}</div>
              <div className="text-xs text-slate-500">correct</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-slate-900">{pct}%</div>
              <div className="text-xs text-slate-500">accuracy</div>
            </div>
          </div>
          {summary.question_count - summary.correct_count > 0 && (
            <p className="mb-4 text-sm text-slate-500">
              {summary.question_count - summary.correct_count} mistake(s) saved to your{" "}
              <Link href="/notebook" className="font-medium text-brand-600 hover:underline">
                Error Notebook
              </Link>
              .
            </p>
          )}
          <div className="flex justify-center gap-2">
            <button className="btn-primary" onClick={() => setSummary(null)}>
              Practice more
            </button>
            <Link href="/today" className="btn-ghost">
              Dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  /* ---------------- lobby ---------------- */
  if (!session || !q) {
    return (
      <div className="space-y-6 animate-fade-up">
        <PageHeader
          eyebrow="Practise"
          title="Practice"
          subtitle="Questions tuned to your mastery — they get harder as you get better."
        />
        {error && <p className="text-sm text-rose-600">{error}</p>}
        <div className="card card-hover bg-gradient-to-br from-white to-brand-50/60">
          <h2 className="mb-1 font-semibold text-slate-900">Let AI decide</h2>
          <p className="mb-4 text-sm text-slate-500">
            Targets your weakest concepts first and tunes difficulty to your current mastery.
          </p>
          <button className="btn-primary" disabled={busy} onClick={() => start("adaptive")}>
            {busy ? "Starting…" : "Start adaptive session"}
          </button>
        </div>
        <div className="card">
          <h2 className="mb-3 font-semibold">Or pick a subject</h2>
          <div className="flex flex-wrap gap-2">
            {subjects.data?.map((s: any) => (
              <button key={s.id} className="btn-ghost capitalize" disabled={busy} onClick={() => start("custom", s.id)}>
                {s.name}
                {s.branch !== "not_applicable" ? ` · ${s.branch}` : ""}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  /* ---------------- question ---------------- */
  return (
    <div className="mx-auto max-w-2xl space-y-4 animate-fade-up">
      <div className="flex items-center justify-between text-sm text-slate-500">
        <span className="flex items-center gap-2">
          <Badge tone="brand">Q{stats.done + (result ? 0 : 1)}</Badge>
          <span>
            {stats.correct}/{stats.done} correct
          </span>
        </span>
        <button className="font-medium text-brand-600 hover:underline" onClick={finish}>
          End session
        </button>
      </div>

      <div className="card" key={q.id}>
        <div className="mb-3 flex items-center gap-2">
          <Badge tone="brand">{q.difficulty.replace("_", " ")}</Badge>
          <Badge>{q.q_type.replace(/_/g, " ")}</Badge>
          {q.estimated_seconds && <span className="text-xs text-slate-400">~{q.estimated_seconds}s</span>}
          <div className="ml-auto">
            <BookmarkButton bookmarked={bookmarkedIds.has(q.id)} onToggle={toggleBookmark} busy={bmBusy} />
          </div>
        </div>
        {q.passage && <p className="mb-3 rounded-xl bg-slate-50 p-3 text-sm leading-relaxed">{q.passage}</p>}
        <p className="mb-4 font-medium leading-relaxed text-slate-900">{q.stem}</p>
        <div className="space-y-2">
          {q.options.map((o) => {
            const isSel = selected === o.id;
            const isCorrect = result && o.id === result.correct_option_id;
            const isWrongPick = result && isSel && !result.is_correct;
            return (
              <button
                key={o.id}
                disabled={!!result}
                onClick={() => setSelected(o.id)}
                className={`flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left text-sm transition ${
                  isCorrect
                    ? "border-emerald-400 bg-emerald-50"
                    : isWrongPick
                      ? "border-rose-400 bg-rose-50"
                      : isSel
                        ? "border-brand-500 bg-brand-50 ring-1 ring-brand-200"
                        : "border-slate-200 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <span
                  className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-bold ${
                    isSel || isCorrect ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-500"
                  } ${isCorrect ? "!bg-emerald-500" : ""} ${isWrongPick ? "!bg-rose-500 text-white" : ""}`}
                >
                  {o.label}
                </span>
                <span className="pt-0.5">{o.text}</span>
              </button>
            );
          })}
        </div>

        {result && (
          <div className={`mt-4 rounded-xl p-4 text-sm ${result.is_correct ? "bg-emerald-50" : "bg-amber-50"}`}>
            <div className="mb-1 flex flex-wrap items-center gap-2 font-semibold">
              {result.is_correct ? "✅ Correct" : "❌ Not quite"}
              {result.is_likely_guess && <Badge tone="amber">guess detected</Badge>}
              {result.misconception && <Badge tone="red">{result.misconception}</Badge>}
            </div>
            <p className="leading-relaxed text-slate-700">{result.feedback}</p>
          </div>
        )}

        <div className="mt-4 flex justify-end gap-2">
          {!result ? (
            <button className="btn-primary" disabled={!selected || busy} onClick={submit}>
              {busy ? "Checking…" : "Submit"}
            </button>
          ) : (
            <button className="btn-primary" onClick={next}>
              {result.next_question ? "Next question →" : "Finish"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
