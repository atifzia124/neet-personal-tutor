"use client";

/**
 * Fees & Notices — the fourth parent screen.
 *
 * This is the screen a parent opens most often, and the one with the least to
 * do with studying. That is fine: parents pay in this market, and a product
 * that makes them phone the front desk to find out what is outstanding has
 * given them a reason to think about cancelling once a month.
 *
 * **It does not take money, and it says so.** The disclaimer comes from the
 * server rather than being a UI decision, because it is the most important
 * sentence here: this is a ledger an institute updates by hand, and a parent
 * who assumes it is a bank feed will either pay twice or not at all.
 *
 * Notices sit below rather than above. A fee is a deadline; a notice is
 * context. Reversing them would put "Diwali holiday from the 12th" between a
 * parent and the thing they came to check.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import {
  Badge,
  Callout,
  EmptyState,
  PageHeader,
  Section,
  Spinner,
  Stat,
} from "@/components/ui";

export default function ParentFeesPage() {
  return (
    <Shell requireRole="parent">
      <FeesAndNotices />
    </Shell>
  );
}

type Child = { student_id: string; full_name: string };

type Fee = {
  id: string;
  title: string;
  amount: number;
  due_on: string;
  status: "due" | "paid" | "waived";
  paid_on: string | null;
  note: string | null;
  days_overdue: number;
};

type Fees = { total_due: number; overdue: number; fees: Fee[]; disclaimer: string };

type Notice = {
  id: string;
  title: string;
  body: string;
  is_pinned: boolean;
  institute_name: string | null;
  created_at: string;
};

const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;

function FeesAndNotices() {
  const [childId, setChildId] = useState("");

  const children = useQuery({
    queryKey: ["parent-children"],
    queryFn: () => apiGet<Child[]>("/parent/children"),
  });
  const active = childId || children.data?.[0]?.student_id || "";

  const fees = useQuery({
    queryKey: ["parent-fees", active],
    queryFn: () => apiGet<Fees>(`/parent/children/${active}/fees`),
    enabled: !!active,
  });
  const notices = useQuery({
    queryKey: ["notices"],
    queryFn: () => apiGet<Notice[]>("/notices"),
  });

  if (children.isLoading) return <Spinner label="Loading…" />;

  if (!children.data?.length)
    return (
      <EmptyState
        icon="users"
        title="No children linked yet"
        message="Link a child from the Children page to see their fees and notices."
      />
    );

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Family"
        title="Fees & notices"
        subtitle="What your institute has recorded."
      />

      {children.data.length > 1 && (
        <select
          className="input max-w-xs"
          value={active}
          onChange={(e) => setChildId(e.target.value)}
        >
          {children.data.map((c) => (
            <option key={c.student_id} value={c.student_id}>
              {c.full_name}
            </option>
          ))}
        </select>
      )}

      {fees.isLoading ? (
        <Spinner />
      ) : fees.data ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <Stat label="Outstanding" value={rupees(fees.data.total_due)} />
            <Stat
              label="Overdue"
              value={String(fees.data.overdue)}
              sub={fees.data.overdue ? "past the due date" : "nothing late"}
            />
          </div>

          {fees.data.fees.length === 0 ? (
            <EmptyState
              icon="calendar"
              title="Nothing recorded"
              message="Your institute has not put any fees on this account."
            />
          ) : (
            <Section title="Instalments" variant="flush">
              <div>
                {fees.data.fees.map((f) => (
                  <div key={f.id} className="row">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">
                          {f.title}
                        </span>
                        {f.status === "paid" && <Badge tone="green">paid</Badge>}
                        {f.status === "waived" && <Badge>waived</Badge>}
                        {f.days_overdue > 0 && (
                          <Badge tone="red">{f.days_overdue} days overdue</Badge>
                        )}
                      </div>
                      <div className="t-caption">
                        due{" "}
                        {new Date(`${f.due_on}T00:00:00`).toLocaleDateString(undefined, {
                          day: "numeric",
                          month: "long",
                          year: "numeric",
                        })}
                        {f.paid_on
                          ? ` · marked paid ${new Date(
                              `${f.paid_on}T00:00:00`,
                            ).toLocaleDateString(undefined, {
                              day: "numeric",
                              month: "short",
                            })}`
                          : ""}
                        {f.note ? ` · ${f.note}` : ""}
                      </div>
                    </div>
                    <span
                      className={`shrink-0 text-sm tabular-nums ${
                        f.status === "due" ? "font-medium text-slate-900" : "text-slate-400"
                      }`}
                    >
                      {rupees(f.amount)}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          )}

          <Callout tone="info">{fees.data.disclaimer}</Callout>
        </>
      ) : null}

      <Section
        title="Notices"
        description="Posted by your institute."
        variant={notices.data?.length ? "flush" : undefined}
      >
        {notices.isLoading ? (
          <Spinner />
        ) : notices.data?.length ? (
          <div>
            {notices.data.map((n) => (
              <div key={n.id} className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-slate-900">{n.title}</span>
                  {n.is_pinned && <Badge tone="amber">pinned</Badge>}
                </div>
                <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-slate-600">
                  {n.body}
                </p>
                <p className="mt-1 t-caption">
                  {n.institute_name}
                  {" · "}
                  {new Date(n.created_at).toLocaleDateString(undefined, {
                    day: "numeric",
                    month: "short",
                  })}
                </p>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            icon="chat"
            title="No notices"
            message="Anything your institute posts to parents appears here."
          />
        )}
      </Section>
    </div>
  );
}
