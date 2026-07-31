"use client";

/**
 * Upload a paper — the screen that decides whether an institute adopts this.
 *
 * An institute that has written its own papers for eleven years will not switch
 * to a tool that says "use our questions instead". So this exists to take
 * theirs, and three things it does are what separate it from a naive importer:
 *
 * **It reads the answer key back.** A wrong key is taught to the whole batch as
 * fact, and unlike a crash nobody notices until a student argues. So the key is
 * always shown for a spot-check, and a row whose key could not be resolved is
 * flagged rather than quietly rounded to the first option.
 *
 * **It auto-tags to chapters, and admits how confident it is.** This is not
 * cosmetic. An untagged question can be *scored* but never *diagnosed* —
 * weak chapters, marks at risk, a student's weak areas all group by chapter, so
 * an untagged paper produces a mark sheet and nothing else. A guess from the
 * question text is labelled a guess even when it looks right.
 *
 * **It counts what needs a human before anything publishes.** Not a warning
 * banner that can be scrolled past: unscoreable questions block the save
 * outright, because a paper that cannot be marked is not a judgement call.
 */

import { useRef, useState } from "react";
import { apiPost, ApiError } from "@/lib/api";
import { Badge, Callout, Icon, Spinner } from "./ui";

type Reviewed = {
  line: number;
  stem: string;
  options: string[];
  answer_index: number | null;
  answer_label: string | null;
  explanation: string | null;
  difficulty: string;
  chapter_id: string | null;
  chapter_title: string | null;
  tag_confidence: "high" | "low" | "none";
  problems: string[];
  needs_review: boolean;
  blocking: boolean;
};

type ReviewResult = {
  questions: Reviewed[];
  found: number;
  needs_review: number;
  blocking: number;
  missing_columns: string[];
  notes: string[];
};

/** Only what the chapter selector needs — the caller's type may carry more. */
export type ChapterOption = {
  id: string;
  title: string;
  ncert_class: string;
  chapter_number: number | null;
};

const TEMPLATE = [
  "Question,Option A,Option B,Option C,Option D,Answer,Chapter,Difficulty",
  '"Which organelle is called the powerhouse of the cell?",Ribosome,Mitochondria,Golgi body,' +
    "Lysosome,B,Cell: The Unit of Life,easy",
  '"The genetic material in most organisms is",RNA,DNA,Protein,Lipid,B,' +
    "Molecular Basis of Inheritance,medium",
].join("\n");

