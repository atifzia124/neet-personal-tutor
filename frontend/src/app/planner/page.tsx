"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Badge, Bar, PageHeader } from "@/components/ui";

export default function PlannerPage() {
  return (
    <Shell requireRole="student">
      <Planner />
    </Shell>
  );
}

const TYPE_LABEL: Record<string, [string, string]> = {
  learn_concept: ["Learn", "brand"],
  practice: ["Practice", "amber"],
  revision: ["Revise", "green"],
  mock_test: ["Mock", "purple"],
  break: ["Break", "slate"],
};

function Planner() {
  const qc = useQueryClient();
  const plan = useQuery({ queryKey: ["plan-today"], queryFn: () => apiGet("/planner/today") });

  async function complete(id: string) {
    await apiPost(`/planner/items/${id}/complete`);
    await qc.invalidateQueries({ queryKey: ["plan-today"] });
  }
  async function regenerate() {
    await apiPost("/planner/today/regenerate");
    await qc.invalidateQueries({ queryKey: ["plan-today"] });
  }

  if (plan.isLoading) return <Spinner />;
  const p = plan.data;
  const done = p?.items?.filter((i: any) => i.status === "completed").length || 0;
  const total = p?.items?.length || 0;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        eyebrow="Track"
        title="Study Plan"
        subtitle={`${p?.plan_date ?? ""} · built from your exam countdown, weak areas and due revisions`}
        action={
          <button className="btn-ghost" onClick={regenerate}>
            ↻ Regenerate
          </button>
        }
      />

      {total > 0 && (
        <div className="card">
          <div className="mb-2 flex items-center justify-between text-sm">
            <span className="font-medium">
              {done}/{total} done
            </span>
            <span className="text-slate-400">{Math.round((done / total) * 100)}%</span>
          </div>
          <Bar value={done / total} color={done === total ? "bg-emerald-500" : "bg-brand-500"} />
          {done === total && <p className="mt-2 text-sm font-medium text-emerald-600">All done for today — brilliant. </p>}
        </div>
      )}

      {p?.rationale && (
        <div className="rounded-2xl border border-brand-100 bg-brand-50/60 px-4 py-3 text-sm text-slate-600">
          <span className="font-semibold text-brand-700">Why this plan: </span>
          {p.rationale.inputs?.due_revisions ? `${p.rationale.inputs.due_revisions} revisions due. ` : ""}
          {p.rationale.inputs?.weak_concepts?.length
            ? `Prioritizing weak areas: ${p.rationale.inputs.weak_concepts.join(", ")}. `
            : ""}
          {p.rationale.inputs?.days_to_exam != null ? `${p.rationale.inputs.days_to_exam} days to exam. ` : ""}
          Budgeted ~{p.rationale.planned_minutes} of {p.rationale.budget_minutes} minutes.
        </div>
      )}

      <div className="space-y-3">
        {p?.items?.map((it: any) => {
          const [label, tone] = TYPE_LABEL[it.item_type] || ["Task", "slate"];
          const doneState = it.status === "completed";
          return (
            <div
              key={it.id}
              className={`card flex items-center justify-between gap-3 transition ${doneState ? "opacity-55" : ""}`}
            >
              <div className="flex min-w-0 items-center gap-3">
                <Badge tone={tone}>{label}</Badge>
                <span className={`truncate ${doneState ? "line-through" : "font-medium"}`}>{it.title}</span>
                {it.estimated_minutes && <span className="shrink-0 text-xs text-slate-400">{it.estimated_minutes}m</span>}
              </div>
              {!doneState && (
                <button className="btn-ghost shrink-0" onClick={() => complete(it.id)}>
                  ✓ Done
                </button>
              )}
            </div>
          );
        })}
        {!p?.items?.length && <p className="text-sm text-slate-500">No items today.</p>}
      </div>
    </div>
  );
}
