"use client";

/**
 * CBT Mode — the NEET computer-based-test simulator.
 *
 * NEET-UG moves to CBT from 2027. The gap between "a timed mock with a question
 * palette" and "a simulator" is where the credibility is, so this screen is
 * deliberately faithful rather than convenient:
 *
 *  - **Selecting an option does not save it.** As in the real NTA interface you
 *    must press *Save & Next*. Navigating away discards the selection. This is
 *    the single most common way students lose marks on their first CBT, and a
 *    friendlier simulator would train the wrong habit.
 *  - **The clock is the server's.** The countdown here is decoration; every sync
 *    snaps it back to the authoritative value and the server auto-submits when
 *    it runs out.
 *  - **Nothing is kept only in the browser.** Answers and interactions are
 *    synced continuously, so a refresh, crash or dead battery resumes exactly
 *    where the student left off.
 *  - **Device realism.** The content column is locked to exam-centre screen
 *    width, copy/paste and the context menu are disabled, and leaving the window
 *    is recorded rather than silently ignored.
 *  - **No difficulty labels, no explanations, no hints.** The real paper tells
 *    you nothing.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Callout, EmptyState, Icon, PageHeader, Section, Spinner } from "@/components/ui";
import { CbtReport, CbtReportData } from "@/components/CbtReport";

export default function ExamPage() {
  return (
    <Shell requireRole="student">
      <Cbt />
    </Shell>
  );
}

/* =============================== types =============================== */

type Option = { id: string; label: string; text: string };
type ExamQuestion = {
  id: string;
  display_order: number;
  section_key: string | null;
  q_type: string;
  stem: string;
  passage: string | null;
  options: Option[];
};
type Pattern = {
  id: string;
  code: string;
  label: string;
  mode: string;
  duration_minutes: number;
  total_questions: number;
  total_marks: number;
  marks_correct: number;
  marks_incorrect: number;
  sections: { key: string; label: string; subject: string | null; question_count: number | null }[];
  navigation: Record<string, any>;
  is_provisional: boolean;
  is_default: boolean;
  source_note: string | null;
};
type AnswerState = {
  question_id: string;
  selected_option_id: string | null;
  palette_state: string;
};
type Attempt = {
  id: string;
  title: string;
  status: string;
  pattern: Pattern | null;
  navigation: Record<string, any>;
  questions: ExamQuestion[];
  state: AnswerState[];
  remaining_seconds: number;
  duration_minutes: number;
  resumed: boolean;
};
type Action = {
  event_type: string;
  question_id?: string | null;
  option_id?: string | null;
  section_key?: string | null;
  client_elapsed_ms?: number;
  dwell_ms?: number;
  payload?: Record<string, any> | null;
};

type Phase = "loading" | "launcher" | "instructions" | "running" | "result" | "report";

/* ============================== container ============================ */

function Cbt() {
  const [phase, setPhase] = useState<Phase>("loading");
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [pendingStart, setPendingStart] = useState<{ mockId: string; patternCode: string } | null>(null);
  const [result, setResult] = useState<any>(null);
  const [report, setReport] = useState<CbtReportData | null>(null);
  const [error, setError] = useState("");

  // Resume is checked before anything else is offered: a student who lost their
  // connection mid-exam should not be shown a launcher.
  useEffect(() => {
    let cancelled = false;
    apiGet<Attempt | null>("/exam/attempts/active")
      .then((active) => {
        if (cancelled) return;
        if (active && active.status === "in_progress") {
          setAttempt(active);
          setPhase("running");
        } else {
          setPhase("launcher");
        }
      })
      .catch(() => !cancelled && setPhase("launcher"));
    return () => {
      cancelled = true;
    };
  }, []);

  const finish = useCallback(async (attemptId: string, res: any) => {
    setResult(res);
    setAttempt(null);
    setPhase("result");
    try {
      setReport(await apiGet<CbtReportData>(`/exam/attempts/${attemptId}/report`));
    } catch {
      setReport(null);
    }
  }, []);

  if (phase === "loading") return <Spinner label="Checking for an exam in progress…" />;

  if (phase === "running" && attempt)
    return <ExamRunner attempt={attempt} onFinished={(r) => finish(attempt.id, r)} />;

  if (phase === "instructions" && pendingStart)
    return (
      <Instructions
        mockId={pendingStart.mockId}
        patternCode={pendingStart.patternCode}
        onCancel={() => setPhase("launcher")}
        onStarted={(a) => {
          setAttempt(a);
          setPhase("running");
        }}
      />
    );

  const back = () => {
    setResult(null);
    setReport(null);
    setPhase("launcher");
  };

  if (phase === "result") return <ResultView result={result} report={report} onBack={back} />;

  // Re-opening a past report: the score is already in the history list, so this
  // view shows only the diagnosis.
  if (phase === "report" && report)
    return (
      <div className="animate-fade-up mx-auto max-w-3xl space-y-5">
        <PageHeader
          eyebrow="Practise · Exams"
          title={report.title ?? "CBT report"}
          action={
            <button className="btn-ghost" onClick={back}>
              Back
            </button>
          }
        />
        <CbtReport report={report} />
      </div>
    );

  return (
    <Launcher
      error={error}
      onError={setError}
      onOpenReport={(r) => {
        setReport(r);
        setPhase("report");
      }}
      onLaunch={(mockId, patternCode) => {
        setPendingStart({ mockId, patternCode });
        setPhase("instructions");
      }}
    />
  );
}

