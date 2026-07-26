"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, api } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Badge, PageHeader, EmptyState, BookmarkButton } from "@/components/ui";

export default function NotebookPage() {
  return (
    <Shell requireRole="student">
      <Notebook />
    </Shell>
  );
}

type Tab = "mistakes" | "bookmarks";

function Notebook() {
  const [tab, setTab] = useState<Tab>("mistakes");
  const mistakes = useQuery({ queryKey: ["mistakes"], queryFn: () => apiGet("/notebook/mistakes") });
  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: () => apiGet("/bookmarks") });

  const active = tab === "mistakes" ? mistakes : bookmarks;

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        eyebrow="Practise"
        title="Notebook"
        subtitle="Every wrong answer lands here automatically. Re-attempt it correctly and it clears itself — that's how toppers study."
      />

      <div className="flex gap-2">
        <TabButton active={tab === "mistakes"} onClick={() => setTab("mistakes")}>
          Mistakes {mistakes.data ? `(${mistakes.data.length})` : ""}
        </TabButton>
        <TabButton active={tab === "bookmarks"} onClick={() => setTab("bookmarks")}>
          Bookmarks {bookmarks.data ? `(${bookmarks.data.length})` : ""}
        </TabButton>
      </div>

      {active.isLoading ? (
        <Spinner />
      ) : active.data?.length ? (
        <div className="space-y-4">
          {active.data.map((item: any) => (
            <NotebookCard key={item.question_id} item={item} mode={tab} />
          ))}
        </div>
      ) : tab === "mistakes" ? (
        <EmptyState
          icon="check"
          title="No mistakes to fix"
          message="Your notebook is clean. Wrong answers from practice and mocks will appear here automatically."
          action={
            <Link href="/practice" className="btn-primary">
              Practice now
            </Link>
          }
        />
      ) : (
        <EmptyState
          icon="book"
          title="No bookmarks yet"
          message="Tap the star on any practice question to save it here for quick revisits."
        />
      )}
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`rounded-xl px-4 py-2 text-sm font-medium transition ${
        active ? "bg-brand-600 text-white shadow-[0_2px_8px_rgba(26,94,235,0.35)]" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
      }`}
    >
      {children}
    </button>
  );
}

const ERROR_LABEL: Record<string, [string, string]> = {
  misconception: ["Misconception", "red"],
  guess: ["Rushed guess", "amber"],
  knowledge_gap: ["Knowledge gap", "brand"],
  skipped: ["Skipped", "slate"],
};

function NotebookCard({ item, mode }: { item: any; mode: Tab }) {
  const qc = useQueryClient();
  const [reattempting, setReattempting] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [bookmarked, setBookmarked] = useState<boolean>(item.bookmarked);
  const [startedAt, setStartedAt] = useState<number>(0);

  const [errLabel, errTone] = item.error_category
    ? ERROR_LABEL[item.error_category] ?? ["Mistake", "slate"]
    : ["", "slate"];

  async function toggleBookmark() {
    setBusy(true);
    try {
      const r = await api(`/bookmarks/${item.question_id}`, { method: "PUT" });
      setBookmarked(r.bookmarked);
      qc.invalidateQueries({ queryKey: ["bookmarks"] });
    } finally {
      setBusy(false);
    }
  }

  async function submitReattempt() {
    if (!selected) return;
    setBusy(true);
    try {
      const r = await apiPost("/notebook/reattempt", {
        question_id: item.question_id,
        selected_option_id: selected,
        time_taken_seconds: Math.round((Date.now() - startedAt) / 1000),
      });
      setOutcome(r);
    } finally {
      setBusy(false);
    }
  }

  function afterOutcome() {
    qc.invalidateQueries({ queryKey: ["mistakes"] });
    qc.invalidateQueries({ queryKey: ["notebook-summary"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  }

  return (
    <div className="card">
      {/* header row */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Badge tone="brand">{item.subject}</Badge>
        <span className="text-xs text-slate-400">
          {item.chapter} → {item.concept_title}
        </span>
        {mode === "mistakes" && item.error_category && <Badge tone={errTone}>{errLabel}</Badge>}
        {mode === "mistakes" && item.misconception && <Badge tone="red">{item.misconception}</Badge>}
        {mode === "mistakes" && item.times_wrong > 1 && <Badge tone="amber">wrong {item.times_wrong}×</Badge>}
        <div className="ml-auto">
          <BookmarkButton bookmarked={bookmarked} onToggle={toggleBookmark} busy={busy} />
        </div>
      </div>

      {item.passage && <p className="mb-3 rounded-xl bg-slate-50 p-3 text-sm">{item.passage}</p>}
      <p className="mb-4 font-medium leading-relaxed text-slate-900">{item.stem}</p>

      {/* options */}
      <div className="space-y-2">
        {item.options.map((o: any) => {
          const showCorrect = (revealed || outcome) && o.id === item.correct_option_id;
          const isSel = selected === o.id;
          const wrongPick = outcome && isSel && !outcome.is_correct;
          return (
            <button
              key={o.id}
              disabled={!reattempting || !!outcome}
              onClick={() => setSelected(o.id)}
              className={`flex w-full items-start gap-3 rounded-xl border px-4 py-2.5 text-left text-sm transition ${
                showCorrect
                  ? "border-emerald-400 bg-emerald-50"
                  : wrongPick
                    ? "border-rose-400 bg-rose-50"
                    : isSel
                      ? "border-brand-500 bg-brand-50"
                      : "border-slate-200"
              } ${reattempting && !outcome ? "hover:bg-slate-50" : ""}`}
            >
              <span className="font-semibold">{o.label}</span>
              <span>{o.text}</span>
            </button>
          );
        })}
      </div>

      {/* explanation / outcome */}
      {revealed && !outcome && (
        <div className="mt-3 rounded-xl bg-slate-50 p-3 text-sm text-slate-700">
          <b>Explanation:</b> {item.explanation}
        </div>
      )}
      {outcome && (
        <div className={`mt-3 rounded-xl p-3 text-sm ${outcome.is_correct ? "bg-emerald-50" : "bg-amber-50"}`}>
          <div className="mb-1 font-semibold">
            {outcome.is_correct ? "✅ Fixed! This clears from your notebook." : "❌ Not yet — read the explanation and try again later."}
          </div>
          <p className="text-slate-700">{outcome.feedback}</p>
        </div>
      )}

      {/* actions */}
      <div className="mt-4 flex flex-wrap gap-2">
        {!reattempting && !outcome && (
          <>
            <button
              className="btn-primary"
              onClick={() => {
                setReattempting(true);
                setRevealed(false);
                setStartedAt(Date.now());
              }}
            >
              Re-attempt
            </button>
            <button className="btn-ghost" onClick={() => setRevealed(!revealed)}>
              {revealed ? "Hide answer" : "Show answer"}
            </button>
          </>
        )}
        {reattempting && !outcome && (
          <>
            <button className="btn-primary" disabled={!selected || busy} onClick={submitReattempt}>
              {busy ? "Checking…" : "Submit answer"}
            </button>
            <button
              className="btn-ghost"
              onClick={() => {
                setReattempting(false);
                setSelected(null);
              }}
            >
              Cancel
            </button>
          </>
        )}
        {outcome && (
          <button className="btn-ghost" onClick={afterOutcome}>
            {outcome.is_correct ? "Clear from list" : "Refresh list"}
          </button>
        )}
      </div>
    </div>
  );
}
