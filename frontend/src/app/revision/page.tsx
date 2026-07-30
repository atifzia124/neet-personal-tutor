"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Bar, Badge, PageHeader, EmptyState, Section, Tabs } from "@/components/ui";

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

type RevTab = "concepts" | "cards";

function Revision() {
  const qc = useQueryClient();
  const [showAnswer, setShowAnswer] = useState<Record<string, boolean>>({});
  const [tab, setTab] = useState<RevTab>("concepts");
  const due = useQuery({ queryKey: ["due"], queryFn: () => apiGet("/revision/due?include_upcoming=true") });
  const cardSummary = useQuery({
    queryKey: ["card-summary"],
    queryFn: () => apiGet("/revision/cards/summary"),
  });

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
      <Tabs
        tabs={[
          { key: "concepts" as RevTab, label: "Concepts", icon: "refresh" },
          {
            key: "cards" as RevTab,
            label: cardSummary.data?.due ? `Recall (${cardSummary.data.due} due)` : "Recall",
            icon: "read",
          },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "cards" ? (
        <HighlightCards />
      ) : (
      <>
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
      </>
      )}
    </div>
  );
}

/**
 * Spaced recall — highlighted lines and generated NCERT items in one queue.
 *
 * NEET Biology is decided on line-level detail, and this is the only surface
 * that tests it. Two sources feed the same schedule:
 *
 *   - lines the student highlighted (they told us it mattered)
 *   - cloze and exception items generated from the NCERT text itself
 *
 * A generated item is a real NCERT sentence with one term hidden. The answer is
 * the hidden word and even the distractors come from the same chapter, so
 * nothing here can be wrong in the way an invented question can be.
 */
