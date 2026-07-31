"use client";

/**
 * Study Material — the shelf, organised the way the syllabus is.
 *
 * This screen used to group by institute. That answers *"who set this"*, which
 * matters enormously for a worksheet due on Friday and not at all for notes a
 * student opens because they are revising Genetics tonight. It also collapses
 * the moment Physics arrives: a student in three institutes gets nine
 * undifferentiated lists.
 *
 * So the two jobs are separated.
 *
 *  1. **A deadline lane at the top.** Assignments with a due date, nothing
 *     else, smallest possible. Urgency is a different question from browsing
 *     and deserves its own space rather than a badge buried in a list.
 *  2. **A syllabus-shaped library beneath it** — subject → class → unit →
 *     chapter, identical to Practice and to the NCERT index. Three sources sit
 *     together under the chapter they belong to, each carrying a badge: the
 *     platform's NCERT text, the institutes' uploads, and the student's own
 *     highlights.
 *
 * Two consequences worth stating, because they are the point:
 *
 *  - **Physics and Chemistry are two more tabs, not a rewrite.** Nothing here
 *    names a subject. The tabs are derived from whatever the syllabus endpoint
 *    returns, so seeding Physics content is a data change with no code change.
 *  - **Chapters with nothing in them still appear.** A student can see the
 *    shape of the syllabus and what is missing from it, which an
 *    only-show-what-exists list cannot express.
 *
 * Files download through an authenticated route rather than a direct URL. That
 * is deliberate on the server side too: there is no static mount, so a link
 * copied out of this page and pasted by someone else's student does not work.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet, getAccess } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, EmptyState, Icon, PageHeader, Section, Spinner, Tabs } from "@/components/ui";

export default function MaterialPage() {
  return (
    <Shell requireRole="student">
      <Material />
    </Shell>
  );
}

// ------------------------------------------------------------------- types
type Shared = {
  id: string;
  kind: "notes" | "assignment" | "video" | "reference";
  title: string;
  description: string | null;
  institute_name: string;
  batch_name: string | null;
  chapter_id: string | null;
  chapter_title: string | null;
  subject: string | null;
  ncert_class: string | null;
  unit_number: number | null;
  unit_title: string | null;
  chapter_number: number | null;
  weightage_marks: number | null;
  topic: string | null;
  due_on: string | null;
  is_file: boolean;
  original_filename: string | null;
  size_bytes: number | null;
  external_url: string | null;
  created_at: string;
};

type SyllabusChapter = {
  id: string;
  title: string;
  subject: string;
  ncert_class: string;
  chapter_number: number | null;
  unit_number: number | null;
  unit_title: string | null;
  weightage_marks: number | null;
};

type Book = { subject: string; chapters: { id: string; progress_percent: number }[] };

const KIND_LABEL: Record<string, string> = {
  notes: "Notes",
  assignment: "Assignment",
  video: "Video",
  reference: "Reference",
};

const CLASS_LABEL: Record<string, string> = { class_11: "Class 11", class_12: "Class 12" };
const ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];

function fileSize(bytes: number | null): string {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * "tomorrow" beats "1 Aug" for anything inside a few days, and the reverse is
 * true past that. A student reads a date and has to do arithmetic; they read
 * "Friday" and know whether tonight is the night.
 */
function dueLabel(iso: string): { text: string; tone: "red" | "amber" | "slate" } {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const due = new Date(`${iso}T00:00:00`);
  const days = Math.round((due.getTime() - today.getTime()) / 86_400_000);
  if (days < 0) return { text: days === -1 ? "yesterday" : `${-days} days ago`, tone: "red" };
  if (days === 0) return { text: "today", tone: "red" };
  if (days === 1) return { text: "tomorrow", tone: "amber" };
  if (days <= 6)
    return {
      text: due.toLocaleDateString(undefined, { weekday: "long" }),
      tone: days <= 3 ? "amber" : "slate",
    };
  return {
    text: due.toLocaleDateString(undefined, { day: "numeric", month: "short" }),
    tone: "slate",
  };
}

// ------------------------------------------------------------------ grouping
type Row =
  | { source: "platform"; chapterId: string; progress: number }
  | { source: "institute"; item: Shared }
  | { source: "you"; chapterId: string; count: number };

