"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, PageHeader, EmptyState } from "@/components/ui";

export default function BooksPage() {
  return (
    <Shell requireRole="student">
      <Books />
    </Shell>
  );
}

type Chapter = {
  id: string;
  title: string;
  ncert_class: string;
  chapter_number: number | null;
  has_content: boolean;
  progress_percent: number;
  branch: string;
};
type Book = { subject: string; branch: string; title: string; chapters: Chapter[] };

const SUBJECT_ORDER = ["biology", "physics", "chemistry"];
const CLASS_LABEL: Record<string, string> = { class_11: "Class 11", class_12: "Class 12" };
const BRANCH_LABEL: Record<string, string> = { botany: "Botany", zoology: "Zoology" };

function Books() {
  const books = useQuery<Book[]>({ queryKey: ["books"], queryFn: () => apiGet("/books") });

  // Merge the per-branch "books" into one group per subject, tagging each chapter
  // with its branch, then group chapters by NCERT class.
  const bySubject = new Map<string, Chapter[]>();
  for (const b of books.data ?? []) {
    const list = bySubject.get(b.subject) ?? [];
    for (const ch of b.chapters) list.push({ ...ch, branch: b.branch });
    bySubject.set(b.subject, list);
  }
  const subjects = [...bySubject.keys()].sort(
    (a, b) => (SUBJECT_ORDER.indexOf(a) + 99) - (SUBJECT_ORDER.indexOf(b) + 99),
  );

  return (
    <div className="space-y-8 animate-fade-up">
      <PageHeader
        eyebrow="Learn"
        title="Read"
        subtitle="Read your NCERT textbooks with a tutor beside you — highlight, take notes, ask doubts, and practice as you go."
      />

      {books.isLoading ? (
        <Spinner />
      ) : subjects.length === 0 ? (
        <EmptyState icon="read" title="No books yet" message="Readable chapters will appear here." />
      ) : (
        subjects.map((subject) => {
          const chapters = bySubject.get(subject) ?? [];
          // group by class, each class sorted by chapter number
          const classes = [...new Set(chapters.map((c) => c.ncert_class))].sort();
          const done = chapters.filter((c) => c.progress_percent >= 95).length;
          return (
            <section key={subject}>
              <div className="mb-3 flex items-baseline justify-between">
                <h2 className="text-lg font-bold capitalize text-slate-900">{subject}</h2>
                <span className="text-xs text-slate-400">
                  {chapters.length} chapter{chapters.length === 1 ? "" : "s"}
                  {done > 0 ? ` · ${done} completed` : ""}
                </span>
              </div>

              <div className="space-y-5">
                {classes.map((cls) => {
                  const rows = chapters
                    .filter((c) => c.ncert_class === cls)
                    .sort((a, b) => (a.chapter_number ?? 0) - (b.chapter_number ?? 0));
                  return (
                    <div key={cls}>
                      <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
                        {CLASS_LABEL[cls] ?? cls}
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {rows.map((ch) => (
                          <ChapterRow key={ch.id} ch={ch} showBranch={subject === "biology"} />
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          );
        })
      )}
    </div>
  );
}

function ChapterRow({ ch, showBranch }: { ch: Chapter; showBranch: boolean }) {
  const pct = Math.round(ch.progress_percent || 0);
  const started = pct > 0;
  return (
    <Link
      href={`/read/${ch.id}`}
      className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 transition hover:border-brand-300 hover:bg-brand-50/40"
    >
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-sm font-semibold text-slate-500 group-hover:bg-brand-100 group-hover:text-brand-700">
        {ch.chapter_number ?? "•"}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium text-slate-800">{ch.title}</div>
        <div className="mt-0.5 flex items-center gap-2">
          {showBranch && BRANCH_LABEL[ch.branch] && (
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-500">
              {BRANCH_LABEL[ch.branch]}
            </span>
          )}
          {started ? (
            <div className="flex flex-1 items-center gap-1.5">
              <div className="h-1 w-full max-w-[90px] overflow-hidden rounded-full bg-slate-100">
                <div className="h-full rounded-full bg-brand-500" style={{ width: `${pct}%` }} />
              </div>
              <span className="text-[11px] font-medium text-brand-600">{pct}%</span>
            </div>
          ) : (
            <span className="text-[11px] text-slate-400 group-hover:text-brand-500">Not started</span>
          )}
        </div>
      </div>
      <span className="shrink-0 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-500">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M9 6l6 6-6 6" />
        </svg>
      </span>
    </Link>
  );
}
