"use client";

/**
 * The CBT behavioural report.
 *
 * Every simulator shows a score. This screen answers *why*, using signals that
 * only exist because the exam ran on a computer: how often the student changed
 * a committed answer and what it cost, how long they took to give up on a
 * question, where the clock actually went, and how far accuracy fell across
 * three hours of screen time.
 *
 * Design intent: findings first, numbers second. A chart a 17-year-old cannot
 * act on after a bad mock is decoration.
 */

import { Badge } from "./ui";

type Finding = {
  code: string;
  severity: "high" | "medium" | "low" | "good" | string;
  title: string;
  detail: string;
  drill: string;
};

export type CbtReportData = {
  mock_attempt_id: string;
  title?: string | null;
  generated_at: string;
  changes_total: number;
  changed_right_to_wrong: number;
  changed_wrong_to_right: number;
  changed_wrong_to_wrong: number;
  marks_delta_from_changes: number;
  avg_seconds_per_question: number | null;
  seconds_on_unanswered: number;
  avg_seconds_to_abandon: number | null;
  slowest_questions: { display_order: number; seconds: number; answered: boolean; correct: boolean }[];
  marked_total: number;
  marked_revisited: number;
  marked_left_unanswered: number;
  thrashed_questions: number;
  fatigue_blocks: {
    block: number;
    from_minute: number;
    to_minute: number;
    answered: number;
    correct: number;
    accuracy_pct: number | null;
  }[];
  section_pacing: {
    section: string;
    questions: number;
    answered: number;
    correct: number;
    seconds: number;
    accuracy_pct: number | null;
    avg_seconds: number | null;
  }[];
  focus_losses: number;
  palette_jumps: number;
  findings: Finding[];
  score?: number | null;
  guess_audit?: {
    guesses: number;
    correct: number;
    accuracy: number | null;
    marks_from_guessing: number;
    minutes_spent: number;
    verdict: { code: string; severity: string; title: string; detail: string } | null;
  } | null;
};

const SEVERITY: Record<string, { ring: string; dot: string; tone: string; label: string }> = {
  high: { ring: "border-rose-200 bg-rose-50/60", dot: "bg-rose-500", tone: "red", label: "costing you marks" },
  medium: { ring: "border-amber-200 bg-amber-50/60", dot: "bg-amber-500", tone: "amber", label: "worth fixing" },
  low: { ring: "border-slate-200 bg-slate-50", dot: "bg-slate-400", tone: "slate", label: "minor" },
  good: { ring: "border-emerald-200 bg-emerald-50/60", dot: "bg-emerald-500", tone: "green", label: "strength" },
};

const DRILL_LABEL: Record<string, string> = {
  commit: "Commit drill — answer once, no changes allowed",
  fast_skip: "Fast-skip drill — 20 seconds to decide attempt or skip",
  stamina: "Screen-stamina ladder — longer uninterrupted sessions",
  palette_discipline: "Marking-discipline drill — define what 'review' means to you",
  three_pass: "Three-pass trainer — sure, marked, guesses",
  pacing: "Section pacing drill — a clock per section",
  none: "",
};

function mmss(totalSeconds: number) {
  const m = Math.floor(totalSeconds / 60);
  const s = Math.round(totalSeconds % 60);
  return `${m}m ${String(s).padStart(2, "0")}s`;
}

