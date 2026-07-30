"use client";

/**
 * The parent view.
 *
 * Written for someone who wants to help and does not know the syllabus. Three
 * choices follow from that:
 *
 *  - **The weekly note comes first, in sentences.** A parent scanning this on a
 *    phone gets a paragraph they could read aloud, not a dashboard they have to
 *    interpret. The numbers sit below it, for whoever wants them.
 *  - **Missed tests lead.** It is the one item on this page a conversation at
 *    home can fix tonight. An accuracy trend is not.
 *  - **A range, never a predicted score.** The previous version showed a single
 *    predicted number — which is exactly what a parent repeats to their child,
 *    and was never knowable, since NEET 2027 normalises across ~20 shifts. This
 *    is the same band the student sees; a parent and a child working from
 *    different numbers is worse than either number alone.
 *
 * Deliberately absent: tutor conversations, individual questions, minute-level
 * activity. A parent handed a surveillance feed turns this into something a
 * student learns to route around, and a deleted app measures nothing at all.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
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

export default function ParentPage() {
  return (
    <Shell requireRole="parent">
      <Parent />
    </Shell>
  );
}

type Child = {
  student_id: string;
  full_name: string;
  grade: number | null;
  is_dropper: boolean;
  exam_date: string | null;
  current_streak_days: number;
};

type Week = {
  questions: number;
  correct: number;
  accuracy: number | null;
  active_days: number;
  study_minutes: number;
};

type Summary = {
  student_id: string;
  full_name: string;
  this_week: Week;
  last_week: Week;
  trend: "improving" | "slipping" | "steady" | null;
  current_streak_days: number;
  days_to_exam: number | null;
  readiness_band: { low: number; high: number; out_of: number; basis: string } | null;
  topics_to_ask_about: { title: string; marks_at_risk: number }[];
  upcoming_tests: {
    id: string;
    title: string;
    institute: string;
    opens_at: string;
    sat: boolean;
  }[];
  missed_tests: { id: string; title: string; institute: string; closes_at: string }[];
  results: { title: string; taken_on: string; score: number | null; accuracy: number | null }[];
  summary: string[];
};

const TREND_TONE: Record<string, string> = {
  improving: "green",
  slipping: "amber",
  steady: "slate",
};

function Parent() {
  const [selected, setSelected] = useState<string | null>(null);
  const [linkEmail, setLinkEmail] = useState("");
  const [msg, setMsg] = useState("");

  const children = useQuery({
    queryKey: ["children"],
    queryFn: () => apiGet<Child[]>("/parent/children"),
  });

  const kids = children.data ?? [];
  const activeId = selected ?? kids[0]?.student_id ?? null;

  const summary = useQuery({
    queryKey: ["child-summary", activeId],
    queryFn: () => apiGet<Summary>(`/parent/children/${activeId}/summary`),
    enabled: !!activeId,
  });

  async function link(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    try {
      await apiPost("/auth/parent/link", { student_email: linkEmail });
      setLinkEmail("");
      setMsg("Linked.");
      children.refetch();
    } catch (err: any) {
      setMsg(err.message || "Could not link that account");
    }
  }

  if (children.isLoading) return <Spinner label="Loading…" />;

  const s = summary.data;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Parent"
        title={s?.full_name ?? "Your children"}
        subtitle={
          s?.days_to_exam != null
            ? `${s.days_to_exam} days to the exam`
            : "A weekly view of effort and progress."
        }
      />

      {!kids.length ? (
        <>
          <EmptyState
            icon="users"
            title="No children linked yet"
            message="Link your child's account with the email they signed up with."
          />
          <LinkForm value={linkEmail} onChange={setLinkEmail} onSubmit={link} msg={msg} />
        </>
      ) : (
        <>
          {kids.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {kids.map((k) => (
                <button
                  key={k.student_id}
                  onClick={() => setSelected(k.student_id)}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    k.student_id === activeId
                      ? "bg-slate-900 text-white"
                      : "bg-white text-slate-600 ring-1 ring-slate-200"
                  }`}
                >
                  {k.full_name}
                </button>
              ))}
            </div>
          )}

          {summary.isLoading || !s ? (
            <Spinner />
          ) : (
            <>
              {/* 1. the note — the part a parent actually reads */}
              <div className="card space-y-2 bg-gradient-to-br from-white to-brand-50/50">
                <h2 className="font-semibold text-slate-900">This week</h2>
                {s.summary.map((line, i) => (
                  <p key={i} className="text-sm leading-relaxed text-slate-700">
                    {line}
                  </p>
                ))}
              </div>

              {/* 2. missed tests — fixable tonight */}
              {s.missed_tests.length > 0 && (
                <Callout tone="warning">
                  <div>
                    <div className="font-medium">
                      {s.missed_tests.length} missed test
                      {s.missed_tests.length > 1 ? "s" : ""} in the last month
                    </div>
                    <ul className="mt-1 space-y-0.5 text-xs">
                      {s.missed_tests.map((m) => (
                        <li key={m.id}>
                          {m.title} · {m.institute} ·{" "}
                          {new Date(m.closes_at).toLocaleDateString(undefined, {
                            day: "numeric",
                            month: "short",
                          })}
                        </li>
                      ))}
                    </ul>
                  </div>
                </Callout>
              )}

              <div className="grid gap-3 sm:grid-cols-4">
                <Stat label="Questions" value={s.this_week.questions} />
                <Stat label="Days active" value={`${s.this_week.active_days}/7`} />
                <Stat label="Minutes" value={s.this_week.study_minutes} />
                <Stat
                  label="Accuracy"
                  value={
                    s.this_week.accuracy != null
                      ? `${Math.round(s.this_week.accuracy * 100)}%`
                      : "—"
                  }
                />
              </div>

              {/* 3. the band, never a number */}
              <Section title="Where they are tracking">
                {s.readiness_band ? (
                  <>
                    <div className="flex items-center gap-2 text-2xl font-bold text-slate-900">
                      {s.readiness_band.low}–{s.readiness_band.high}
                      <span className="text-base font-normal text-slate-400">
                        / {s.readiness_band.out_of}
                      </span>
                      {s.trend && <Badge tone={TREND_TONE[s.trend]}>{s.trend}</Badge>}
                    </div>
                    <p className="mt-1 t-caption">{s.readiness_band.basis}</p>
                  </>
                ) : (
                  <p className="t-caption">
                    Not enough practice yet to estimate a range. A full-length paper would
                    give the clearest picture.
                  </p>
                )}
              </Section>

              {/* 4. what to ask about */}
              {s.topics_to_ask_about.length > 0 && (
                <Section
                  title="Topics worth asking about"
                  description="Where the most marks are at risk. A question at dinner does more than a reminder to study."
                  variant="flush"
                >
                  <div>
                    {s.topics_to_ask_about.map((t) => (
                      <div key={t.title} className="row">
                        <span className="truncate text-sm text-slate-800">{t.title}</span>
                        <span className="shrink-0 t-caption">{t.marks_at_risk} marks</span>
                      </div>
                    ))}
                  </div>
                </Section>
              )}

              {/* 5. what is coming */}
              {s.upcoming_tests.length > 0 && (
                <Section title="Coming up" variant="flush">
                  <div>
                    {s.upcoming_tests.map((t) => (
                      <div key={t.id} className="row">
                        <div className="min-w-0">
                          <div className="truncate text-sm text-slate-800">{t.title}</div>
                          <div className="t-caption">{t.institute}</div>
                        </div>
                        <span className="shrink-0 t-caption">
                          {t.sat ? (
                            <Badge tone="green">done</Badge>
                          ) : (
                            new Date(t.opens_at).toLocaleString(undefined, {
                              weekday: "short",
                              day: "numeric",
                              month: "short",
                              hour: "2-digit",
                              minute: "2-digit",
                            })
                          )}
                        </span>
                      </div>
                    ))}
                  </div>
                </Section>
              )}

              {/* 6. the trend line */}
              {s.results.length > 0 && (
                <Section title="Test results" variant="flush">
                  <div>
                    {s.results.map((r, i) => (
                      <div key={i} className="row">
                        <div className="min-w-0">
                          <div className="truncate text-sm text-slate-800">{r.title}</div>
                          <div className="t-caption">
                            {new Date(r.taken_on).toLocaleDateString(undefined, {
                              day: "numeric",
                              month: "short",
                            })}
                          </div>
                        </div>
                        <span className="shrink-0 text-sm font-semibold tabular-nums text-slate-900">
                          {r.score ?? "—"}
                        </span>
                      </div>
                    ))}
                  </div>
                </Section>
              )}

              <p className="t-caption">
                You see progress summaries only — never your child&rsquo;s tutor
                conversations or individual answers.
              </p>

              <LinkForm value={linkEmail} onChange={setLinkEmail} onSubmit={link} msg={msg} />
            </>
          )}
        </>
      )}
    </div>
  );
}

function LinkForm({
  value,
  onChange,
  onSubmit,
  msg,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit: (e: React.FormEvent) => void;
  msg: string;
}) {
  return (
    <form onSubmit={onSubmit} className="card flex flex-wrap items-end gap-3">
      <div className="flex-1">
        <label className="label">Link another child</label>
        <input
          className="input"
          type="email"
          value={value}
          placeholder="their account email"
          onChange={(e) => onChange(e.target.value)}
          required
        />
      </div>
      <button className="btn-primary">Link</button>
      {msg && <p className="w-full text-sm text-slate-500">{msg}</p>}
    </form>
  );
}