export function PaperUpload({
  chapters,
  onSaved,
}: {
  chapters: ChapterOption[];
  /** The saved question ids, so the caller can turn them straight into a test. */
  onSaved?: (questionIds: string[]) => void;
}) {
  const [text, setText] = useState("");
  const [result, setResult] = useState<ReviewResult | null>(null);
  const [rows, setRows] = useState<Reviewed[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function review(body: Record<string, unknown>) {
    setBusy(true);
    setError("");
    setSaved(null);
    try {
      const r = await apiPost<ReviewResult>("/institute/questions/review", body);
      setResult(r);
      setRows(r.questions);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That file could not be read.");
    } finally {
      setBusy(false);
    }
  }

  async function pickFile(file: File) {
    const buffer = await file.arrayBuffer();
    let binary = "";
    const bytes = new Uint8Array(buffer);
    for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
    await review({ file_base64: btoa(binary), filename: file.name });
  }

  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob([TEMPLATE], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "aarambh-question-template.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  function patch(line: number, change: Partial<Reviewed>) {
    setRows((prev) =>
      prev.map((r) => {
        if (r.line !== line) return r;
        const next = { ...r, ...change };
        // Recompute the flags the teacher just cleared, rather than leaving a
        // stale red badge on a row they have already fixed.
        const problems = next.problems.filter(
          (p) =>
            !(
              (change.answer_index !== undefined && p.toLowerCase().includes("answer")) ||
              (change.chapter_id !== undefined && p.toLowerCase().includes("chapter"))
            ),
        );
        const blocking =
          next.answer_index === null || next.answer_index >= next.options.length;
        return {
          ...next,
          problems,
          blocking,
          needs_review: blocking || problems.length > 0 || !next.chapter_id,
        };
      }),
    );
  }

  const unresolved = rows.filter((r) => r.blocking).length;
  const untagged = rows.filter((r) => !r.chapter_id).length;
  const ready = rows.length > 0 && unresolved === 0 && untagged === 0;

  async function save() {
    setBusy(true);
    setError("");
    try {
      const payload = rows
        .filter((r) => !r.blocking && r.chapter_id)
        .map((r) => ({
          stem: r.stem,
          options: r.options,
          answer_index: r.answer_index,
          explanation: r.explanation,
          difficulty: r.difficulty,
          chapter_id: r.chapter_id,
        }));
      const res = await apiPost<{ created: number; question_ids: string[] }>(
        "/institute/questions",
        { questions: payload },
      );
      setSaved(res.created);
      setRows([]);
      setResult(null);
      setText("");
      onSaved?.(res.question_ids);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Those questions could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {error && <Callout tone="danger">{error}</Callout>}
      {saved !== null && (
        <Callout tone="success">
          {saved} question{saved === 1 ? "" : "s"} added to your bank. They are yours — they
          are never served to another institute or to a student outside your batches.
        </Callout>
      )}

      {/* ------------------------------------------------------------ input */}
      {rows.length === 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn-ghost text-sm" onClick={() => fileRef.current?.click()}>
              <Icon name="plus" size={15} />
              Choose a file
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.tsv,.txt,text/csv,text/plain"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) pickFile(f);
                e.target.value = "";
              }}
            />
            <button className="link-action text-xs" onClick={downloadTemplate}>
              Download the template
            </button>
          </div>

          <div>
            <label className="label">Or paste your questions</label>
            <textarea
              rows={6}
              className="input font-mono text-xs"
              placeholder={"Question,A,B,C,D,Answer\nWhich organelle…,Ribosome,Mitochondria,…,…,B"}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <p className="mt-1 t-caption">
              CSV or tab-separated, with a header row. Column names are matched loosely —
              &ldquo;Question&rdquo;, &ldquo;Q&rdquo; and &ldquo;Stem&rdquo; all work. A
              chapter column is optional; anything untagged is worked out and shown to you.
            </p>
            <button
              className="btn-primary mt-2 text-sm"
              disabled={busy || text.trim().length < 10}
              onClick={() => review({ text })}
            >
              Read it back
            </button>
          </div>
        </div>
      )}

      {busy && <Spinner label="Reading your paper…" />}

      {result?.missing_columns.length ? (
        <Callout tone="warning">
          <b>That file is missing a column we need.</b> Looked for a question column
          {result.missing_columns.includes("a") || result.missing_columns.includes("b")
            ? " and at least two option columns"
            : ""}
          , and could not find one. Download the template to see the shape expected.
        </Callout>
      ) : null}

      {result?.notes.map((n) => (
        <Callout key={n} tone="warning">
          {n}
        </Callout>
      ))}

      {/* ----------------------------------------------------------- review */}
      {rows.length > 0 && (
        <>
          <div className="card flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-sm font-medium text-slate-900">
                {rows.length} question{rows.length === 1 ? "" : "s"} read
                {unresolved + untagged > 0 && (
                  <> · {unresolved + untagged} need your eye</>
                )}
              </div>
              <p className="t-caption">
                {unresolved > 0 && (
                  <>
                    {unresolved} cannot be marked — fix the answer before saving.{" "}
                  </>
                )}
                {untagged > 0 && (
                  <>
                    {untagged} are not tied to a chapter. Untagged questions can be scored
                    but never diagnosed, so your weak-chapter report would be blind to them.
                  </>
                )}
                {ready && <>Everything checks out. Read a couple back before you save.</>}
              </p>
            </div>
            <div className="flex gap-2">
              <button
                className="btn-ghost text-sm"
                onClick={() => {
                  setRows([]);
                  setResult(null);
                }}
              >
                Start over
              </button>
              <button className="btn-primary text-sm" disabled={busy || !ready} onClick={save}>
                Save {rows.length} to my bank
              </button>
            </div>
          </div>

          <div className="space-y-2">
            {rows.map((r) => (
              <ReviewRow
                key={r.line}
                row={r}
                chapters={chapters}
                onChange={(change) => patch(r.line, change)}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function ReviewRow({
  row,
  chapters,
  onChange,
}: {
  row: Reviewed;
  chapters: ChapterOption[];
  onChange: (change: Partial<Reviewed>) => void;
}) {
  const [open, setOpen] = useState(row.needs_review);

  return (
    <div
      className={`rounded-xl border bg-white ${
        row.blocking
          ? "border-danger-200"
          : row.needs_review
          ? "border-warning-200"
          : "border-slate-200"
      }`}
    >
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-start gap-3 px-4 py-3 text-left"
      >
        <span className="w-6 shrink-0 pt-0.5 text-xs tabular-nums text-slate-400">
          {row.line - 1}.
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm text-slate-900">{row.stem || "(empty)"}</span>
          <span className="mt-1 flex flex-wrap items-center gap-1.5">
            {row.answer_label ? (
              <Badge tone="green">answer {row.answer_label}</Badge>
            ) : (
              <Badge tone="red">no answer</Badge>
            )}
            {row.chapter_title ? (
              <Badge tone={row.tag_confidence === "high" ? "brand" : "amber"}>
                {row.chapter_title}
                {row.tag_confidence === "low" ? " · check this" : ""}
              </Badge>
            ) : (
              <Badge tone="red">no chapter</Badge>
            )}
            {row.problems
              .filter((p) => !p.toLowerCase().includes("chapter"))
              .map((p) => (
                <Badge key={p} tone="amber">
                  {p}
                </Badge>
              ))}
          </span>
        </span>
        <Icon name={open ? "chevronDown" : "chevronRight"} size={16} />
      </button>

      {open && (
        <div className="space-y-3 border-t border-slate-100 px-4 py-3">
          <div>
            <div className="label">Options — pick the correct one</div>
            <div className="space-y-1">
              {row.options.map((o, i) => (
                <label
                  key={i}
                  className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${
                    row.answer_index === i
                      ? "border-success-300 bg-success-50/60 text-success-800"
                      : "border-slate-200 text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <input
                    type="radio"
                    checked={row.answer_index === i}
                    onChange={() => onChange({ answer_index: i })}
                  />
                  <span className="font-medium">{"ABCDEF"[i]}</span>
                  <span className="min-w-0 flex-1">{o}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">Chapter</label>
              <select
                className="input"
                value={row.chapter_id ?? ""}
                onChange={(e) => onChange({ chapter_id: e.target.value || null })}
              >
                <option value="">Not tagged — this question cannot be diagnosed</option>
                {chapters.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.ncert_class === "class_11" ? "Class 11" : "Class 12"} · {c.chapter_number}.{" "}
                    {c.title}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Difficulty</label>
              <select
                className="input"
                value={row.difficulty}
                onChange={(e) => onChange({ difficulty: e.target.value })}
              >
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