export function CbtReport({ report }: { report: CbtReportData }) {
  const delta = report.marks_delta_from_changes;

  return (
    <div className="space-y-5">
      {/* ---------------- findings: the part that is actually actionable --------------- */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          What this attempt says about your exam technique
        </h2>
        {report.findings.map((f) => {
          const s = SEVERITY[f.severity] ?? SEVERITY.low;
          return (
            <div key={f.code} className={`rounded-2xl border p-4 ${s.ring}`}>
              <div className="mb-1.5 flex flex-wrap items-center gap-2">
                <span className={`h-2 w-2 shrink-0 rounded-full ${s.dot}`} />
                <h3 className="font-semibold text-slate-900">{f.title}</h3>
                <Badge tone={s.tone}>{s.label}</Badge>
              </div>
              <p className="text-sm leading-relaxed text-slate-600">{f.detail}</p>
              {DRILL_LABEL[f.drill] && (
                <p className="mt-2 text-xs font-medium text-slate-500">
                  Drill: {DRILL_LABEL[f.drill]}
                </p>
              )}
            </div>
          );
        })}
      </section>

      {/* ---------------- the answer-change ledger: the headline CBT metric ------------ */}
      <section className="card">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold text-slate-900">Answer-change ledger</h2>
          <span className="text-xs text-slate-400">
            one click to change an answer — on OMR it took an eraser
          </span>
        </div>

        {report.changes_total === 0 ? (
          <p className="mt-3 text-sm text-slate-500">
            You didn&apos;t change a single committed answer. That is unusually disciplined —
            most students change 8–15 in a full CBT mock.
          </p>
        ) : (
          <>
            <div className="mt-4 flex flex-wrap items-end gap-6">
              <div>
                <div
                  className={`text-4xl font-bold tracking-tight ${
                    delta < 0 ? "text-rose-600" : delta > 0 ? "text-emerald-600" : "text-slate-800"
                  }`}
                >
                  {delta > 0 ? "+" : ""}
                  {delta}
                </div>
                <div className="text-xs text-slate-500">net marks from changing answers</div>
              </div>
              <div className="flex gap-4 text-sm">
                <LedgerCell
                  value={report.changed_right_to_wrong}
                  label="right → wrong"
                  tone="text-rose-600"
                />
                <LedgerCell
                  value={report.changed_wrong_to_right}
                  label="wrong → right"
                  tone="text-emerald-600"
                />
                <LedgerCell
                  value={report.changed_wrong_to_wrong}
                  label="wrong → wrong"
                  tone="text-slate-500"
                />
              </div>
            </div>
            <div className="mt-4 flex h-2.5 overflow-hidden rounded-full bg-slate-100">
              <Segment n={report.changed_right_to_wrong} total={report.changes_total} className="bg-rose-500" />
              <Segment n={report.changed_wrong_to_right} total={report.changes_total} className="bg-emerald-500" />
              <Segment n={report.changed_wrong_to_wrong} total={report.changes_total} className="bg-slate-300" />
            </div>
          </>
        )}
      </section>

      {/* ---------------- what guessing cost on this paper ----------------------------- */}
      {report.guess_audit && report.guess_audit.guesses > 0 && (
        <section className="card">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="font-semibold text-slate-900">What guessing cost you</h2>
            <span className="text-xs text-slate-400">
              under +4/−1 you need 20% just to break even
            </span>
          </div>
          <div className="mt-4 flex flex-wrap items-end gap-6">
            <div>
              <div
                className={`text-4xl font-bold tracking-tight ${
                  report.guess_audit.marks_from_guessing < 0 ? "text-rose-600" : "text-emerald-600"
                }`}
              >
                {report.guess_audit.marks_from_guessing > 0 ? "+" : ""}
                {report.guess_audit.marks_from_guessing}
              </div>
              <div className="text-xs text-slate-500">net marks from guessing</div>
            </div>
            <div className="flex gap-4 text-sm">
              <LedgerCell value={report.guess_audit.guesses} label="guessed" tone="text-slate-700" />
              <LedgerCell
                value={report.guess_audit.correct}
                label="of them right"
                tone="text-emerald-600"
              />
              <LedgerCell
                value={report.guess_audit.minutes_spent}
                label="minutes spent"
                tone="text-slate-500"
              />
            </div>
          </div>
          {report.guess_audit.verdict && (
            <p className="mt-3 text-sm leading-relaxed text-slate-600">
              {report.guess_audit.verdict.detail}
            </p>
          )}
        </section>
      )}

      {/* ---------------- pacing ------------------------------------------------------- */}
      <section className="grid gap-4 sm:grid-cols-3">
        <MiniStat
          label="Avg per question"
          value={report.avg_seconds_per_question ? `${report.avg_seconds_per_question.toFixed(0)}s` : "—"}
          sub="across every question you opened"
        />
        <MiniStat
          label="Time to abandon"
          value={report.avg_seconds_to_abandon ? `${report.avg_seconds_to_abandon.toFixed(0)}s` : "—"}
          sub="before skipping — aim under 20s"
          alert={(report.avg_seconds_to_abandon ?? 0) > 90}
        />
        <MiniStat
          label="Dead time"
          value={mmss(report.seconds_on_unanswered)}
          sub="on questions you never answered"
          alert={report.seconds_on_unanswered > 600}
        />
      </section>

      {/* ---------------- fatigue curve ------------------------------------------------ */}
      {report.fatigue_blocks.some((b) => b.accuracy_pct !== null) && (
        <section className="card">
          <h2 className="font-semibold text-slate-900">Accuracy across the exam</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Three hours of screen reading is a different load from three hours of paper. A drop in
            the final blocks is stamina, not knowledge.
          </p>
          <div className="mt-4 flex h-32 items-end gap-2">
            {report.fatigue_blocks.map((b) => (
              <div key={b.block} className="flex flex-1 flex-col items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-600">
                  {b.accuracy_pct !== null ? `${b.accuracy_pct.toFixed(0)}%` : "—"}
                </span>
                <div className="flex w-full flex-1 items-end">
                  <div
                    className={`w-full rounded-t-lg ${
                      b.accuracy_pct === null
                        ? "bg-slate-100"
                        : b.accuracy_pct >= 60
                          ? "bg-emerald-400"
                          : b.accuracy_pct >= 40
                            ? "bg-amber-400"
                            : "bg-rose-400"
                    }`}
                    style={{ height: `${Math.max(4, b.accuracy_pct ?? 0)}%` }}
                  />
                </div>
                <span className="text-[10px] text-slate-400">
                  {b.from_minute}–{b.to_minute}m
                </span>
                <span className="text-[10px] text-slate-400">{b.answered} ans</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* ---------------- palette discipline + section pacing -------------------------- */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card">
          <h2 className="font-semibold text-slate-900">Palette discipline</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Five states and no pencil. Marking only helps if you come back.
          </p>
          <dl className="mt-3 space-y-2 text-sm">
            <Row label="Marked for review" value={report.marked_total} />
            <Row label="…came back to" value={report.marked_revisited} />
            <Row
              label="…never answered"
              value={report.marked_left_unanswered}
              alert={report.marked_left_unanswered >= 5}
            />
            <Row
              label="Revisited 3+ times, never answered"
              value={report.thrashed_questions}
              alert={report.thrashed_questions >= 4}
            />
            <Row label="Palette jumps" value={report.palette_jumps} />
            <Row label="Left the exam window" value={report.focus_losses} alert={report.focus_losses >= 3} />
          </dl>
        </section>

        <section className="card">
          <h2 className="font-semibold text-slate-900">Section pacing</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Unattempted questions cost more than wrong ones.
          </p>
          <div className="mt-3 space-y-2 text-sm">
            {report.section_pacing.map((s) => (
              <div key={s.section} className="rounded-xl bg-slate-50 px-3 py-2">
                <div className="flex items-center justify-between">
                  <span className="font-medium capitalize text-slate-700">{s.section}</span>
                  <span className="text-xs text-slate-500">
                    {s.answered}/{s.questions} attempted · {s.accuracy_pct ?? "—"}% acc
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full rounded-full ${
                      s.questions && s.answered / s.questions < 0.6 ? "bg-rose-400" : "bg-brand-500"
                    }`}
                    style={{ width: `${s.questions ? (100 * s.answered) / s.questions : 0}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* ---------------- where the clock went ----------------------------------------- */}
      {report.slowest_questions.length > 0 && (
        <section className="card">
          <h2 className="font-semibold text-slate-900">Where the clock went</h2>
          <div className="mt-3 space-y-1.5 text-sm">
            {report.slowest_questions.map((q) => (
              <div
                key={q.display_order}
                className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2"
              >
                <span className="font-medium text-slate-700">Q{q.display_order}</span>
                <span className="flex items-center gap-2">
                  <Badge tone={!q.answered ? "slate" : q.correct ? "green" : "red"}>
                    {!q.answered ? "never answered" : q.correct ? "correct" : "wrong"}
                  </Badge>
                  <span className="font-mono tabular-nums text-slate-500">{q.seconds}s</span>
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function LedgerCell({ value, label, tone }: { value: number; label: string; tone: string }) {
  return (
    <div>
      <div className={`text-xl font-bold ${tone}`}>{value}</div>
      <div className="text-[11px] text-slate-400">{label}</div>
    </div>
  );
}

function Segment({ n, total, className }: { n: number; total: number; className: string }) {
  if (!n || !total) return null;
  return <div className={className} style={{ width: `${(100 * n) / total}%` }} />;
}

function MiniStat({
  label,
  value,
  sub,
  alert,
}: {
  label: string;
  value: string;
  sub: string;
  alert?: boolean;
}) {
  return (
    <div className="card">
      <div className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div className={`mt-1 text-2xl font-bold ${alert ? "text-rose-600" : "text-slate-900"}`}>
        {value}
      </div>
      <div className="mt-0.5 text-xs text-slate-500">{sub}</div>
    </div>
  );
}

function Row({ label, value, alert }: { label: string; value: number; alert?: boolean }) {
  return (
    <div className="flex items-center justify-between">
      <dt className="text-slate-600">{label}</dt>
      <dd className={`font-semibold ${alert ? "text-rose-600" : "text-slate-800"}`}>{value}</dd>
    </div>
  );
}