type ChapterNode = { chapter: SyllabusChapter; rows: Row[] };
type UnitNode = {
  key: string;
  number: number | null;
  title: string | null;
  chapters: ChapterNode[];
};
type ClassNode = { key: string; label: string; units: UnitNode[] };

/**
 * Builds the tree from the syllabus, then hangs content off it — rather than
 * building it from the content, which is what makes empty chapters visible.
 */
function buildTree(
  chapters: SyllabusChapter[],
  itemsByChapter: Map<string, Shared[]>,
  readable: Map<string, number>,
  highlights: Record<string, number>,
): ClassNode[] {
  const classes: ClassNode[] = [];
  for (const c of chapters) {
    let cls = classes.find((x) => x.key === c.ncert_class);
    if (!cls) {
      cls = { key: c.ncert_class, label: CLASS_LABEL[c.ncert_class] ?? c.ncert_class, units: [] };
      classes.push(cls);
    }
    const unitKey = c.unit_number == null ? "none" : String(c.unit_number);
    let unit = cls.units.find((u) => u.key === unitKey);
    if (!unit) {
      unit = { key: unitKey, number: c.unit_number, title: c.unit_title, chapters: [] };
      cls.units.push(unit);
    }

    const rows: Row[] = [];
    if (readable.has(c.id))
      rows.push({ source: "platform", chapterId: c.id, progress: readable.get(c.id) ?? 0 });
    for (const item of itemsByChapter.get(c.id) ?? []) rows.push({ source: "institute", item });
    if (highlights[c.id]) rows.push({ source: "you", chapterId: c.id, count: highlights[c.id] });

    unit.chapters.push({ chapter: c, rows });
  }
  classes.sort((a, b) => a.key.localeCompare(b.key));
  return classes;
}

