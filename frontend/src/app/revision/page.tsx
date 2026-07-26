"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Bar, Badge, PageHeader, EmptyState } from "@/components/ui";

export default function RevisionPage() {
  return (
    <Shell requireRole="student">
      <Revision />
    </Shell>
  );
}

const QUALITY = [
  [0, "Blackout", "bg-rose-500 hover:bg-rose-600"],
  [2, "Hard", "bg-amber-500 hover:bg-amber-600"],
  [3, "OK", "bg-yellow-500 hover:bg-yellow-600"],
  [4, "Good", "bg-lime-500 hover:bg-lime-600"],
  [5, "Easy", "bg-emerald-500 hover:bg-emerald-600"],
] as const;

function Revision() {
  const qc = useQueryClient();
  const [showAnswer, setShowAnswer] = useState<Record<string, boolean>>({});
  const due = useQuery({ queryKey: ["due"], queryFn: () => apiGet("/revision/due?include_upcoming=true") });

  async function review(id: string, quality: number) {
    await apiPost(`/revision/${id}/review`, { quality });
    await qc.invalidateQueries({ queryKey: ["due"] });
    await qc.invalidateQueries({ queryKey: ["dashboard"] });
  }

  if (due.isLoading) return <Spinner />;
  const items = due.data || [];
  const dueNow = items.filter((i: any) => i.overdue_days >= 0 && new Date(i.next_revision_at) <= new Date());

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        eyebrow="Practise"
        title="Revision"
        subtitle={`Spaced repetition schedules each concept for the right moment. ${dueNow.length} due now.`}
      />
      {items.length === 0 && (
        <EmptyState
          icon="refresh"
          title="Nothing scheduled yet"
          message="Practice some concepts and they'll enter your revision cycle automatically."
          action={
            <Link href="/practice" className="btn-primary">
              Practice now
            </Link>
          }
        />
      )}
      <div className="space-y-4">
        {items.map((it: any) => (
          <div key={it.schedule_id} className="card">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-slate-900">{it.concept_title}</span>
                <Badge>{it.subject}</Badge>
                {it.overdue_days > 0 && <Badge tone="red">{it.overdue_days}d overdue</Badge>}
              </div>
              <span className="text-xs text-slate-400">
                next: {it.next_revision_at} · reviewed {it.review_count}×
              </span>
            </div>
            <div className="mb-3">
              <div className="mb-1 text-xs text-slate-400">retention</div>
              <Bar value={it.retention_score} color="bg-emerald-500" />
            </div>
            {showAnswer[it.schedule_id] ? (
              <>
                <p className="mb-3 rounded-xl bg-slate-50 p-3 text-sm leading-relaxed">{it.concept_summary}</p>
                <div className="text-sm text-slate-500">How well did you recall it?</div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {QUALITY.map(([q, label, color]) => (
                    <button
                      key={q}
                      onClick={() => review(it.schedule_id, q as number)}
                      className={`${color} rounded-xl px-3.5 py-1.5 text-sm font-medium text-white transition active:scale-95`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <button className="btn-ghost" onClick={() => setShowAnswer((s) => ({ ...s, [it.schedule_id]: true }))}>
                Show summary & rate recall
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
