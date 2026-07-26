"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, PageHeader, Spinner, Stat } from "@/components/ui";

export default function AdminPage() {
  return (
    <Shell requireRole="admin">
      <Admin />
    </Shell>
  );
}

function Admin() {
  const qc = useQueryClient();
  const stats = useQuery({ queryKey: ["admin-stats"], queryFn: () => apiGet("/admin/stats") });
  const queue = useQuery({ queryKey: ["review-queue"], queryFn: () => apiGet("/admin/questions?status=pending_review") });
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: () => apiGet("/content/subjects") });
  const fbStats = useQuery({ queryKey: ["fb-stats"], queryFn: () => apiGet("/admin/feedback/stats") });
  const fbQueue = useQuery({ queryKey: ["fb-queue"], queryFn: () => apiGet("/admin/feedback?status=open") });
  const ops = useQuery({ queryKey: ["ai-ops"], queryFn: () => apiGet("/admin/ops/ai?window_days=30") });

  const [gen, setGen] = useState({ subjectId: "", chapterId: "", conceptId: "", difficulty: "medium" });
  const [msg, setMsg] = useState("");

  async function resolveFb(id: string, status: string) {
    await apiPost(`/admin/feedback/${id}/resolve?status=${status}`);
    await qc.invalidateQueries({ queryKey: ["fb-queue"] });
    await qc.invalidateQueries({ queryKey: ["fb-stats"] });
  }

  async function refresh() {
    await qc.invalidateQueries({ queryKey: ["review-queue"] });
    await qc.invalidateQueries({ queryKey: ["admin-stats"] });
  }
  async function decide(id: string, action: "approve" | "reject") {
    await apiPost(`/admin/questions/${id}/${action}`);
    await refresh();
  }
  async function generate() {
    setMsg("");
    if (!gen.conceptId) { setMsg("Pick a concept first."); return; }
    try {
      await apiPost("/admin/questions/generate", {
        concept_id: gen.conceptId, difficulty: gen.difficulty, count: 1,
      });
      setMsg("Generated — awaiting your review below.");
      await refresh();
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Generation failed");
    }
  }

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        title="Content Operations"
        subtitle="The human QA gate. Nothing reaches a student until it is reviewed here."
      />

      {stats.data && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Stat label="Students" value={stats.data.students} />
          <Stat label="Questions" value={stats.data.questions_total} />
          <Stat label="Pending review" value={stats.data.questions_pending_review} />
          <Stat label="Attempts" value={stats.data.attempts_total} />
        </div>
      )}

      {fbStats.data && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Stat label="Open feedback" value={fbStats.data.open} />
          <Stat label="Reports" value={fbStats.data.reports} />
          <Stat label="👍 Helpful" value={fbStats.data.thumbs_up} />
          <Stat label="👎 Not helpful" value={fbStats.data.thumbs_down} />
        </div>
      )}

      {ops.data && (
        <div className="card">
          <h2 className="mb-3 font-semibold">AI health (last {ops.data.window_days} days)</h2>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <Stat label="Tutor answers" value={ops.data.tutor_messages} />
            <Stat label="Grounded" value={`${Math.round(ops.data.grounded_rate * 100)}%`} sub="cited from NCERT" />
            <Stat label="LLM cost" value={`$${ops.data.total_cost_usd.toFixed(4)}`}
              sub={`$${ops.data.cost_per_message_usd.toFixed(5)}/answer`} />
            <Stat label="Avg latency" value={`${Math.round(ops.data.avg_latency_ms)}ms`} />
          </div>
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {Object.entries(ops.data.by_prompt_version || {}).map(([v, n]: any) => (
              <Badge key={v} tone="brand">{v}: {n}</Badge>
            ))}
            {ops.data.helpful_rate != null && (
              <Badge tone="green">helpful {Math.round(ops.data.helpful_rate * 100)}%</Badge>
            )}
            {ops.data.report_rate != null && (
              <Badge tone="amber">report rate {Math.round(ops.data.report_rate * 100)}%</Badge>
            )}
          </div>
        </div>
      )}

      <div className="card">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-semibold">Feedback queue — the accuracy loop</h2>
          <span className="text-sm text-slate-400">{fbQueue.data?.length || 0} open</span>
        </div>
        {fbQueue.isLoading ? <Spinner /> : fbQueue.data?.length ? (
          <div className="space-y-3">
            {fbQueue.data.map((f: any) => (
              <div key={f.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="mb-1 flex items-center gap-2">
                  <Badge tone={f.rating === "report" ? "red" : f.rating === "down" ? "amber" : "green"}>
                    {f.rating === "report" ? `report: ${f.reason || "—"}` : f.rating}
                  </Badge>
                  <span className="text-xs text-slate-400">{f.context_snapshot?.prompt_ref}</span>
                </div>
                {f.context_snapshot?.content && (
                  <p className="mb-2 line-clamp-3 text-slate-600">{f.context_snapshot.content}</p>
                )}
                <div className="flex gap-2">
                  <button className="btn-ghost" onClick={() => resolveFb(f.id, "reviewed")}>Mark reviewed</button>
                  <button className="btn-ghost" onClick={() => resolveFb(f.id, "dismissed")}>Dismiss</button>
                </div>
              </div>
            ))}
          </div>
        ) : <p className="text-sm text-slate-500">No open feedback. Your beta users will fill this as they use the tutor.</p>}
      </div>

      <div className="card">
        <h2 className="mb-3 font-semibold">Generate AI question (grounded, review-gated)</h2>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="label">Subject</label>
            <select className="input" value={gen.subjectId}
              onChange={(e) => setGen({ ...gen, subjectId: e.target.value, chapterId: "", conceptId: "" })}>
              <option value="">—</option>
              {subjects.data?.map((s: any) => (
                <option key={s.id} value={s.id}>{s.name}{s.branch !== "not_applicable" ? ` · ${s.branch}` : ""}</option>
              ))}
            </select>
          </div>
          <ChapterConceptPicker subjectId={gen.subjectId}
            onConcept={(id) => setGen({ ...gen, conceptId: id })} />
          <div>
            <label className="label">Difficulty</label>
            <select className="input" value={gen.difficulty}
              onChange={(e) => setGen({ ...gen, difficulty: e.target.value })}>
              {["easy", "medium", "hard", "neet_level"].map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <button className="btn-primary" onClick={generate}>Generate</button>
        </div>
        {msg && <p className="mt-2 text-sm text-slate-500">{msg}</p>}
      </div>

      <div className="card">
        <h2 className="mb-3 font-semibold">Review queue ({queue.data?.length || 0})</h2>
        {queue.isLoading ? <Spinner /> : queue.data?.length ? (
          <div className="space-y-4">
            {queue.data.map((q: any) => (
              <div key={q.id} className="rounded-lg border border-slate-200 p-4">
                <div className="mb-2 flex items-center gap-2">
                  <Badge tone="brand">{q.difficulty.replace("_", " ")}</Badge>
                  <Badge>{q.origin}</Badge>
                  <span className="text-sm text-slate-400">{q.concept_title}</span>
                </div>
                <p className="mb-2 font-medium">{q.stem}</p>
                <ul className="mb-2 space-y-1 text-sm">
                  {q.options.map((o: any) => (
                    <li key={o.label} className={o.is_correct ? "font-medium text-emerald-700" : ""}>
                      {o.label}. {o.text} {o.is_correct && "✓"}
                    </li>
                  ))}
                </ul>
                <p className="mb-3 text-sm text-slate-500">Explanation: {q.correct_explanation}</p>
                <div className="flex gap-2">
                  <button className="btn-primary" onClick={() => decide(q.id, "approve")}>Approve</button>
                  <button className="btn-ghost" onClick={() => decide(q.id, "reject")}>Reject</button>
                </div>
              </div>
            ))}
          </div>
        ) : <p className="text-sm text-slate-500">Queue is empty. Generate a question above.</p>}
      </div>
    </div>
  );
}

function ChapterConceptPicker({ subjectId, onConcept }: { subjectId: string; onConcept: (id: string) => void }) {
  const [chapterId, setChapterId] = useState("");
  const chapters = useQuery({
    queryKey: ["chapters", subjectId],
    queryFn: () => apiGet(`/content/subjects/${subjectId}/chapters`),
    enabled: !!subjectId,
  });
  const concepts = useQuery({
    queryKey: ["concepts", chapterId],
    queryFn: () => apiGet(`/content/chapters/${chapterId}/concepts`),
    enabled: !!chapterId,
  });
  return (
    <>
      <div>
        <label className="label">Chapter</label>
        <select className="input" value={chapterId} disabled={!subjectId}
          onChange={(e) => { setChapterId(e.target.value); onConcept(""); }}>
          <option value="">—</option>
          {chapters.data?.map((c: any) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
      </div>
      <div>
        <label className="label">Concept</label>
        <select className="input" disabled={!chapterId} onChange={(e) => onConcept(e.target.value)}>
          <option value="">—</option>
          {concepts.data?.map((c: any) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
      </div>
    </>
  );
}