// -------------------------------------------------------------------- screen
function Material() {
  const [busy, setBusy] = useState("");
  const [subjectTab, setSubjectTab] = useState<string>("");
  const [open, setOpen] = useState<Set<string>>(new Set());

  const shared = useQuery({
    queryKey: ["shared-content"],
    queryFn: () => apiGet<Shared[]>("/content/shared"),
  });
  const syllabus = useQuery({
    queryKey: ["practice-chapters"],
    queryFn: () => apiGet<SyllabusChapter[]>("/practice/chapters"),
  });
  const books = useQuery({
    queryKey: ["books"],
    queryFn: () => apiGet<Book[]>("/books"),
  });
  const highlights = useQuery({
    queryKey: ["annotation-summary"],
    queryFn: () => apiGet<Record<string, number>>("/books/annotations/summary"),
  });

  /**
   * Fetch with the auth header, then hand the blob to the browser. An anchor
   * straight to the API would arrive without a token and 401 — the file route
   * is authenticated precisely so a copied link is worthless to anyone else.
   */
  async function download(item: Shared) {
    setBusy(item.id);
    try {
      const res = await fetch(`/api/v1/content/shared/${item.id}/download`, {
        headers: { Authorization: `Bearer ${getAccess() ?? ""}` },
      });
      if (!res.ok) throw new Error();
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = item.original_filename ?? item.title;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      // Left silent on purpose: the row stays, and a retry is one tap away.
    } finally {
      setBusy("");
    }
  }

  const items = useMemo(() => shared.data ?? [], [shared.data]);
  const chapters = useMemo(() => syllabus.data ?? [], [syllabus.data]);

  const subjects = useMemo(() => {
    const seen: string[] = [];
    for (const c of chapters) if (!seen.includes(c.subject)) seen.push(c.subject);
    return seen;
  }, [chapters]);

  const active = subjectTab || subjects[0] || "";

  const readable = useMemo(() => {
    const m = new Map<string, number>();
    for (const b of books.data ?? []) for (const ch of b.chapters) m.set(ch.id, ch.progress_percent);
    return m;
  }, [books.data]);

  const itemsByChapter = useMemo(() => {
    const m = new Map<string, Shared[]>();
    for (const it of items) {
      if (!it.chapter_id) continue;
      m.set(it.chapter_id, [...(m.get(it.chapter_id) ?? []), it]);
    }
    return m;
  }, [items]);

  // Everything with no chapter: timetables, syllabus documents, exam-day
  // checklists. Forcing them into a chapter is how they get lost.
  const untagged = useMemo(() => items.filter((i) => !i.chapter_id), [items]);

  // The deadline lane. Only things with a date, only the next fortnight and
  // anything already overdue — a due date three weeks out is not urgent, and
  // putting it here is how the lane becomes ignorable.
  const due = useMemo(() => {
    const horizon = new Date();
    horizon.setHours(0, 0, 0, 0);
    horizon.setDate(horizon.getDate() + 14);
    return items
      .filter((i) => i.due_on && new Date(`${i.due_on}T00:00:00`) <= horizon)
      .sort((a, b) => (a.due_on ?? "").localeCompare(b.due_on ?? ""));
  }, [items]);

  const tree = useMemo(
    () =>
      buildTree(
        chapters.filter((c) => c.subject === active),
        itemsByChapter,
        readable,
        highlights.data ?? {},
      ),
    [chapters, active, itemsByChapter, readable, highlights.data],
  );

  function toggle(id: string) {
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const loading = shared.isLoading || syllabus.isLoading;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Learn"
        title="Study material"
        subtitle="Your text, your institutes' notes and your own highlights — by chapter."
      />

      {due.length > 0 && (
        <Section
          title="Due soon"
          description="Everything else can wait."
          variant="flush"
        >
          <div>
            {due.map((item) => {
              const label = dueLabel(item.due_on!);
              return (
                <div key={item.id} className="row">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium text-slate-900">
                        {item.title}
                      </span>
                      <Badge tone={label.tone}>
                        due {label.text}
                      </Badge>
                    </div>
                    <div className="t-caption">
                      {item.institute_name}
                      {item.chapter_title ? ` · ${item.chapter_title}` : ""}
                    </div>
                  </div>
                  <ItemAction item={item} busy={busy === item.id} onDownload={download} />
                </div>
              );
            })}
          </div>
        </Section>
      )}

      {loading ? (
        <Spinner label="Loading your shelf…" />
      ) : chapters.length === 0 ? (
        <EmptyState
          icon="book"
          title="Nothing here yet"
          message="Your syllabus will appear here once content is loaded."
        />
      ) : (
        <>
          {subjects.length > 1 && (
            <Tabs
              value={active}
              onChange={setSubjectTab}
              tabs={subjects.map((s) => ({
                key: s,
                label: s.charAt(0).toUpperCase() + s.slice(1),
              }))}
            />
          )}

          {tree.map((cls) => (
            <div key={cls.key} className="space-y-4">
              <div className="border-b border-slate-100 pb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                {cls.label}
              </div>
              {cls.units.map((unit) => (
                <div key={unit.key}>
                  <div className="mb-2 text-sm font-medium text-slate-700">
                    {unit.number != null && unit.title
                      ? `Unit ${ROMAN[unit.number] ?? unit.number} · ${unit.title}`
                      : "Other chapters"}
                  </div>
                  <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                    {unit.chapters.map((node) => (
                      <ChapterRow
                        key={node.chapter.id}
                        node={node}
                        expanded={open.has(node.chapter.id)}
                        onToggle={() => toggle(node.chapter.id)}
                        busy={busy}
                        onDownload={download}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ))}

          {untagged.length > 0 && (
            <Section
              title="Not tied to a chapter"
              description="Timetables, notices, anything with no chapter."
              variant="flush"
            >
              <div>
                {untagged.map((item) => (
                  <div key={item.id} className="row">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">
                          {item.title}
                        </span>
                        <Badge>{KIND_LABEL[item.kind] ?? item.kind}</Badge>
                      </div>
                      <div className="t-caption">
                        {item.institute_name}
                        {item.batch_name ? ` · ${item.batch_name}` : ""}
                        {item.is_file ? ` · ${fileSize(item.size_bytes)}` : ""}
                      </div>
                    </div>
                    <ItemAction item={item} busy={busy === item.id} onDownload={download} />
                  </div>
                ))}
              </div>
            </Section>
          )}
        </>
      )}
    </div>
  );
}

// --------------------------------------------------------------- chapter row
function ChapterRow({
  node,
  expanded,
  onToggle,
  busy,
  onDownload,
}: {
  node: ChapterNode;
  expanded: boolean;
  onToggle: () => void;
  busy: string;
  onDownload: (item: Shared) => void;
}) {
  const { chapter, rows } = node;
  const fromInstitute = rows.filter((r) => r.source === "institute").length;
  const hasText = rows.some((r) => r.source === "platform");
  const hasMine = rows.some((r) => r.source === "you");
  const empty = rows.length === 0;

  const summary = [
    hasText ? "NCERT text" : "",
    fromInstitute ? `${fromInstitute} from your institute` : "",
    hasMine ? "your highlights" : "",
  ].filter(Boolean);

  return (
    <div className="border-b border-slate-100 last:border-b-0">
      <button
        onClick={onToggle}
        disabled={empty}
        className={`flex w-full items-center gap-3 px-4 py-3 text-left transition ${
          empty ? "cursor-default" : "hover:bg-slate-50"
        }`}
      >
        <span className="w-6 shrink-0 text-xs tabular-nums text-slate-400">
          {chapter.chapter_number ?? "–"}.
        </span>
        <span className="min-w-0 flex-1">
          <span
            className={`block truncate text-sm ${
              empty ? "text-slate-400" : "font-medium text-slate-900"
            }`}
          >
            {chapter.title}
          </span>
          <span className="block t-caption">
            {[
              chapter.weightage_marks ? `~${chapter.weightage_marks} marks` : "",
              ...(empty ? ["nothing here yet"] : summary),
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </span>
        {!empty && <Icon name={expanded ? "chevronDown" : "chevronRight"} size={16} />}
      </button>

      {expanded && (
        <div className="bg-slate-50/60 px-4 pb-3 pl-12">
          {rows.map((row, i) => (
            <SourceRow key={i} row={row} busy={busy} onDownload={onDownload} />
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * One line, whatever it came from. The badge is the whole point: three sources
 * in one shelf only works if a student can tell at a glance whether a line is
 * the textbook, their teacher, or something they wrote themselves.
 */
function SourceRow({
  row,
  busy,
  onDownload,
}: {
  row: Row;
  busy: string;
  onDownload: (item: Shared) => void;
}) {
  if (row.source === "platform") {
    return (
      <div className="flex items-center gap-3 border-t border-slate-200/70 py-2 first:border-t-0">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm text-slate-800">NCERT chapter</span>
            <Badge tone="brand">Platform</Badge>
          </div>
          {row.progress > 0 && <div className="t-caption">{Math.round(row.progress)}% read</div>}
        </div>
        <Link className="link-action shrink-0 text-xs" href={`/read/${row.chapterId}`}>
          {row.progress > 0 ? "Continue" : "Read"}
        </Link>
      </div>
    );
  }

  if (row.source === "you") {
    return (
      <div className="flex items-center gap-3 border-t border-slate-200/70 py-2 first:border-t-0">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm text-slate-800">My highlights ({row.count})</span>
            <Badge tone="green">You</Badge>
          </div>
        </div>
        <Link className="link-action shrink-0 text-xs" href="/revision">
          Review
        </Link>
      </div>
    );
  }

  const item = row.item;
  return (
    <div className="flex items-center gap-3 border-t border-slate-200/70 py-2 first:border-t-0">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate text-sm text-slate-800">{item.title}</span>
          <Badge>{KIND_LABEL[item.kind] ?? item.kind}</Badge>
          {item.due_on && <Badge tone="amber">due {dueLabel(item.due_on).text}</Badge>}
        </div>
        <div className="t-caption">
          {item.institute_name}
          {item.is_file ? ` · ${fileSize(item.size_bytes)}` : ""}
          {item.topic ? ` · ${item.topic}` : ""}
        </div>
      </div>
      <ItemAction item={item} busy={busy === item.id} onDownload={onDownload} />
    </div>
  );
}

function ItemAction({
  item,
  busy,
  onDownload,
}: {
  item: Shared;
  busy: boolean;
  onDownload: (item: Shared) => void;
}) {
  if (item.is_file)
    return (
      <button
        className="link-action shrink-0 text-xs"
        disabled={busy}
        onClick={() => onDownload(item)}
      >
        {busy ? "Opening…" : "Download"}
      </button>
    );
  if (item.external_url)
    return (
      <a
        className="link-action inline-flex shrink-0 items-center gap-1 text-xs"
        href={item.external_url}
        target="_blank"
        rel="noopener noreferrer"
      >
        {item.kind === "video" ? "Watch" : "Open"}
        <Icon name="arrowRight" size={13} />
      </a>
    );
  return null;
}
