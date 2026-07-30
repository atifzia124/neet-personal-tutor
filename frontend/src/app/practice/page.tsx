"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, api, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, PageHeader, BookmarkButton, Spinner } from "@/components/ui";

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
  const [lastConfidence, setLastConfidence] = useState<"sure" | "unsure" | null>(null);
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

  async function start(mode: string, subjectId?: string, conceptId?: string, chapterId?: string) {
    setError("");
    setBusy(true);
    try {
      const s = await apiPost("/practice/sessions", conceptId
        ? { mode: "concept", concept_id: conceptId }
        : chapterId
        ? { mode: "chapter", chapter_id: chapterId }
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

  /**
   * `confidence` is asked BEFORE the answer is revealed, which is the only
   * moment it means anything. It splits every attempt four ways, and the
   * quadrant that matters most is sure-and-wrong: the student believes
   * something false and has no idea. That is invisible inside an accuracy
   * percentage, and it is the highest-value signal the product collects.
   *
   * Mapped onto the 1-5 `self_confidence` scale the API already accepts:
   * "sure" = 5, "unsure" = 2. The evaluator treats <= 2 as low confidence.
   */
  async function submit(confidence: "sure" | "unsure") {
    if (!q || !session) return;
    setBusy(true);
    setLastConfidence(confidence);
    try {
      const time = Math.round((Date.now() - startedAt) / 1000);
      const r = await apiPost(`/practice/sessions/${session.id}/attempts`, {
        question_id: q.id,
        selected_option_id: selected,
        time_taken_seconds: time,
        self_confidence: confidence === "sure" ? 5 : 2,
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
    setLastConfidence(null);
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
        <ChapterPicker
          busy={busy}
          subjects={subjects.data ?? []}
          onPickSubject={(id) => start("custom", id)}
          onPickChapter={(id) => start("chapter", undefined, undefined, id)}
        />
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
              {result.is_correct ? "Correct" : "Not quite"}
              {lastConfidence === "sure" && !result.is_correct && (
                <Badge tone="red">you were sure — worth a proper look</Badge>
              )}
              {lastConfidence === "unsure" && result.is_correct && (
                <Badge tone="amber">right, but unsure — not solid yet</Badge>
              )}
              {result.is_likely_guess && <Badge tone="amber">guess detected</Badge>}
              {result.misconception && <Badge tone="red">{result.misconception}</Badge>}
            </div>
            <p className="leading-relaxed text-slate-700">{result.feedback}</p>
          </div>
        )}

        <div className="mt-4 flex justify-end gap-2">
          {!result ? (
            <div className="flex w-full flex-wrap items-center justify-end gap-2">
              <span className="mr-auto text-xs text-slate-400">
                How sure are you? This is what makes your report useful.
              </span>
              <button
                className="btn-ghost"
                disabled={!selected || busy}
                onClick={() => submit("unsure")}
                title="You picked one, but you're not confident"
              >
                Not sure
              </button>
              <button
                className="btn-primary"
                disabled={!selected || busy}
                onClick={() => submit("sure")}
                title="You're confident this is right"
              >
                {busy ? "Checking…" : "I'm sure"}
              </button>
            </div>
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

/* ---------------- chapter picker ---------------- */

type PractiseChapter = {
  id: string;
  title: string;
  subject: string;
  branch: string;
  ncert_class: string;
  chapter_number: number | null;
  unit_number: number | null;
  unit_title: string | null;
  weightage_marks: number | null;
  question_count: number;
  attempted: number;
  accuracy: number | null;
};

const CLASS_LABEL: Record<string, string> = { class_11: "Class 11", class_12: "Class 12" };
const BRANCH_LABEL: Record<string, string> = { botany: "Botany", zoology: "Zoology" };

/** A chapter with fewer than this many questions can't sustain a full session. */
const THIN_BANK = 50;

const ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];

type UnitGroup = { key: string; number: number | null; title: string | null; chapters: PractiseChapter[] };
type ClassGroup = { key: string; label: string; units: UnitGroup[] };
type SubjectGroup = { key: string; label: string; classes: ClassGroup[]; sections: PractiseChapter[] };

/**
 * Groups the syllabus the way NCERT does: subject, then class, then unit.
 *
 * Not by Botany/Zoology. That split belongs to the NEET *paper* — two
 * 45-question sections — and has no counterpart in Physics or Chemistry, so a
 * UI built on it would need rebuilding the day a second subject arrives. Units
 * are the heading the textbook, the syllabus document and students all share,
 * and every NCERT science subject has them.
 *
 * Nothing here names a subject or a unit. The server sends them already sorted
 * (subject, Class 11 before Class 12, unit, chapter), so adding Physics is a
 * content change with no code change.
 */
function groupSyllabus(chapters: PractiseChapter[]): SubjectGroup[] {
  const subjects: SubjectGroup[] = [];
  for (const c of chapters) {
    let subject = subjects.find((s) => s.key === c.subject);
    if (!subject) {
      subject = { key: c.subject, label: c.subject, classes: [], sections: [] };
      subjects.push(subject);
    }
    subject.sections.push(c);

    let cls = subject.classes.find((x) => x.key === c.ncert_class);
    if (!cls) {
      cls = { key: c.ncert_class, label: CLASS_LABEL[c.ncert_class] ?? c.ncert_class, units: [] };
      subject.classes.push(cls);
    }

    // Chapters with no unit mapped yet collect under one "unplaced" group
    // rather than each spawning a heading of their own.
    const unitKey = c.unit_number == null ? "none" : String(c.unit_number);
    let unit = cls.units.find((u) => u.key === unitKey);
    if (!unit) {
      unit = { key: unitKey, number: c.unit_number, title: c.unit_title, chapters: [] };
      cls.units.push(unit);
    }
    unit.chapters.push(c);
  }
  for (const s of subjects) s.classes.sort((a, b) => a.key.localeCompare(b.key));
  return subjects;
}

function ChapterPicker({
  busy,
  subjects,
  onPickSubject,
  onPickChapter,
}: {
  busy: boolean;
  subjects: any[];
  onPickSubject: (id: string) => void;
  onPickChapter: (id: string) => void;
}) {
  const chapters = useQuery<PractiseChapter[]>({
    queryKey: ["practice-chapters"],
    queryFn: () => apiGet("/practice/chapters"),
  });

  if (chapters.isLoading) {
    return (
      <div className="card">
        <Spinner label="Loading chapters" />
      </div>
    );
  }

  const groups = groupSyllabus(chapters.data ?? []);

  return (
    <div className="space-y-6">
      {groups.map((subject) => {
        const questions = subject.sections.reduce((n, c) => n + c.question_count, 0);
        // The NEET paper sections that make up this subject, if it has any.
        // Biology is delivered as Botany + Zoology, so mixed practice over one
        // of them is still worth offering — as a secondary control, not as the
        // way the syllabus is laid out.
        const sections = [...new Set(subject.sections.map((c) => c.branch))]
          .filter((b) => b !== "not_applicable")
          .map((branch) => ({
            branch,
            label: BRANCH_LABEL[branch] ?? branch,
            id: subjects.find((s) => s.name === subject.key && s.branch === branch)?.id,
          }))
          .filter((s) => s.id);

        return (
          <section key={subject.key} className="card">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="font-semibold capitalize text-slate-900">{subject.label}</h2>
                <p className="text-sm text-slate-500">
                  {subject.sections.length} chapters · {questions.toLocaleString()} questions
                </p>
              </div>
              {sections.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="t-caption">Mixed practice:</span>
                  {sections.map((s) => (
                    <button
                      key={s.branch}
                      className="btn-ghost px-2.5 py-1 text-xs"
                      disabled={busy}
                      onClick={() => onPickSubject(s.id!)}
                    >
                      {s.label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-6">
              {subject.classes.map((cls) => (
                <div key={cls.key}>
                  <div className="mb-3 border-b border-slate-100 pb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {cls.label}
                  </div>
                  <div className="space-y-4">
                    {cls.units.map((unit) => (
                      <div key={unit.key}>
                        <div className="mb-2 text-xs font-medium text-slate-400">
                          {unit.number != null
                            ? `Unit ${ROMAN[unit.number] ?? unit.number} · ${unit.title ?? ""}`
                            : "Other chapters"}
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {unit.chapters.map((c) => (
                            <ChapterButton key={c.id} c={c} busy={busy} onPick={onPickChapter} />
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function ChapterButton({
  c,
  busy,
  onPick,
}: {
  c: PractiseChapter;
  busy: boolean;
  onPick: (id: string) => void;
}) {
  const empty = c.question_count === 0;
  const thin = !empty && c.question_count < THIN_BANK;
  return (
    <button
      disabled={busy || empty}
      onClick={() => onPick(c.id)}
      className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-left transition hover:border-brand-300 hover:bg-brand-50/40 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-slate-200 disabled:hover:bg-white"
    >
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-sm font-semibold text-slate-500 group-hover:bg-brand-100 group-hover:text-brand-700">
        {c.chapter_number ?? "—"}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium text-slate-900">{c.title}</span>
        <span className="block text-xs text-slate-500">
          {c.weightage_marks ? `~${c.weightage_marks} marks` : "weightage n/a"}
          {" · "}
          {empty ? "no questions yet" : `${c.question_count} questions`}
          {c.attempted > 0 && (
            <span className="text-slate-400">
              {" · "}
              {c.attempted} done, {Math.round((c.accuracy ?? 0) * 100)}%
            </span>
          )}
        </span>
      </span>
      {thin && <Badge tone="amber">thin</Badge>}
    </button>
  );
}
