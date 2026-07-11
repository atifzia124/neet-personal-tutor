"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Badge, PageHeader } from "@/components/ui";

export default function SyllabusPage() {
  return (
    <Shell requireRole="student">
      <Syllabus />
    </Shell>
  );
}

function Syllabus() {
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: () => apiGet("/content/subjects") });
  const [openSubject, setOpenSubject] = useState<string | null>(null);

  return (
    <div className="space-y-4 animate-fade-up">
      <PageHeader title="NEET Syllabus" subtitle="Browse concepts. Everything the tutor teaches is grounded here." />
      {subjects.isLoading ? (
        <Spinner />
      ) : (
        subjects.data?.map((s: any) => (
          <div key={s.id} className="card">
            <button
              className="flex w-full items-center justify-between"
              onClick={() => setOpenSubject(openSubject === s.id ? null : s.id)}
            >
              <span className="flex items-center gap-2 font-semibold capitalize text-slate-900">
                {s.name}
                {s.branch !== "not_applicable" ? ` · ${s.branch}` : ""}
                <Badge tone="brand">{s.neet_weightage_marks} marks</Badge>
              </span>
              <span className={`text-slate-400 transition-transform ${openSubject === s.id ? "rotate-45" : ""}`}>＋</span>
            </button>
            {openSubject === s.id && <Chapters subjectId={s.id} />}
          </div>
        ))
      )}
    </div>
  );
}

function Chapters({ subjectId }: { subjectId: string }) {
  const chapters = useQuery({
    queryKey: ["chapters", subjectId],
    queryFn: () => apiGet(`/content/subjects/${subjectId}/chapters`),
  });
  return (
    <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
      {chapters.isLoading ? <Spinner /> : chapters.data?.map((ch: any) => <ChapterRow key={ch.id} chapter={ch} />)}
    </div>
  );
}

function ChapterRow({ chapter }: { chapter: any }) {
  const [open, setOpen] = useState(false);
  const concepts = useQuery({
    queryKey: ["concepts", chapter.id],
    queryFn: () => apiGet(`/content/chapters/${chapter.id}/concepts`),
    enabled: open,
  });
  return (
    <div className="rounded-xl bg-slate-50 p-3.5">
      <button className="flex w-full items-center justify-between text-sm font-medium" onClick={() => setOpen(!open)}>
        <span>
          {chapter.title} <span className="text-xs text-slate-400">({chapter.ncert_class.replace("_", " ")})</span>
        </span>
        <span className={`text-slate-400 transition-transform ${open ? "rotate-45" : ""}`}>＋</span>
      </button>
      {open && (
        <ul className="mt-2 space-y-2">
          {concepts.isLoading ? (
            <Spinner />
          ) : (
            concepts.data?.map((c: any) => (
              <li key={c.id} className="rounded-xl bg-white p-3.5 text-sm shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
                <div className="flex items-center justify-between">
                  <span className="font-medium">{c.title}</span>
                  {c.difficulty_baseline && <Badge>difficulty {c.difficulty_baseline}/5</Badge>}
                </div>
                {c.summary && <p className="mt-1 leading-relaxed text-slate-500">{c.summary}</p>}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