/* =============================== launcher ============================ */

function Launcher({
  onLaunch,
  onOpenReport,
  error,
  onError,
}: {
  onLaunch: (mockId: string, patternCode: string) => void;
  onOpenReport: (report: CbtReportData) => void;
  error: string;
  onError: (e: string) => void;
}) {
  const patterns = useQuery({ queryKey: ["exam-patterns"], queryFn: () => apiGet<Pattern[]>("/exam/patterns") });
  const mocks = useQuery({ queryKey: ["mocks"], queryFn: () => apiGet<any[]>("/mocks") });
  const reports = useQuery({ queryKey: ["cbt-reports"], queryFn: () => apiGet<CbtReportData[]>("/exam/reports") });
  // Inherited from the old Mock Tests page when it folded into this one — a
  // student's score history must survive the merge.
  const history = useQuery({ queryKey: ["mock-history"], queryFn: () => apiGet<any[]>("/mock-attempts") });
  const reportByAttempt = new Map((reports.data ?? []).map((r) => [r.mock_attempt_id, r]));

  const [patternCode, setPatternCode] = useState<string>("");
  const active = patterns.data?.find((p) => p.code === patternCode) ?? patterns.data?.find((p) => p.is_default);

  useEffect(() => {
    if (!patternCode && patterns.data?.length) {
      setPatternCode((patterns.data.find((p) => p.is_default) ?? patterns.data[0]).code);
    }
  }, [patterns.data, patternCode]);

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Practise"
        title="Exams"
        subtitle="NEET-UG moves to computer-based testing. This is the exam interface — the same rules, the same palette, and the same trap where selecting an option isn't the same as saving it."
      />

      {error && <Callout tone="danger">{error}</Callout>}

      {/* ---- pattern selector: the blueprint is config, and we say so ---- */}
      <Section
        title="Exam pattern"
        description="The blueprint is versioned configuration, not hard-coded — so a change from NTA is a settings change."
        action={active?.is_provisional ? <Badge tone="amber">provisional</Badge> : undefined}
      >
        {patterns.isLoading ? (
          <Spinner />
        ) : (
          <>
            <div className="grid gap-2 sm:grid-cols-2">
              {patterns.data?.map((p) => {
                const on = active?.code === p.code;
                return (
                  <button
                    key={p.code}
                    onClick={() => setPatternCode(p.code)}
                    aria-pressed={on}
                    className={`rounded-xl border px-3.5 py-3 text-left transition ${
                      on
                        ? "border-brand-500 bg-brand-50/70 ring-1 ring-brand-200"
                        : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    <div className="text-sm font-medium text-slate-900">{p.label}</div>
                    <div className="mt-0.5 t-caption">
                      {p.total_questions} Q · {p.duration_minutes} min · +{p.marks_correct}/
                      {p.marks_incorrect} · {p.mode.toUpperCase()}
                    </div>
                  </button>
                );
              })}
            </div>
            {active?.source_note && (
              <p className="mt-3 rounded-xl bg-warning-50 px-3.5 py-2.5 text-xs leading-relaxed text-warning-700 ring-1 ring-inset ring-warning-200/70">
                {active.source_note}
              </p>
            )}
          </>
        )}
      </Section>

      {/* ---- papers ---- */}
      <Section title="Available papers" variant="plain">
        {mocks.isLoading ? (
          <Spinner />
        ) : mocks.data?.length ? (
          <div className="grid gap-4 md:grid-cols-2">
            {mocks.data.map((m: any) => (
              <div key={m.id} className="card card-hover flex flex-col">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="t-heading">{m.title}</h3>
                  <Badge tone="purple">{m.mock_type}</Badge>
                </div>
                <p className="mt-1 t-caption">
                  {m.total_questions} questions · delivered under{" "}
                  {active?.label ?? "the default pattern"}
                </p>
                <div className="mt-4 flex items-center gap-3">
                  <button
                    className="btn-primary"
                    onClick={() => {
                      onError("");
                      onLaunch(m.id, active?.code ?? "");
                    }}
                  >
                    Start
                    <Icon name="arrowRight" size={15} />
                  </button>
                  <span className="text-xs text-slate-400">instructions screen first</span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState icon="monitor" title="No papers available yet" message="Check back soon." />
        )}
      </Section>

      {/* ---- past attempts: technique should improve across attempts ---- */}
      {!!history.data?.length && (
        <Section
          title="Past attempts"
          description="Exam technique is a skill with a learning curve — these sit side by side on purpose."
          variant="flush"
        >
          <div>
            {history.data.map((h: any) => {
              const report = reportByAttempt.get(h.id);
              return (
                <div key={h.id} className="row">
                  <div className="flex min-w-0 items-center gap-2.5">
                    <span className="text-sm font-semibold tabular-nums text-slate-900">
                      {h.score}
                      <span className="font-normal text-slate-400">/{h.max_score}</span>
                    </span>
                    <span className="hidden gap-1.5 sm:flex">
                      <Badge tone="green">{h.correct} correct</Badge>
                      <Badge tone="red">{h.incorrect} wrong</Badge>
                      <Badge>{h.unattempted} skipped</Badge>
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {report && (
                      <Badge tone={report.marks_delta_from_changes < 0 ? "red" : "green"}>
                        changes {report.marks_delta_from_changes > 0 ? "+" : ""}
                        {report.marks_delta_from_changes}
                      </Badge>
                    )}
                    {report && (
                      <button
                        className="link-action text-xs"
                        onClick={() => onOpenReport(report)}
                        type="button"
                      >
                        Report
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </Section>
      )}
    </div>
  );
}

/* ============================= instructions ========================== */

function Instructions({
  mockId,
  patternCode,
  onCancel,
  onStarted,
}: {
  mockId: string;
  patternCode: string;
  onCancel: () => void;
  onStarted: (a: Attempt) => void;
}) {
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function begin() {
    setBusy(true);
    setError("");
    try {
      const attempt = await apiPost<Attempt>(`/exam/mocks/${mockId}/start`, {
        pattern_code: patternCode || null,
        client_meta: {
          viewport: `${window.innerWidth}x${window.innerHeight}`,
          screen: `${window.screen?.width}x${window.screen?.height}`,
          ua: navigator.userAgent.slice(0, 200),
        },
      });
      onStarted(attempt);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the exam");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4 animate-fade-up">
      <PageHeader
        title="General instructions"
        subtitle="The real exam shows this screen before the clock starts. Read it once properly — the rules below are where first-time CBT candidates lose marks."
      />

      <div className="card space-y-4 text-sm leading-relaxed text-slate-700">
        <Rule n={1} title="Selecting an option does not save it">
          You must press <b>Save &amp; Next</b>. If you select an option and then jump to another
          question through the palette, <b>your selection is discarded</b>. This is the most common
          first-CBT mistake and it is faithfully reproduced here.
        </Rule>
        <Rule n={2} title="The question palette has five states">
          Not visited (grey) · Not answered (red) · Answered (green) · Marked for review (purple) ·
          Answered &amp; marked (purple with a green tick). An <b>answered and marked</b> question{" "}
          <b>is still counted</b> for evaluation.
        </Rule>
        <Rule n={3} title="You cannot see the whole paper at once">
          There is no flipping through pages. Decide question by question, and use the palette —
          not memory — to plan your review pass.
        </Rule>
        <Rule n={4} title="Rough work is on paper">
          The centre gives you sheets. Keep one beside you now: transcribing values from screen to
          sheet and back is a skill, and the errors it causes are real marks.
        </Rule>
        <Rule n={5} title="The clock is authoritative and does not pause">
          Closing the tab does not stop it. If time runs out, the paper is submitted automatically
          with whatever you have saved.
        </Rule>
        <Rule n={6} title="Everything you do is recorded">
          Navigation, revisits and answer changes are logged so you get a behavioural report
          afterwards. That report is the point of practising here.
        </Rule>
      </div>

      {error && <p className="text-sm text-rose-600">{error}</p>}

      <label className="card flex cursor-pointer items-start gap-3 text-sm">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(e) => setAgreed(e.target.checked)}
          className="mt-0.5 h-4 w-4 accent-brand-600"
        />
        <span className="text-slate-700">
          I have read the instructions, I have a rough sheet and pen beside me, and I am ready to
          sit an uninterrupted timed paper.
        </span>
      </label>

      <div className="flex gap-2">
        <button className="btn-ghost" onClick={onCancel} disabled={busy}>
          Back
        </button>
        <button className="btn-primary flex-1" disabled={!agreed || busy} onClick={begin}>
          {busy ? "Starting…" : "Begin exam — the clock starts now"}
        </button>
      </div>
    </div>
  );
}

function Rule({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-slate-100 text-xs font-bold text-slate-500">
        {n}
      </span>
      <div>
        <div className="font-semibold text-slate-900">{title}</div>
        <p className="mt-0.5 text-slate-600">{children}</p>
      </div>
    </div>
  );
}

/* ============================== the runner =========================== */

function ExamRunner({
  attempt,
  onFinished,
}: {
  attempt: Attempt;
  onFinished: (result: any) => void;
}) {
  const questions = attempt.questions;
  const nav = attempt.navigation ?? {};
  const sections = attempt.pattern?.sections ?? [];

  const [idx, setIdx] = useState(0);
  // `saved` is what the server has. `pending` is the on-screen selection that
  // has NOT been committed — exactly as the real interface behaves.
  const [saved, setSaved] = useState<Record<string, string | null>>(() =>
    Object.fromEntries(attempt.state.map((s) => [s.question_id, s.selected_option_id]))
  );
  const [marked, setMarked] = useState<Set<string>>(
    () =>
      new Set(
        attempt.state
          .filter((s) => s.palette_state === "marked" || s.palette_state === "answered_marked")
          .map((s) => s.question_id)
      )
  );
  const [visited, setVisited] = useState<Set<string>>(
    () => new Set(attempt.state.filter((s) => s.palette_state !== "not_visited").map((s) => s.question_id))
  );
  const [pending, setPending] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(attempt.remaining_seconds);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paperOpen, setPaperOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);

  const q = questions[idx];
  const startedAtRef = useRef(Date.now() - (attempt.duration_minutes * 60 - attempt.remaining_seconds) * 1000);
  const enteredAtRef = useRef(Date.now());
  const queueRef = useRef<Action[]>([]);
  const submittedRef = useRef(false);
  const warnedRef = useRef<Set<number>>(new Set());

  const elapsedMs = () => Date.now() - startedAtRef.current;

  const push = useCallback((action: Action) => {
    queueRef.current.push({ ...action, client_elapsed_ms: Math.max(0, elapsedMs()) });
  }, []);

  /* ---------------------------- server sync ---------------------------- */
  const flush = useCallback(async () => {
    if (submittedRef.current) return;
    const batch = queueRef.current.splice(0, queueRef.current.length);
    try {
      const res = await apiPost<{ remaining_seconds: number; auto_submitted: boolean }>(
        `/exam/attempts/${attempt.id}/sync`,
        { actions: batch.length ? batch : [{ event_type: "heartbeat" }] }
      );
      // The server's clock wins — always.
      setRemaining(res.remaining_seconds);
      if (res.auto_submitted && !submittedRef.current) {
        submittedRef.current = true;
        const result = await apiPost(`/exam/attempts/${attempt.id}/submit`);
        onFinished(result);
      }
    } catch {
      // Put the batch back: a bad network must not silently eat exam work.
      queueRef.current.unshift(...batch);
    }
  }, [attempt.id, onFinished]);

  useEffect(() => {
    const every = (nav.autosave_seconds ?? 10) * 1000;
    const t = setInterval(flush, every);
    return () => clearInterval(t);
  }, [flush, nav.autosave_seconds]);

  /* ------------------------------ countdown ---------------------------- */
  useEffect(() => {
    const t = setInterval(() => setRemaining((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const mins = Math.ceil(remaining / 60);
    const marks: number[] = nav.warn_minutes_remaining ?? [30, 10, 5];
    if (marks.includes(mins) && !warnedRef.current.has(mins) && remaining > 0) {
      warnedRef.current.add(mins);
      setWarning(`${mins} minutes remaining`);
      setTimeout(() => setWarning(null), 5000);
    }
  }, [remaining, nav.warn_minutes_remaining]);

  const submit = useCallback(
    async (reason: "manual" | "expired") => {
      if (submittedRef.current) return;
      submittedRef.current = true;
      setSubmitting(true);
      push({ event_type: "submit_requested", payload: { reason } });
      try {
        const batch = queueRef.current.splice(0, queueRef.current.length);
        if (batch.length) {
          await apiPost(`/exam/attempts/${attempt.id}/sync`, { actions: batch });
        }
        const result = await apiPost(`/exam/attempts/${attempt.id}/submit`);
        onFinished(result);
      } catch {
        submittedRef.current = false;
        setSubmitting(false);
      }
    },
    [attempt.id, onFinished, push]
  );

  useEffect(() => {
    if (remaining <= 0 && !submittedRef.current) submit("expired");
  }, [remaining, submit]);

  /* --------------------------- exam hardening -------------------------- */
  useEffect(() => {
    const blockCopy = (e: Event) => nav.block_copy_paste !== false && e.preventDefault();
    const blockMenu = (e: Event) => nav.block_context_menu !== false && e.preventDefault();
    const onVisibility = () => {
      // Leaving the window is a habit that costs marks in a hall where there is
      // nowhere to go. Record it rather than pretend it didn't happen.
      push({ event_type: document.hidden ? "focus_lost" : "focus_regained" });
      if (!document.hidden) flush();
    };
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    document.addEventListener("copy", blockCopy);
    document.addEventListener("cut", blockCopy);
    document.addEventListener("paste", blockCopy);
    document.addEventListener("contextmenu", blockMenu);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      document.removeEventListener("copy", blockCopy);
      document.removeEventListener("cut", blockCopy);
      document.removeEventListener("paste", blockCopy);
      document.removeEventListener("contextmenu", blockMenu);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [push, flush, nav.block_copy_paste, nav.block_context_menu]);

  /* ----------------------------- navigation ---------------------------- */
  const goto = useCallback(
    (next: number, viaPalette = false) => {
      const clamped = Math.max(0, Math.min(questions.length - 1, next));
      if (clamped === idx) return;
      push({
        event_type: "question_left",
        question_id: questions[idx].id,
        dwell_ms: Date.now() - enteredAtRef.current,
      });
      if (viaPalette) push({ event_type: "palette_jump", question_id: questions[clamped].id });
      const target = questions[clamped];
      push({
        event_type: "question_viewed",
        question_id: target.id,
        section_key: target.section_key,
      });
      enteredAtRef.current = Date.now();
      setIdx(clamped);
      setPending(null); // unsaved selections are discarded, as in the real interface
      setVisited((v) => new Set(v).add(target.id));
      setPaletteOpen(false);
      setPaperOpen(false);
    },
    [idx, questions, push]
  );

  // Record the opening view of the first question exactly once.
  useEffect(() => {
    if (questions.length) {
      push({
        event_type: "question_viewed",
        question_id: questions[0].id,
        section_key: questions[0].section_key,
      });
      setVisited((v) => new Set(v).add(questions[0].id));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function saveAnswer(alsoMark: boolean) {
    if (!q) return;
    const choice = pending ?? saved[q.id] ?? null;
    if (choice) {
      const changed = saved[q.id] != null && saved[q.id] !== choice;
      push({
        event_type: changed ? "answer_changed" : "answer_saved",
        question_id: q.id,
        option_id: choice,
        section_key: q.section_key,
        payload: changed ? { from_option_id: saved[q.id] } : null,
      });
      setSaved((s) => ({ ...s, [q.id]: choice }));
    }
    if (alsoMark) {
      push({ event_type: "marked_for_review", question_id: q.id });
      setMarked((m) => new Set(m).add(q.id));
    }
    setPending(null);
    if (idx < questions.length - 1) goto(idx + 1);
    else flush();
  }

  function clearResponse() {
    if (!q) return;
    push({ event_type: "answer_cleared", question_id: q.id });
    setSaved((s) => ({ ...s, [q.id]: null }));
    setPending(null);
  }

  function toggleMark() {
    if (!q) return;
    const isMarked = marked.has(q.id);
    push({ event_type: isMarked ? "unmarked" : "marked_for_review", question_id: q.id });
    setMarked((m) => {
      const next = new Set(m);
      if (isMarked) next.delete(q.id);
      else next.add(q.id);
      return next;
    });
  }

  /* ------------------------------- palette ----------------------------- */
  type QState = "not_visited" | "not_answered" | "answered" | "marked" | "answered_marked";
  const stateOf = useCallback(
    (question: ExamQuestion): QState => {
      const isAnswered = !!saved[question.id];
      const isMarked = marked.has(question.id);
      if (isAnswered && isMarked) return "answered_marked";
      if (isMarked) return "marked";
      if (isAnswered) return "answered";
      return visited.has(question.id) ? "not_answered" : "not_visited";
    },
    [saved, marked, visited]
  );

  const counts = useMemo(() => {
    const acc: Record<QState, number> = {
      not_visited: 0,
      not_answered: 0,
      answered: 0,
      marked: 0,
      answered_marked: 0,
    };
    questions.forEach((qq) => acc[stateOf(qq)]++);
    return acc;
  }, [questions, stateOf]);

  const activeSection = q?.section_key ?? null;
  const sectionQuestions = useMemo(
    () =>
      sections.length
        ? questions.filter((qq) => qq.section_key === activeSection)
        : questions,
    [questions, sections.length, activeSection]
  );

  const mm = Math.floor(remaining / 60);
  const ss = remaining % 60;
  const low = remaining < 300;
  const maxWidth = nav.lock_viewport_width ? `${nav.lock_viewport_width}px` : undefined;

  const PALETTE_CLASS: Record<QState, string> = {
    not_visited: "border-slate-300 bg-white text-slate-500",
    not_answered: "border-rose-400 bg-rose-500 text-white",
    answered: "border-emerald-500 bg-emerald-500 text-white",
    marked: "border-purple-500 bg-purple-600 text-white",
    answered_marked: "border-purple-500 bg-purple-600 text-white ring-2 ring-emerald-400",
  };

  const palette = (
    <div className="flex h-full flex-col">
      <div className="mb-3 grid grid-cols-1 gap-1 text-[11px] text-slate-600">
        <Legend className="bg-emerald-500" label={`Answered (${counts.answered})`} />
        <Legend className="bg-rose-500" label={`Not answered (${counts.not_answered})`} />
        <Legend className="bg-purple-600" label={`Marked for review (${counts.marked})`} />
        <Legend
          className="bg-purple-600 ring-2 ring-emerald-400"
          label={`Answered & marked (${counts.answered_marked})`}
        />
        <Legend className="border border-slate-300 bg-white" label={`Not visited (${counts.not_visited})`} />
      </div>
      <div className="scrollbar-thin grid flex-1 auto-rows-min grid-cols-5 gap-1.5 overflow-y-auto pr-1">
        {sectionQuestions.map((qq) => {
          const i = questions.indexOf(qq);
          return (
            <button
              key={qq.id}
              onClick={() => goto(i, true)}
              className={`grid h-9 w-full place-items-center rounded-lg border text-xs font-semibold transition ${PALETTE_CLASS[stateOf(qq)]} ${
                i === idx ? "ring-2 ring-brand-400 ring-offset-1" : ""
              }`}
            >
              {qq.display_order}
            </button>
          );
        })}
      </div>
      <div className="mt-3 space-y-2">
        {nav.allow_question_paper_view !== false && (
          <button className="btn-ghost w-full !text-xs" onClick={() => setPaperOpen(true)}>
            Question paper
          </button>
        )}
        <button className="btn-primary w-full" disabled={submitting} onClick={() => setConfirming(true)}>
          Submit
        </button>
      </div>
    </div>
  );

  if (!q) return <Spinner label="Loading paper…" />;

  return (
    <div className="fixed inset-0 z-50 flex select-none flex-col bg-[#eef1f6]">
      {/* ------------------------------- header ------------------------------ */}
      <header className="flex items-center justify-between gap-3 border-b border-slate-300 bg-white px-4 py-2 md:px-6">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold text-slate-900">{attempt.title}</div>
          <div className="text-[11px] text-slate-500">
            {attempt.pattern?.label ?? "CBT"}
            {attempt.pattern?.is_provisional ? " · provisional pattern" : ""}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div
            className={`rounded-lg px-3 py-1.5 font-mono text-sm font-bold tabular-nums ${
              low
                ? "animate-pulse bg-rose-600 text-white"
                : "bg-slate-900 text-white"
            }`}
            title="Time remaining (server-authoritative)"
          >
            {String(mm).padStart(2, "0")}:{String(ss).padStart(2, "0")}
          </div>
          <button className="btn-ghost !px-3 !text-xs lg:hidden" onClick={() => setPaletteOpen(!paletteOpen)}>
            {paletteOpen ? "Question" : "Palette"}
          </button>
        </div>
      </header>

      {/* ------------------------------ sections ----------------------------- */}
      {sections.length > 1 && (
        <div className="flex gap-1 overflow-x-auto border-b border-slate-300 bg-white px-4 py-1.5 md:px-6">
          {sections.map((s) => {
            const first = questions.findIndex((qq) => qq.section_key === s.key);
            if (first === -1) return null;
            return (
              <button
                key={s.key}
                onClick={() => goto(first, true)}
                className={`whitespace-nowrap rounded-t-lg px-3 py-1.5 text-xs font-semibold transition ${
                  activeSection === s.key
                    ? "bg-brand-600 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {s.label}
              </button>
            );
          })}
        </div>
      )}

      {warning && (
        <div className="bg-amber-500 px-4 py-1.5 text-center text-sm font-semibold text-white">
          {warning}
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        {/* --------------------------- question area ------------------------- */}
        <div
          className={`scrollbar-thin min-w-0 flex-1 overflow-y-auto p-4 md:p-6 ${
            paletteOpen ? "hidden lg:block" : ""
          }`}
        >
          <div className="mx-auto" style={{ maxWidth }}>
            <div className="rounded-xl border border-slate-300 bg-white p-5">
              <div className="mb-3 flex items-center justify-between border-b border-slate-200 pb-2">
                <span className="text-sm font-bold text-slate-700">
                  Question {q.display_order}
                </span>
                <span className="text-[11px] text-slate-400">
                  +{attempt.pattern?.marks_correct ?? 4} / {attempt.pattern?.marks_incorrect ?? -1}
                </span>
              </div>

              {q.passage && (
                <p className="mb-3 rounded-lg bg-slate-50 p-3 text-sm leading-relaxed text-slate-700">
                  {q.passage}
                </p>
              )}
              <p className="mb-4 leading-relaxed text-slate-900">{q.stem}</p>

              <div className="space-y-2">
                {q.options.map((o) => {
                  const isPending = pending === o.id;
                  const isSaved = pending === null && saved[q.id] === o.id;
                  const on = isPending || isSaved;
                  return (
                    <button
                      key={o.id}
                      onClick={() => setPending(isPending ? null : o.id)}
                      className={`flex w-full items-start gap-3 rounded-lg border px-4 py-2.5 text-left text-sm transition ${
                        on
                          ? "border-brand-500 bg-brand-50"
                          : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                      }`}
                    >
                      <span
                        className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border text-[11px] font-bold ${
                          on ? "border-brand-600 bg-brand-600 text-white" : "border-slate-300 text-slate-500"
                        }`}
                      >
                        {o.label}
                      </span>
                      <span className="pt-px">{o.text}</span>
                    </button>
                  );
                })}
              </div>

              {pending && pending !== saved[q.id] && (
                <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200/60">
                  Not saved yet — press <b>Save &amp; Next</b>. Navigating away will discard this
                  selection, exactly as in the real exam.
                </p>
              )}
            </div>

            {/* ------------------------- action bar -------------------------- */}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button className="btn-ghost !text-xs" disabled={idx === 0} onClick={() => goto(idx - 1)}>
                ← Previous
              </button>
              {nav.allow_clear_response !== false && (
                <button
                  className="btn-ghost !text-xs"
                  onClick={clearResponse}
                  disabled={!saved[q.id] && !pending}
                >
                  Clear response
                </button>
              )}
              {nav.allow_mark_for_review !== false && (
                <>
                  <button className="btn-ghost !text-xs" onClick={toggleMark}>
                    {marked.has(q.id) ? "Unmark review" : "Mark for review"}
                  </button>
                  <button className="btn-ghost !text-xs" onClick={() => saveAnswer(true)}>
                    Save &amp; mark for review
                  </button>
                </>
              )}
              <button className="btn-primary ml-auto !text-xs" onClick={() => saveAnswer(false)}>
                Save &amp; Next →
              </button>
            </div>
          </div>
        </div>

        <aside className="hidden w-64 shrink-0 border-l border-slate-300 bg-white p-4 lg:block">
          {palette}
        </aside>
        {paletteOpen && <div className="flex-1 bg-white p-4 lg:hidden">{palette}</div>}
      </div>

      {/* --------------------------- question paper -------------------------- */}
      {paperOpen && (
        <Modal onClose={() => setPaperOpen(false)} title="Question paper">
          <ul className="scrollbar-thin max-h-[60vh] space-y-1.5 overflow-y-auto text-sm">
            {questions.map((qq, i) => (
              <li key={qq.id}>
                <button
                  onClick={() => goto(i, true)}
                  className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-slate-50"
                >
                  <span className={`mt-0.5 h-2.5 w-2.5 shrink-0 rounded ${PALETTE_CLASS[stateOf(qq)]}`} />
                  <span className="text-slate-700">
                    <b className="mr-1">Q{qq.display_order}.</b>
                    {qq.stem.slice(0, 110)}
                    {qq.stem.length > 110 ? "…" : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Modal>
      )}

      {/* ------------------------------ confirm ------------------------------ */}
      {confirming && (
        <Modal onClose={() => setConfirming(false)} title="Submit the paper?">
          <div className="space-y-1.5 text-sm text-slate-600">
            <SummaryRow label="Answered" value={counts.answered + counts.answered_marked} tone="text-emerald-600" />
            <SummaryRow label="Not answered" value={counts.not_answered} tone="text-rose-600" />
            <SummaryRow label="Marked for review" value={counts.marked + counts.answered_marked} tone="text-purple-600" />
            <SummaryRow label="Not visited" value={counts.not_visited} tone="text-slate-500" />
            <SummaryRow
              label="Time left"
              value={`${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`}
              tone="text-slate-800"
            />
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Answered &amp; marked questions are counted. Unsaved selections are not.
          </p>
          <div className="mt-4 flex gap-2">
            <button className="btn-ghost flex-1" onClick={() => setConfirming(false)} disabled={submitting}>
              Keep going
            </button>
            <button className="btn-primary flex-1" onClick={() => submit("manual")} disabled={submitting}>
              {submitting ? "Submitting…" : "Submit"}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Legend({ className, label }: { className: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={`h-3 w-3 shrink-0 rounded ${className}`} />
      {label}
    </span>
  );
}

function SummaryRow({ label, value, tone }: { label: string; value: number | string; tone: string }) {
  return (
    <div className="flex justify-between">
      <span>{label}</span>
      <b className={tone}>{value}</b>
    </div>
  );
}

function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: React.ReactNode;
  onClose: () => void;
}) {
  return (
    <div className="fixed inset-0 z-[60] grid place-items-center bg-slate-900/50 p-4 backdrop-blur-sm">
      <div className="card w-full max-w-lg animate-fade-up">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-lg font-bold text-slate-900">{title}</h3>
          <button className="text-slate-400 hover:text-slate-600" onClick={onClose}>
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/* =============================== result ============================== */

function ResultView({
  result,
  report,
  onBack,
}: {
  result: any;
  report: CbtReportData | null;
  onBack: () => void;
}) {
  return (
    <div className="mx-auto max-w-3xl space-y-5 animate-fade-up">
      <div className="card text-center">
        {result?.auto_submitted && (
          <div className="mb-3 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800 ring-1 ring-amber-200/60">
            Time expired — the paper was submitted automatically with your saved answers.
          </div>
        )}
        <div className="text-xs font-medium uppercase tracking-wider text-slate-400">CBT result</div>
        <div className="my-3 text-6xl font-bold tracking-tight text-brand-700">
          {result?.score}
          <span className="text-2xl font-semibold text-slate-300">/{result?.max_score}</span>
        </div>
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div className="rounded-xl bg-emerald-50 py-3">
            <div className="text-xl font-bold text-emerald-600">{result?.correct}</div>
            correct
          </div>
          <div className="rounded-xl bg-rose-50 py-3">
            <div className="text-xl font-bold text-rose-600">{result?.incorrect}</div>
            incorrect
          </div>
          <div className="rounded-xl bg-slate-50 py-3">
            <div className="text-xl font-bold text-slate-500">{result?.unattempted}</div>
            unattempted
          </div>
        </div>
        <p className="mt-4 text-sm text-slate-500">
          The score is the least interesting thing here. Read the report below — it is the part that
          changes your next attempt.
        </p>
      </div>

      {report ? <CbtReport report={report} /> : <Spinner label="Building your report…" />}

      <div className="flex justify-center gap-2 pb-6">
        <button className="btn-ghost" onClick={onBack}>
          Back to CBT mode
        </button>
        <Link href="/notebook" className="btn-primary">
          Review mistakes
        </Link>
      </div>
    </div>
  );
}
