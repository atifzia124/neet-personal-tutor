"use client";

/**
 * The institute console.
 *
 * Built for a teacher who is not technical and is doing this between classes.
 * Three principles the layout follows:
 *
 *  - **The first run must succeed.** An empty batch offers a downloadable
 *    template rather than an empty table, because the most likely reason a
 *    pilot dies is that the first CSV upload failed and nobody said why.
 *  - **Credentials appear once.** Generated passwords are shown immediately and
 *    are not recoverable — so the download button is prominent and the warning
 *    is explicit rather than buried.
 *  - **Nothing here is a student view.** A teacher sees batches, rosters and
 *    scheduled mocks. They do not get a syllabus, a practice queue, or a
 *    mastery model — those belong to the student, whose account is their own.
 */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { PaperUpload } from "@/components/PaperUpload";
import {
  Badge,
  Callout,
  EmptyState,
  Icon,
  PageHeader,
  Section,
  Spinner,
  Stat,
  SourcePick,
  Tabs,
} from "@/components/ui";

export default function InstitutePage() {
  return (
    <Shell requireRole="teacher">
      <Institute />
    </Shell>
  );
}

type Org = {
  id: string;
  name: string;
  slug: string;
  logo_url: string | null;
  primary_colour: string | null;
  seats: number | null;
  seats_used: number;
  contract_ends_on: string | null;
  teacher_name: string;
  is_owner: boolean;
};

type BatchRow = {
  id: string;
  name: string;
  slug: string;
  target_year: number | null;
  description: string | null;
  student_count: number;
  is_active: boolean;
};

type RosterRow = {
  student_id: string;
  full_name: string;
  email: string;
  roll_number: string | null;
  status: string;
  joined_at: string;
  last_active_date: string | null;
};

type ImportResult = {
  created: { email: string; full_name: string; roll_number: string | null; password: string | null }[];
  joined: { email: string; full_name: string }[];
  already_in_batch: string[];
  errors: { line: number | null; reason: string; value: string }[];
  total_ok: number;
  credentials_csv: string;
};

function Institute() {
  const [openBatch, setOpenBatch] = useState<BatchRow | null>(null);
  const org = useQuery({ queryKey: ["institute"], queryFn: () => apiGet<Org>("/institute/me") });
  const batches = useQuery({
    queryKey: ["institute-batches"],
    queryFn: () => apiGet<BatchRow[]>("/institute/batches"),
  });

  if (org.isLoading) return <Spinner label="Loading your institute…" />;

  if (openBatch) {
    return <BatchDetail batch={openBatch} onBack={() => setOpenBatch(null)} />;
  }

  const o = org.data;
  // Seats sold against seats actually used is the earliest churn signal there
  // is — an institute that bought 1,000 and activated 200 will not renew, and
  // revenue alone would not have shown it.
  const overSeats = o?.seats != null && o.seats_used > o.seats;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Institute"
        title={o?.name ?? "Your institute"}
        subtitle={`Signed in as ${o?.teacher_name ?? ""}${o?.is_owner ? " · owner" : ""}`}
      />

      {o?.seats != null && (
        <div className="card flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm font-medium text-slate-900">
              {o.seats_used} of {o.seats} seats in use
            </div>
            <p className="t-caption">
              A student in two of your batches counts once.
              {o.contract_ends_on ? ` Renews ${o.contract_ends_on}.` : ""}
            </p>
          </div>
          {overSeats && <Badge tone="amber">over seat count</Badge>}
        </div>
      )}

      <Section
        title="Batches"
        description="A batch is the group you run mocks for and read results by."
        action={<CreateBatch />}
      >
        {batches.isLoading ? (
          <Spinner />
        ) : batches.data?.length ? (
          <div className="grid gap-2 sm:grid-cols-2">
            {batches.data.map((b) => (
              <button
                key={b.id}
                onClick={() => setOpenBatch(b)}
                className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-left transition hover:border-brand-300 hover:bg-brand-50/40"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-slate-900">{b.name}</span>
                  <span className="block t-caption">
                    {b.student_count} student{b.student_count === 1 ? "" : "s"}
                    {b.target_year ? ` · NEET ${b.target_year}` : ""}
                  </span>
                </span>
                <Icon name="chevronRight" size={16} />
              </button>
            ))}
          </div>
        ) : (
          <EmptyState
            icon="users"
            title="No batches yet"
            message="Create one, then upload your student list."
          />
        )}
      </Section>
    </div>
  );
}