function HighlightCards() {
  const qc = useQueryClient();
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [graded, setGraded] = useState<Record<string, { correct: boolean; answer: string }>>({});
  const [showDecks, setShowDecks] = useState(false);

  const cards = useQuery({ queryKey: ["due-cards"], queryFn: () => apiGet("/revision/cards/due") });
  const decks = useQuery({ queryKey: ["decks"], queryFn: () => apiGet("/revision/decks") });

  async function check(id: string, answer: string) {
    const r = await apiPost(`/revision/cards/${id}/answer`, { answer });
    setGraded((g) => ({ ...g, [id]: { correct: r.correct, answer: r.answer } }));
    setRevealed((s) => ({ ...s, [id]: true }));
  }

  async function grade(id: string, quality: number) {
    await apiPost(`/revision/cards/${id}/review`, { quality });
    await qc.invalidateQueries({ queryKey: ["due-cards"] });
    await qc.invalidateQueries({ queryKey: ["card-summary"] });
  }

  async function addDeck(chapterId: string) {
    await apiPost(`/revision/decks/${chapterId}/start`, { limit: 20 });
    await qc.invalidateQueries({ queryKey: ["due-cards"] });
    await qc.invalidateQueries({ queryKey: ["card-summary"] });
    await qc.invalidateQueries({ queryKey: ["decks"] });
  }

  if (cards.isLoading) return <Spinner label="Loading your recall queue…" />;
  const items = cards.data || [];

  const deckBrowser = (
    <Section
      title="NCERT recall decks"
      description="Every item is a real NCERT sentence with one term hidden — nothing is written by an AI."
      action={
        <button className="link-action text-sm" onClick={() => setShowDecks((s) => !s)}>
          {showDecks ? "Hide" : "Browse decks"}
        </button>
      }
    >
      {showDecks && (
        <div className="grid gap-2 sm:grid-cols-2">
          {(decks.data || []).map((d: any) => (
            <div
              key={d.chapter_id}
              className="flex items-center justify-between gap-3 rounded-xl border border-slate-200/70 px-3.5 py-2.5"
            >
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium text-slate-800">{d.title}</span>
                <span className="block t-caption">
                  {d.cloze} cloze · {d.exception} exceptions
                  {d.in_queue > 0 ? ` · ${d.in_queue} in your queue` : ""}
                </span>
              </span>
              <button className="btn-ghost btn-sm shrink-0" onClick={() => addDeck(d.chapter_id)}>
                {d.in_queue > 0 ? "Add more" : "Start"}
              </button>
            </div>
          ))}
        </div>
      )}
    </Section>
  );

  if (items.length === 0)
    return (
      <div className="space-y-4">
        {deckBrowser}
        <EmptyState
          icon="read"
          title="Nothing due right now"
          message="Start a chapter deck above, or highlight a line while reading — both land in this queue and come back at the moment you're about to forget them."
          action={
            <Link href="/read" className="btn-primary">
              Open a chapter
            </Link>
          }
        />
      </div>
    );

  return (
    <div className="space-y-3">
      {deckBrowser}
      {items.map((c: any) => {
        const isGenerated = Boolean(c.answer);
        const g = graded[c.id];
        return (
          <Section key={c.id} variant="card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-2">
                <Badge>{c.chapter_title}</Badge>
                {c.source === "exception" && <Badge tone="amber">exception</Badge>}
                {c.overdue_days > 0 && <Badge tone="red">{c.overdue_days}d overdue</Badge>}
              </span>
              <span className="text-xs text-slate-400">
                reviewed {c.review_count}x · next in {c.interval_days || 1}d
              </span>
            </div>

            {isGenerated ? (
              <>
                <p className="rounded-xl bg-slate-50 p-4 text-[15px] leading-relaxed text-slate-800">
                  {c.front}
                </p>

                {!g && c.options && (
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    {c.options.map((o: string) => (
                      <button
                        key={o}
                        onClick={() => check(c.id, o)}
                        className="rounded-xl border border-slate-200 px-3.5 py-2.5 text-left text-sm transition hover:border-brand-300 hover:bg-brand-50/40"
                      >
                        {o}
                      </button>
                    ))}
                  </div>
                )}

                {!g && !c.options && (
                  /* No honest distractors were available for this chapter, so the
                     student types the answer instead of picking from invented ones. */
                  <form
                    className="mt-3 flex gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      check(c.id, typed[c.id] || "");
                    }}
                  >
                    <input
                      className="input"
                      placeholder="Type the missing term"
                      value={typed[c.id] || ""}
                      onChange={(e) => setTyped((s) => ({ ...s, [c.id]: e.target.value }))}
                    />
                    <button className="btn-primary shrink-0" type="submit">
                      Check
                    </button>
                  </form>
                )}

                {g && (
                  <div
                    className={`mt-3 rounded-xl px-4 py-3 text-sm ${
                      g.correct ? "bg-success-50 text-success-700" : "bg-danger-50 text-danger-700"
                    }`}
                  >
                    <b>{g.correct ? "Correct" : "Not quite"}</b> — the answer is{" "}
                    <b>{g.answer}</b>.
                  </div>
                )}
              </>
            ) : revealed[c.id] ? (
              <>
                <p className="rounded-xl bg-slate-50 p-4 text-[15px] leading-relaxed text-slate-800">
                  {c.front}
                </p>
                {c.note && <p className="mt-2 t-caption">Your note: {c.note}</p>}
              </>
            ) : (
              <>
                {/* Recall first, then check — showing the line immediately would
                    make this re-reading, which is exactly what it replaces. */}
                <p className="t-body">
                  A line you highlighted in <b>{c.chapter_title}</b>. Try to recall it before
                  revealing.
                </p>
                <button
                  className="btn-ghost mt-3"
                  onClick={() => setRevealed((r) => ({ ...r, [c.id]: true }))}
                >
                  Show the line
                </button>
              </>
            )}

            {revealed[c.id] && (
              <>
                <p className="mt-3 t-caption">How well did that come back?</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {QUALITY.map(([q, label, cls]) => (
                    <button
                      key={q}
                      onClick={() => grade(c.id, q as number)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium text-white transition ${cls}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </>
            )}
          </Section>
        );
      })}
    </div>
  );
}