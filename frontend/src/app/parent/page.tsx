"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, PageHeader, Spinner, Stat } from "@/components/ui";

export default function ParentPage() {
  return (
    <Shell requireRole="parent">
      <Parent />
    </Shell>
  );
}

function Parent() {
  const children = useQuery({ queryKey: ["children"], queryFn: () => apiGet("/parent/children") });
  const [linkEmail, setLinkEmail] = useState("");
  const [msg, setMsg] = useState("");

  async function link(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    try {
      await apiPost("/auth/parent/link", { student_email: linkEmail });
      setLinkEmail("");
      setMsg("Linked!");
      children.refetch();
    } catch (err: any) {
      setMsg(err.message || "Could not link");
    }
  }

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        title="Your children"
        subtitle="A weekly view of effort and progress. Deliberately read-only and scoped — reassurance and early warning, not surveillance."
      />

      <form onSubmit={link} className="card flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <label className="label">Link a child by their account email</label>
          <input className="input" type="email" value={linkEmail} placeholder="child@email.com"
            onChange={(e) => setLinkEmail(e.target.value)} required />
        </div>
        <button className="btn-primary">Link</button>
        {msg && <p className="w-full text-sm text-slate-500">{msg}</p>}
      </form>

      {children.isLoading ? <Spinner /> : children.data?.length ? (
        <div className="space-y-4">
          {children.data.map((c: any) => <ChildCard key={c.student_id} child={c} />)}
        </div>
      ) : (
        <div className="card text-sm text-slate-500">No children linked yet.</div>
      )}
    </div>
  );
}

function ChildCard({ child }: { child: any }) {
  const summary = useQuery({
    queryKey: ["child-summary", child.student_id],
    queryFn: () => apiGet(`/parent/children/${child.student_id}/summary`),
  });
  const s = summary.data;
  return (
    <div className="card">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold">{child.full_name}</h2>
          <p className="text-sm text-slate-500">
            {child.is_dropper ? "Dropper" : child.grade ? `Class ${child.grade}` : "—"}
            {child.exam_date ? ` · exam ${child.exam_date}` : ""}
          </p>
        </div>
        {s && (
          <Badge tone={s.on_track ? "green" : "amber"}>
            {s.on_track ? "On track" : "Needs attention"}
          </Badge>
        )}
      </div>
      {summary.isLoading ? <Spinner /> : s && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="This week" value={`${s.week_questions_attempted} Qs`}
              sub={s.week_accuracy != null ? `${Math.round(s.week_accuracy * 100)}% accuracy` : "—"} />
            <Stat label="Active days" value={`${s.week_active_days}/7`} sub={`${s.week_study_minutes} min studied`} />
            <Stat label="Streak" value={`${s.current_streak_days}🔥`} />
            <Stat label="Predicted"
              value={s.predicted_score ?? "—"}
              sub={s.predicted_band ? `band ${s.predicted_band[0]}–${s.predicted_band[1]}` : "building"} />
          </div>
          {s.prediction_direction && (
            <p className="mt-3 text-sm text-slate-500">
              Trend: <span className="font-medium capitalize">{s.prediction_direction}</span>
              {s.days_to_exam != null ? ` · ${s.days_to_exam} days to exam` : ""}
            </p>
          )}
          <p className="mt-2 text-xs text-slate-400">
            Privacy: you see progress summaries only, never your child's tutor conversations.
          </p>
        </>
      )}
    </div>
  );
}