function CreateBatch() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [year, setYear] = useState<number | "">("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function create() {
    setBusy(true);
    setError("");
    try {
      await apiPost("/institute/batches", {
        name,
        target_year: year === "" ? null : Number(year),
      });
      setName("");
      setYear("");
      setOpen(false);
      qc.invalidateQueries({ queryKey: ["institute-batches"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the batch");
    } finally {
      setBusy(false);
    }
  }

  if (!open)
    return (
      <button className="btn-ghost text-sm" onClick={() => setOpen(true)}>
        <Icon name="plus" size={15} />
        New batch
      </button>
    );

  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        autoFocus
        className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm"
        placeholder="NEET 2027 — Droppers"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <input
        className="w-24 rounded-lg border border-slate-200 px-3 py-1.5 text-sm"
        placeholder="2027"
        value={year}
        onChange={(e) => setYear(e.target.value === "" ? "" : Number(e.target.value))}
      />
      <button className="btn-primary text-sm" disabled={busy || name.length < 2} onClick={create}>
        Create
      </button>
      <button className="btn-ghost text-sm" onClick={() => setOpen(false)}>
        Cancel
      </button>
      {error && <span className="text-xs text-rose-600">{error}</span>}
    </div>
  );
}

type Analytics = {
  overview: {
    students: number;
    tests_run: number;
    sittings: number;
    average_score: number | null;
    average_accuracy: number | null;
    completion_rate: number | null;
  };
  weak_chapters: { chapter_id: string; title: string; weightage_marks: number; accuracy: number; marks_at_risk: number; attempts: number }[];
  needs_attention: { student_id: string; full_name: string; reasons: string[]; sure_but_wrong: number; guesses: number }[];
  leaderboard: { student_id: string; full_name: string; rank: number; average_score: number | null; best_score: number | null; tests_taken: number }[];
  test_history: { test_id: string; title: string; sittings: number; average_score: number | null }[];
  mastery_spread: { concepts_tracked: number; bands: { band: string; count: number; share: number }[] };
  leaderboard_withheld: boolean;
};

const BAND_LABEL: Record<string, string> = {
  struggling: "Struggling",
  developing: "Developing",
  secure: "Secure",
};
const BAND_TONE: Record<string, string> = {
  struggling: "bg-danger-400",
  developing: "bg-warning-400",
  secure: "bg-success-500",
};

function BatchDetail({ batch, onBack }: { batch: BatchRow; onBack: () => void }) {
  const qc = useQueryClient();
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"analytics" | "students" | "content" | "tests">("analytics");
  const [openStudent, setOpenStudent] = useState<string | null>(null);

  const analytics = useQuery({
    queryKey: ["batch-analytics", batch.id],
    queryFn: () => apiGet<Analytics>(`/institute/batches/${batch.id}/analytics`),
  });

  const roster = useQuery({
    queryKey: ["roster", batch.id],
    queryFn: () => apiGet<RosterRow[]>(`/institute/batches/${batch.id}/roster`),
  });

  async function upload(file: File) {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      // The browser reads the file and posts its text. Sending it as JSON
      // rather than multipart keeps the API free of a form-parsing dependency
      // that FastAPI needs at import time — its absence took the whole server
      // down once, which is a poor trade for one upload button.
      const content = await file.text();
      const res = await apiPost<ImportResult>(`/institute/batches/${batch.id}/import`, {
        content,
        filename: file.name,
      });
      setResult(res);
      qc.invalidateQueries({ queryKey: ["roster", batch.id] });
      qc.invalidateQueries({ queryKey: ["institute-batches"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not read that file");
    } finally {
      setBusy(false);
    }
  }

  function downloadCredentials() {
    if (!result) return;
    const blob = new Blob([result.credentials_csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${batch.slug}-logins.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Institute · Batch"
        title={batch.name}
        subtitle={`${batch.student_count} student${batch.student_count === 1 ? "" : "s"}${
          batch.target_year ? ` · NEET ${batch.target_year}` : ""
        }`}
        action={
          <button className="btn-ghost" onClick={onBack}>
            Back
          </button>
        }
      />

      {error && <Callout tone="danger">{error}</Callout>}

      <div className="w-full sm:w-96">
        <Tabs
          tabs={[
            { key: "analytics", label: "Performance" },
            { key: "students", label: "Students" },
            { key: "tests", label: "Tests" },
            { key: "content", label: "Material" },
          ]}
          value={tab}
          onChange={(k) => setTab(k as typeof tab)}
        />
      </div>

      {openStudent && (
        <StudentReport
          batchId={batch.id}
          studentId={openStudent}
          onClose={() => setOpenStudent(null)}
        />
      )}

      {tab === "analytics" && (
        <AnalyticsPanel
          data={analytics.data}
          loading={analytics.isLoading}
          onOpenStudent={setOpenStudent}
        />
      )}

      {tab === "tests" && <TestsPanel batch={batch} />}

      {tab === "content" && <ContentPanel batch={batch} />}

      {result && (
        <Callout tone={result.errors.length ? "warning" : "success"}>
          <div className="w-full">
            <div className="font-medium">
              {result.created.length} account{result.created.length === 1 ? "" : "s"} created
              {result.joined.length > 0 && `, ${result.joined.length} existing joined`}
              {result.already_in_batch.length > 0 &&
                `, ${result.already_in_batch.length} already in this batch`}
            </div>
            {result.created.length > 0 && (
              <p className="mt-1 text-xs">
                Passwords are shown once and cannot be recovered. Download the sheet now.
              </p>
            )}
            {result.errors.length > 0 && (
              <ul className="mt-2 space-y-0.5 text-xs">
                {result.errors.slice(0, 8).map((e, i) => (
                  <li key={i}>
                    {e.line ? `Line ${e.line}: ` : ""}
                    {e.reason} — {e.value}
                  </li>
                ))}
                {result.errors.length > 8 && <li>…and {result.errors.length - 8} more</li>}
              </ul>
            )}
          </div>
          {result.created.length > 0 && (
            <button className="btn-primary shrink-0" onClick={downloadCredentials}>
              Download logins
            </button>
          )}
        </Callout>
      )}

      {tab === "students" && (
      <Section
        title="Students"
        description="Upload a CSV with name and email. Re-uploading is safe — existing students are joined, never duplicated."
        action={
          <div className="flex items-center gap-2">
            <a
              className="link-action text-xs"
              href={`/api/v1/institute/batches/${batch.id}/template.csv`}
            >
              Template
            </a>
            <label className="btn-ghost cursor-pointer text-sm">
              {busy ? "Uploading…" : "Upload CSV"}
              <input
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) upload(file);
                  e.target.value = "";
                }}
              />
            </label>
          </div>
        }
        variant="flush"
      >
        {roster.isLoading ? (
          <Spinner />
        ) : roster.data?.length ? (
          <div>
            {roster.data.map((r) => (
              <div key={r.student_id} className="row">
                <div className="flex min-w-0 items-center gap-2.5">
                  {r.roll_number && (
                    <span className="shrink-0 text-xs tabular-nums text-slate-400">
                      {r.roll_number}
                    </span>
                  )}
                  <span className="truncate text-sm font-medium text-slate-900">{r.full_name}</span>
                  <span className="hidden truncate t-caption sm:block">{r.email}</span>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {r.status === "removed" ? (
                    <Badge tone="amber">removed</Badge>
                  ) : r.last_active_date ? (
                    <span className="t-caption">active {r.last_active_date}</span>
                  ) : (
                    <Badge>never signed in</Badge>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="p-4">
            <EmptyState
              icon="users"
              title="No students yet"
              message="Download the template, fill in name and email, and upload it."
            />
          </div>
        )}
      </Section>
      )}
    </div>
  );
}

/**
 * The cohort screen.
 *
 * Ordered by what a teacher does with it on Monday morning, not by what is
 * easiest to compute. "Which four students do I pull aside" comes before the
 * batch average, because the average is a number they already have and the
 * four names are the thing only this product can tell them.
 */
function AnalyticsPanel({
  data,
  loading,
  onOpenStudent,
}: {
  data?: Analytics;
  loading: boolean;
  onOpenStudent: (id: string) => void;
}) {
  if (loading) return <Spinner label="Reading the batch…" />;
  if (!data) return null;

  const o = data.overview;
  const noData = o.sittings === 0;

  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-4">
        <Stat label="Students" value={o.students} />
        <Stat label="Tests run" value={o.tests_run} />
        <Stat
          label="Batch average"
          value={o.average_score != null ? Math.round(o.average_score) : "—"}
        />
        <Stat
          label="Turned up"
          value={o.completion_rate != null ? `${Math.round(o.completion_rate * 100)}%` : "—"}
        />
      </div>

      {noData ? (
        <EmptyState
          icon="chart"
          title="No results yet"
          message="Schedule a mock for this batch. Everything here fills in once they sit it."
        />
      ) : (
        <>
          {/* 1. who to talk to */}
          <Section
            title="Needs attention"
            description="Not the lowest scorers — you already know who those are. These are the problems a mark sheet hides."
            variant="flush"
          >
            {data.needs_attention.length ? (
              <div>
                {data.needs_attention.map((s) => (
                  <button
                    key={s.student_id}
                    onClick={() => onOpenStudent(s.student_id)}
                    className="row w-full items-start text-left hover:bg-slate-50"
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-900">{s.full_name}</div>
                      <ul className="mt-0.5 space-y-0.5">
                        {s.reasons.map((r, i) => (
                          <li key={i} className="t-caption">
                            · {r}
                          </li>
                        ))}
                      </ul>
                    </div>
                    <Icon name="chevronRight" size={15} />
                  </button>
                ))}
              </div>
            ) : (
              <div className="p-4 t-caption">
                Nobody flagged. No one in this batch is guessing below break-even or
                confidently wrong at scale.
              </div>
            )}
          </Section>

          {/* 2. what to reteach */}
          <Section
            title="Weakest chapters"
            description="Ranked by marks the batch is losing — weightage against accuracy, not accuracy alone."
          >
            <div className="space-y-2">
              {data.weak_chapters.map((c) => (
                <div key={c.chapter_id} className="flex items-center gap-3">
                  <span className="w-44 shrink-0 truncate text-sm text-slate-700">{c.title}</span>
                  <span className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                    <span
                      className="block h-full rounded-full bg-danger-400"
                      style={{ width: `${Math.min(100, Math.round((1 - c.accuracy) * 100))}%` }}
                    />
                  </span>
                  <span className="w-32 shrink-0 text-right t-caption">
                    {Math.round(c.accuracy * 100)}% · {c.marks_at_risk} marks
                  </span>
                </div>
              ))}
            </div>
          </Section>

          {/* 3. how the batch is spread */}
          {data.mastery_spread.concepts_tracked > 0 && (
            <Section
              title="Spread"
              description="Two batches averaging 55% can be very different problems. This is which one you have."
            >
              <div className="flex h-3 overflow-hidden rounded-full">
                {data.mastery_spread.bands.map((b) => (
                  <span
                    key={b.band}
                    className={BAND_TONE[b.band] ?? "bg-slate-300"}
                    style={{ width: `${b.share * 100}%` }}
                    title={`${BAND_LABEL[b.band]}: ${b.count}`}
                  />
                ))}
              </div>
              <div className="mt-2 flex flex-wrap gap-3">
                {data.mastery_spread.bands.map((b) => (
                  <span key={b.band} className="t-caption">
                    <span
                      className={`mr-1.5 inline-block h-2 w-2 rounded-full align-middle ${
                        BAND_TONE[b.band] ?? "bg-slate-300"
                      }`}
                    />
                    {BAND_LABEL[b.band]} {Math.round(b.share * 100)}%
                  </span>
                ))}
              </div>
            </Section>
          )}

          {/* 4. trend and rank */}
          {data.test_history.length > 1 && (
            <Section title="Across tests" variant="flush">
              <div>
                {data.test_history.map((t) => (
                  <div key={t.test_id} className="row">
                    <span className="truncate text-sm text-slate-700">{t.title}</span>
                    <span className="shrink-0 t-caption">
                      {t.sittings} sat ·{" "}
                      {t.average_score != null ? `avg ${Math.round(t.average_score)}` : "—"}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          )}

          <Section
            title="Rankings"
            description="From scheduled tests only, where everyone sat the same paper."
            variant="flush"
          >
            {data.leaderboard_withheld ? (
              <div className="p-4 t-caption">
                Withheld until the batch has at least 5 students — a rank out of three
                is not information.
              </div>
            ) : (
              <div>
                {data.leaderboard.map((s) => (
                  <button
                    key={s.student_id}
                    onClick={() => onOpenStudent(s.student_id)}
                    className="row w-full text-left hover:bg-slate-50"
                  >
                    <span className="flex min-w-0 items-center gap-2.5">
                      <span className="w-6 shrink-0 text-xs tabular-nums text-slate-400">
                        {s.rank}
                      </span>
                      <span className="truncate text-sm text-slate-800">{s.full_name}</span>
                    </span>
                    <span className="shrink-0 t-caption">
                      avg {s.average_score != null ? Math.round(s.average_score) : "—"} ·{" "}
                      {s.tests_taken} test{s.tests_taken === 1 ? "" : "s"}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </Section>
        </>
      )}
    </div>
  );
}

/* ------------------------------- material ------------------------------- */

type ContentRow = {
  id: string;
  kind: "notes" | "assignment" | "video" | "reference";
  title: string;
  description: string | null;
  batch_id: string | null;
  batch_name: string | null;
  chapter_title: string | null;
  topic: string | null;
  is_file: boolean;
  original_filename: string | null;
  size_bytes: number | null;
  external_url: string | null;
  is_published: boolean;
  download_count: number;
  created_at: string;
};

const KIND_LABEL: Record<string, string> = {
  notes: "Notes",
  assignment: "Assignment",
  video: "Video",
  reference: "Reference",
};

function fileSize(bytes: number | null): string {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * The institute's library.
 *
 * Video is a link field rather than an upload on purpose — hosting is a
 * different business, and every institute already has its lectures on YouTube
 * or Drive. The form switches to a URL box when Video is chosen rather than
 * accepting a file and failing at the server.
 */
function ContentPanel({ batch }: { batch: BatchRow }) {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [kind, setKind] = useState<ContentRow["kind"]>("notes");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [wholeInstitute, setWholeInstitute] = useState(false);
  // Tagging is not decoration. An untagged item can be *listed* but never filed
  // into the syllabus, so it lands in "Not tied to a chapter" on the student's
  // side and is invisible to anyone browsing by chapter.
  const [chapterId, setChapterId] = useState<string>("");
  const [dueOn, setDueOn] = useState<string>("");

  const chapters = useQuery<any[]>({
    queryKey: ["drawable-chapters"],
    queryFn: () => apiGet("/institute/chapters"),
    enabled: adding,
  });

  const content = useQuery({
    queryKey: ["institute-content"],
    queryFn: () => apiGet<ContentRow[]>("/institute/content"),
  });

  function reset() {
    setTitle("");
    setUrl("");
    setFile(null);
    setChapterId("");
    setDueOn("");
    setAdding(false);
    setError("");
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const body: Record<string, unknown> = {
        kind,
        title,
        batch_id: wholeInstitute ? null : batch.id,
        chapter_id: chapterId || null,
        due_on: dueOn || null,
      };
      if (kind === "video") {
        body.external_url = url;
      } else if (file) {
        // Read client-side and post as base64: the API deliberately has no
        // multipart dependency, since a missing one takes the server down at
        // import time rather than failing one route.
        const buffer = await file.arrayBuffer();
        let binary = "";
        const bytes = new Uint8Array(buffer);
        for (let i = 0; i < bytes.length; i += 8192) {
          binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
        }
        body.file_base64 = btoa(binary);
        body.filename = file.name;
        body.content_type = file.type || null;
      } else {
        body.external_url = url;
      }
      await apiPost("/institute/content", body);
      reset();
      qc.invalidateQueries({ queryKey: ["institute-content"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save that");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    await api(`/institute/content/${id}`, { method: "DELETE" });
    qc.invalidateQueries({ queryKey: ["institute-content"] });
  }

  const rows = content.data ?? [];
  const canSave = title.length >= 2 && (kind === "video" ? url.length > 8 : !!file || url.length > 8);

  return (
    <div className="space-y-4">
      {error && <Callout tone="danger">{error}</Callout>}

      <Section
        title="Study material"
        description="Shared with this batch, or with the whole institute. Students see it in their Material tab."
        action={
          !adding ? (
            <button className="btn-ghost text-sm" onClick={() => setAdding(true)}>
              <Icon name="plus" size={15} />
              Add
            </button>
          ) : (
            <button className="link-action text-xs" onClick={reset}>
              Cancel
            </button>
          )
        }
        variant={rows.length ? "flush" : undefined}
      >
        {adding && (
          <div className="mb-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
            <div className="flex flex-wrap gap-2">
              {(["notes", "assignment", "video", "reference"] as const).map((k) => (
                <button
                  key={k}
                  onClick={() => setKind(k)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    kind === k
                      ? "bg-slate-900 text-white"
                      : "bg-white text-slate-600 ring-1 ring-slate-200"
                  }`}
                >
                  {KIND_LABEL[k]}
                </button>
              ))}
            </div>

            <input
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
              placeholder="Title — e.g. Genetics DPP 4"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />

            {kind === "video" ? (
              <input
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                placeholder="https://youtube.com/watch?v=…"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <label className="btn-ghost cursor-pointer text-sm">
                  {file ? file.name : "Choose file"}
                  <input
                    type="file"
                    className="hidden"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  />
                </label>
                <span className="t-caption">or paste a link</span>
                <input
                  className="min-w-0 flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  placeholder="https://…"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
              </div>
            )}

            {kind === "assignment" && (
              <div>
                <label className="label">Due on</label>
                <input
                  type="date"
                  className="input"
                  value={dueOn}
                  onChange={(e) => setDueOn(e.target.value)}
                />
                <p className="mt-1 t-caption">
                  A date, not a time. It moves to the top of the student&rsquo;s Material screen
                  from two weeks out.
                </p>
              </div>
            )}

            <div>
              <label className="label">Chapter</label>
              <select
                className="input"
                value={chapterId}
                onChange={(e) => setChapterId(e.target.value)}
              >
                <option value="">Not tied to a chapter (timetables, syllabus, notices)</option>
                {(chapters.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.ncert_class === "class_11" ? "Class 11" : "Class 12"} · {c.chapter_number}.{" "}
                    {c.title}
                  </option>
                ))}
              </select>
              <p className="mt-1 t-caption">
                Students browse by chapter. Anything untagged still reaches them, but only in a
                separate list at the bottom.
              </p>
            </div>

            <label className="flex items-center gap-2 text-sm text-slate-600">
              <input
                type="checkbox"
                checked={wholeInstitute}
                onChange={(e) => setWholeInstitute(e.target.checked)}
              />
              Share with every batch, not just {batch.name}
            </label>

            <button className="btn-primary" disabled={busy || !canSave} onClick={save}>
              {busy ? "Saving…" : "Share with students"}
            </button>
          </div>
        )}

        {content.isLoading ? (
          <Spinner />
        ) : rows.length ? (
          <div>
            {rows.map((r) => (
              <div key={r.id} className="row">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-900">{r.title}</span>
                    <Badge>{KIND_LABEL[r.kind] ?? r.kind}</Badge>
                    {!r.is_published && <Badge tone="amber">draft</Badge>}
                  </div>
                  <div className="t-caption">
                    {r.batch_name ?? "All batches"}
                    {r.is_file ? ` · ${fileSize(r.size_bytes)}` : " · link"}
                    {r.download_count > 0 ? ` · opened ${r.download_count}×` : ""}
                  </div>
                </div>
                <button className="link-action shrink-0 text-xs" onClick={() => remove(r.id)}>
                  Remove
                </button>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            icon="book"
            title="Nothing shared yet"
            message="Upload notes or a worksheet, or paste a lecture link."
          />
        )}
      </Section>
    </div>
  );
}

/* -------------------------------- tests -------------------------------- */

type BatchTest = {
  id: string;
  title: string;
  status: string;
  state: "upcoming" | "live" | "closed";
  opens_at: string;
  closes_at: string;
  duration_minutes: number;
  total_questions: number | null;
  sat_count: number;
};

type DrawableChapter = {
  id: string;
  title: string;
  branch: string;
  ncert_class: string;
  chapter_number: number | null;
  available: number;
};

/** Local datetime for `datetime-local`, which has no timezone of its own. */
function localInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours(),
  )}:${pad(d.getMinutes())}`;
}

/**
 * Scheduling a mock, which is the reason an institute bought this.
 *
 * The form defaults to a sensible Sunday-morning shape — opens in an hour,
 * closes in four, 45 questions in 45 minutes — because a teacher setting this
 * up between classes should be able to press one button. Every default is
 * editable; none of them is a decision they have to make.
 */
function TestsPanel({ batch }: { batch: BatchRow }) {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const soon = new Date(Date.now() + 60 * 60 * 1000);
  const [title, setTitle] = useState("");
  const [opens, setOpens] = useState(localInput(soon));
  const [closes, setCloses] = useState(localInput(new Date(soon.getTime() + 3 * 3600 * 1000)));
  const [perChapter, setPerChapter] = useState(5);
  const [picked, setPicked] = useState<string[]>([]);
  // **Create Test starts with the source, not the type.** An institute that has
  // been writing its own papers for eleven years will not adopt a tool whose
  // first question assumes they want ours, so "my own questions" is offered
  // first and "mix both" is offered at all.
  const [source, setSource] = useState<"own" | "bank" | "mix">("own");
  const [ownIds, setOwnIds] = useState<string[]>([]);

  const tests = useQuery({
    queryKey: ["batch-tests", batch.id],
    queryFn: () => apiGet<BatchTest[]>(`/institute/batches/${batch.id}/tests`),
  });
  const chapters = useQuery({
    queryKey: ["drawable-chapters"],
    queryFn: () => apiGet<DrawableChapter[]>("/institute/chapters"),
    enabled: adding,
  });

  const usesOwn = source === "own" || source === "mix";
  const usesBank = source === "bank" || source === "mix";
  const drawnCount = usesBank ? picked.length * perChapter : 0;
  const questionCount = drawnCount + (usesOwn ? ownIds.length : 0);
  // The window has to be at least as long as the paper, or a student who
  // starts on time runs out of window before running out of clock. The server
  // refuses it; saying so here avoids the round trip.
  const windowMinutes = Math.round(
    (new Date(closes).getTime() - new Date(opens).getTime()) / 60000,
  );
  const windowTooShort = windowMinutes < questionCount;

  async function schedule() {
    setBusy(true);
    setError("");
    try {
      await apiPost(`/institute/batches/${batch.id}/tests`, {
        title,
        opens_at: new Date(opens).toISOString(),
        closes_at: new Date(closes).toISOString(),
        duration_minutes: questionCount,
        chapters: usesBank ? picked.map((id) => ({ chapter_id: id, count: perChapter })) : [],
        question_ids: usesOwn ? ownIds : [],
        publish: true,
      });
      setAdding(false);
      setTitle("");
      setPicked([]);
      setOwnIds([]);
      qc.invalidateQueries({ queryKey: ["batch-tests", batch.id] });
      qc.invalidateQueries({ queryKey: ["batch-analytics", batch.id] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not schedule that test");
    } finally {
      setBusy(false);
    }
  }

  const rows = tests.data ?? [];
  const usable = (chapters.data ?? []).filter((c) => c.available >= perChapter);

  return (
    <div className="space-y-4">
      {error && <Callout tone="danger">{error}</Callout>}

      <Section
        title="Scheduled mocks"
        description="Everyone in the batch sits the same paper inside the same window — that is what makes the scores comparable."
        action={
          !adding ? (
            <button className="btn-ghost text-sm" onClick={() => setAdding(true)}>
              <Icon name="plus" size={15} />
              Schedule
            </button>
          ) : (
            <button className="link-action text-xs" onClick={() => setAdding(false)}>
              Cancel
            </button>
          )
        }
        variant={rows.length ? "flush" : undefined}
      >
        {adding && (
          <div className="mb-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
            <div>
              <div className="label">Where do the questions come from?</div>
              <div className="grid gap-2.5 sm:grid-cols-3">
                <SourcePick
                  icon="plus"
                  title="My own questions"
                  description="You already have the paper. Upload it or paste it in."
                  tags={[".csv", ".tsv", "paste"]}
                  hint="Most institutes start here"
                  selected={source === "own"}
                  onClick={() => setSource("own")}
                />
                <SourcePick
                  icon="layers"
                  title="Draw from the bank"
                  description="Pick chapters and counts; assembled from NCERT-traceable questions."
                  selected={source === "bank"}
                  onClick={() => setSource("bank")}
                />
                <SourcePick
                  icon="target"
                  title="Mix both"
                  description="Your questions on the topics you care about, plus a draw for the rest."
                  selected={source === "mix"}
                  onClick={() => setSource("mix")}
                />
              </div>
            </div>

            <input
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
              placeholder="Sunday Mock 1"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs text-slate-500">
                Opens
                <input
                  type="datetime-local"
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  value={opens}
                  onChange={(e) => setOpens(e.target.value)}
                />
              </label>
              <label className="text-xs text-slate-500">
                Closes
                <input
                  type="datetime-local"
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  value={closes}
                  onChange={(e) => setCloses(e.target.value)}
                />
              </label>
            </div>

            {usesOwn && (
              <OwnQuestionPicker
                chapters={chapters.data ?? []}
                selected={ownIds}
                onChange={setOwnIds}
              />
            )}

            {usesBank && (
            <label className="flex items-center gap-2 text-sm text-slate-600">
              Questions per chapter
              <input
                type="number"
                min={1}
                max={50}
                value={perChapter}
                onChange={(e) => setPerChapter(Math.max(1, Number(e.target.value)))}
                className="w-20 rounded-lg border border-slate-200 px-2 py-1 text-sm"
              />
            </label>
            )}

            {usesBank && (chapters.isLoading ? (
              <Spinner />
            ) : (
              <div className="max-h-52 space-y-1 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
                {usable.map((c) => (
                  <label
                    key={c.id}
                    className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50"
                  >
                    <input
                      type="checkbox"
                      checked={picked.includes(c.id)}
                      onChange={(e) =>
                        setPicked((p) =>
                          e.target.checked ? [...p, c.id] : p.filter((x) => x !== c.id),
                        )
                      }
                    />
                    <span className="min-w-0 flex-1 truncate text-slate-700">{c.title}</span>
                    <span className="shrink-0 text-xs text-slate-400">{c.available}</span>
                  </label>
                ))}
              </div>
            ))}

            <div className="flex flex-wrap items-center gap-3">
              <span className="t-caption">
                {questionCount} questions
                {source === "mix" && ownIds.length > 0 && drawnCount > 0
                  ? ` (${ownIds.length} yours, ${drawnCount} drawn)`
                  : ""}{" "}
                · {questionCount} min · window {windowMinutes} min
              </span>
              {windowTooShort && questionCount > 0 && (
                <Badge tone="amber">window shorter than the paper</Badge>
              )}
              <button
                className="btn-primary ml-auto"
                disabled={busy || title.length < 3 || questionCount === 0 || windowTooShort}
                onClick={schedule}
              >
                {busy ? "Building paper…" : "Schedule and publish"}
              </button>
            </div>
          </div>
        )}

        {tests.isLoading ? (
          <Spinner />
        ) : rows.length ? (
          <div>
            {rows.map((t) => (
              <div key={t.id} className="row">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-900">{t.title}</span>
                    {t.state === "live" ? (
                      <Badge tone="green">live now</Badge>
                    ) : t.state === "upcoming" ? (
                      <Badge tone="brand">upcoming</Badge>
                    ) : (
                      <Badge>closed</Badge>
                    )}
                  </div>
                  <div className="t-caption">
                    {t.total_questions} questions · {t.duration_minutes} min ·{" "}
                    {new Date(t.opens_at).toLocaleString(undefined, {
                      day: "numeric",
                      month: "short",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </div>
                </div>
                <span className="shrink-0 t-caption">
                  {t.sat_count} of {batch.student_count} sat
                </span>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            icon="monitor"
            title="No mocks scheduled"
            message="Pick chapters, set a window, and the paper is drawn from the bank."
          />
        )}
      </Section>
    </div>
  );
}

/* ---------------------------- student report ---------------------------- */

type StudentReportData = {
  full_name: string;
  email: string;
  roll_number: string | null;
  attempts: number;
  accuracy: number | null;
  tests_taken: number;
  average_score: number | null;
  guess_audit: {
    total_guesses: number;
    guess_accuracy: number | null;
    marks_from_guessing: number;
    better_to_skip: boolean;
    verdict: { headline: string; detail: string } | null;
  };
  weak_chapters: { title: string; marks_at_risk: number; mastery: number }[];
  readiness_band: { low: number; high: number; out_of: number; basis: string } | null;
};

/** The artefact a teacher prints and hands to a parent. */
function StudentReport({
  batchId,
  studentId,
  onClose,
}: {
  batchId: string;
  studentId: string;
  onClose: () => void;
}) {
  const report = useQuery({
    queryKey: ["student-report", batchId, studentId],
    queryFn: () =>
      apiGet<StudentReportData>(`/institute/batches/${batchId}/students/${studentId}`),
  });
  const r = report.data;

  return (
    <div className="card border-brand-200 bg-brand-50/30">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="t-heading">{r?.full_name ?? "Student"}</h3>
          <p className="t-caption">
            {r?.roll_number ? `Roll ${r.roll_number} · ` : ""}
            {r?.email}
          </p>
        </div>
        <button className="btn-ghost text-sm" onClick={onClose}>
          Close
        </button>
      </div>

      {report.isLoading || !r ? (
        <Spinner />
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <Stat label="Questions" value={r.attempts} />
            <Stat
              label="Accuracy"
              value={r.accuracy != null ? `${Math.round(r.accuracy * 100)}%` : "—"}
            />
            <Stat label="Tests sat" value={r.tests_taken} />
            <Stat
              label="Average"
              value={r.average_score != null ? Math.round(r.average_score) : "—"}
            />
          </div>

          {r.readiness_band ? (
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <div className="text-sm font-medium text-slate-900">
                Tracking {r.readiness_band.low}–{r.readiness_band.high} / {r.readiness_band.out_of}
              </div>
              <p className="mt-0.5 t-caption">{r.readiness_band.basis}</p>
            </div>
          ) : (
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 t-caption">
              Not enough practice yet for a score range. A full-length paper would give
              the clearest picture.
            </div>
          )}

          {r.guess_audit.verdict && (
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <div className="text-sm font-medium text-slate-900">
                {r.guess_audit.verdict.headline}
              </div>
              <p className="mt-0.5 t-caption">{r.guess_audit.verdict.detail}</p>
            </div>
          )}

          {r.weak_chapters.length > 0 && (
            <div>
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
                Losing the most marks
              </div>
              <div className="space-y-1.5">
                {r.weak_chapters.map((c) => (
                  <div key={c.title} className="flex items-center gap-3">
                    <span className="w-44 shrink-0 truncate text-sm text-slate-700">
                      {c.title}
                    </span>
                    <span className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                      <span
                        className="block h-full rounded-full bg-danger-400"
                        style={{ width: `${Math.min(100, Math.round((1 - c.mastery) * 100))}%` }}
                      />
                    </span>
                    <span className="w-20 shrink-0 text-right t-caption">
                      {c.marks_at_risk} marks
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* -------------------------- the teacher's own bank ------------------------ */

type BankQuestion = {
  id: string;
  stem: string;
  options: string[];
  answer_label: string;
  difficulty: string;
  chapter_id: string | null;
  chapter_title: string | null;
  times_served: number;
  accuracy: number | null;
};

/**
 * Pick from the questions this institute has uploaded, or upload more.
 *
 * The empty state matters more than the list: an institute using this for the
 * first time has nothing here, and "you have no questions" would be a dead end.
 * So the upload form *is* the empty state, and the questions it saves are
 * selected automatically — the common case is "I just uploaded this paper, now
 * run it", and making them tick forty boxes afterwards would be absurd.
 */
function OwnQuestionPicker({
  chapters,
  selected,
  onChange,
}: {
  chapters: DrawableChapter[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const qc = useQueryClient();
  const [uploading, setUploading] = useState(false);

  const bank = useQuery({
    queryKey: ["institute-questions"],
    queryFn: () => apiGet<BankQuestion[]>("/institute/questions"),
  });

  const rows = bank.data ?? [];
  const empty = !bank.isLoading && rows.length === 0;

  if (bank.isLoading) return <Spinner label="Loading your questions…" />;

  if (empty || uploading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div>
            <div className="text-sm font-medium text-slate-900">Upload your paper</div>
            <p className="t-caption">
              CSV or tab-separated. The answer key is read back for you to check before
              anything is saved.
            </p>
          </div>
          {!empty && (
            <button className="link-action text-xs" onClick={() => setUploading(false)}>
              Cancel
            </button>
          )}
        </div>
        <PaperUpload
          chapters={chapters}
          onSaved={(ids) => {
            // Straight into the paper. They uploaded it to use it.
            onChange([...selected, ...ids]);
            setUploading(false);
            qc.invalidateQueries({ queryKey: ["institute-questions"] });
          }}
        />
      </div>
    );
  }

  const allSelected = selected.length === rows.length;

  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-3 py-2">
        <span className="text-sm font-medium text-slate-900">
          Your questions
          <span className="ml-2 font-normal t-caption">
            {selected.length} of {rows.length} selected
          </span>
        </span>
        <div className="flex items-center gap-3">
          <button
            className="link-action text-xs"
            onClick={() => onChange(allSelected ? [] : rows.map((r) => r.id))}
          >
            {allSelected ? "Clear" : "Select all"}
          </button>
          <button className="link-action text-xs" onClick={() => setUploading(true)}>
            Upload more
          </button>
        </div>
      </div>
      <div className="max-h-60 overflow-y-auto p-2">
        {rows.map((q) => (
          <label
            key={q.id}
            className="flex cursor-pointer items-start gap-2 rounded px-2 py-1.5 text-sm hover:bg-slate-50"
          >
            <input
              type="checkbox"
              className="mt-1"
              checked={selected.includes(q.id)}
              onChange={(e) =>
                onChange(
                  e.target.checked
                    ? [...selected, q.id]
                    : selected.filter((x) => x !== q.id),
                )
              }
            />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-slate-800">{q.stem}</span>
              <span className="block t-caption">
                answer {q.answer_label}
                {q.chapter_title ? ` · ${q.chapter_title}` : " · untagged"}
                {/* Withheld below ten servings — an accuracy from three answers
                    reads as fact and is not one. */}
                {q.accuracy !== null
                  ? ` · ${Math.round(q.accuracy * 100)}% get it right`
                  : ""}
              </span>
            </span>
          </label>
        ))}
      </div>
    </div>
  );
}
