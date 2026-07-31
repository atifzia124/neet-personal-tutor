"use client";

/**
 * The institute's own question bank.
 *
 * Two things this screen is for, and the second is the one that compounds.
 *
 * **Somewhere to put a paper before you need it.** Uploading at 11pm the night
 * before a mock is how a wrong answer key gets through. A bank means the
 * upload and the test are separate afternoons.
 *
 * **Finding out which of *your* questions are bad.** Once a question has been
 * served enough times, the percentage getting it right is a fact about the
 * question, not the students — a question 4% of a batch answers correctly is
 * usually mis-keyed, and a question 98% answer correctly is not testing
 * anything. Nobody has ever been able to see that about their own paper before.
 *
 * The accuracy is withheld below ten servings, because a number from three
 * answers reads as fact and is not one.
 */

import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, api, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { PaperUpload } from "@/components/PaperUpload";
import {
  Badge,
  Callout,
  EmptyState,
  Icon,
  PageHeader,
  Section,
  Spinner,
  Stat,
  Tabs,
} from "@/components/ui";

export default function QuestionBankPage() {
  return (
    <Shell requireRole="teacher">
      <Bank />
    </Shell>
  );
}

type BankQuestion = {
  id: string;
  stem: string;
  options: string[];
  answer_label: string;
  difficulty: string;
  chapter_id: string | null;
  chapter_title: string | null;
  times_served: number;
  times_correct: number;
  accuracy: number | null;
  created_at: string;
};

type Chapter = {
  id: string;
  title: string;
  ncert_class: string;
  chapter_number: number | null;
};

/** Below this, a question is answered so rarely it is probably mis-keyed. */
const SUSPICIOUS_ACCURACY = 0.15;
/** Above this, it is not discriminating between students who know it and don't. */
const TOO_EASY_ACCURACY = 0.95;

function Bank() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"all" | "review" | "upload">("all");
  const [error, setError] = useState("");

  const bank = useQuery({
    queryKey: ["institute-questions"],
    queryFn: () => apiGet<BankQuestion[]>("/institute/questions"),
  });
  const chapters = useQuery({
    queryKey: ["drawable-chapters"],
    queryFn: () => apiGet<Chapter[]>("/institute/chapters"),
  });

  const rows = useMemo(() => bank.data ?? [], [bank.data]);

  // Questions the data says are worth re-reading. Not "bad" — a teacher decides
  // that. Just: these are the ones where the answers do not look like the
  // answers to a working question.
  const flagged = useMemo(
    () =>
      rows.filter(
        (q) =>
          q.accuracy !== null &&
          (q.accuracy <= SUSPICIOUS_ACCURACY || q.accuracy >= TOO_EASY_ACCURACY),
      ),
    [rows],
  );

  const served = rows.filter((q) => q.times_served >= 10).length;

  async function retire(id: string) {
    setError("");
    try {
      await api(`/institute/questions/${id}`, { method: "DELETE" });
      qc.invalidateQueries({ queryKey: ["institute-questions"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not retire that question.");
    }
  }

  const visible = tab === "review" ? flagged : rows;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Assess"
        title="Question bank"
        subtitle="Your questions, drawn only for your batches."
      />

      {error && <Callout tone="danger">{error}</Callout>}

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Questions" value={String(rows.length)} />
        <Stat label="Used enough to judge" value={String(served)} sub="10+ servings" />
        <Stat
          label="Worth re-reading"
          value={String(flagged.length)}
          sub={flagged.length ? "almost nobody or almost everybody" : undefined}
        />
      </div>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { key: "all", label: `All (${rows.length})` },
          { key: "review", label: `Worth re-reading (${flagged.length})` },
          { key: "upload", label: "Upload" },
        ]}
      />

      {tab === "upload" ? (
        <Section
          title="Add questions"
          description="CSV or tab-separated. The answer key is read back for you to check before anything saves."
        >
          <PaperUpload
            chapters={chapters.data ?? []}
            onSaved={() => {
              qc.invalidateQueries({ queryKey: ["institute-questions"] });
              setTab("all");
            }}
          />
        </Section>
      ) : bank.isLoading ? (
        <Spinner />
      ) : visible.length === 0 ? (
        <EmptyState
          icon="layers"
          title={tab === "review" ? "Nothing looks wrong" : "Your bank is empty"}
          message={
            tab === "review"
              ? "Questions appear here once they have been served ten times and the answers look odd."
              : "Upload a paper and it lands here, ready to schedule."
          }
        />
      ) : (
        <Section variant="flush">
          <div>
            {visible.map((q) => (
              <QuestionRow key={q.id} q={q} onRetire={() => retire(q.id)} />
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}

function QuestionRow({ q, onRetire }: { q: BankQuestion; onRetire: () => void }) {
  const [open, setOpen] = useState(false);
  const pct = q.accuracy !== null ? Math.round(q.accuracy * 100) : null;
  const suspicious = q.accuracy !== null && q.accuracy <= SUSPICIOUS_ACCURACY;
  const tooEasy = q.accuracy !== null && q.accuracy >= TOO_EASY_ACCURACY;

  return (
    <div className="border-b border-slate-100 last:border-b-0">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-slate-50"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm text-slate-900">{q.stem}</span>
          <span className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone="green">answer {q.answer_label}</Badge>
            <Badge>{q.chapter_title ?? "untagged"}</Badge>
            <Badge>{q.difficulty}</Badge>
            {pct !== null ? (
              <Badge tone={suspicious ? "red" : tooEasy ? "amber" : "slate"}>
                {pct}% correct
              </Badge>
            ) : (
              <span className="t-caption">
                {q.times_served} served · too few to judge
              </span>
            )}
          </span>
        </span>
        <Icon name={open ? "chevronDown" : "chevronRight"} size={16} />
      </button>

      {open && (
        <div className="space-y-2 border-t border-slate-100 bg-slate-50/60 px-4 py-3">
          {suspicious && (
            <Callout tone="danger">
              Only {pct}% of your students get this right. That is usually a mis-keyed
              answer rather than a hard question — worth reading before you set it again.
            </Callout>
          )}
          {tooEasy && (
            <Callout tone="warning">
              {pct}% get this right, so it separates nobody from nobody. Fine as an opener,
              not as a question you are counting on.
            </Callout>
          )}
          <div className="space-y-1">
            {q.options.map((o, i) => (
              <div
                key={i}
                className={`rounded-lg border px-3 py-1.5 text-sm ${
                  "ABCDEF"[i] === q.answer_label
                    ? "border-success-300 bg-success-50/60 text-success-800"
                    : "border-slate-200 bg-white text-slate-700"
                }`}
              >
                <span className="mr-2 font-medium">{"ABCDEF"[i]}</span>
                {o}
              </div>
            ))}
          </div>
          <div className="flex justify-end">
            <button className="link-action text-xs" onClick={onRetire}>
              Retire this question
            </button>
          </div>
          <p className="t-caption">
            Retiring keeps it out of future papers. It stays on the results of every paper
            it has already appeared in — otherwise those scores would develop holes.
          </p>
        </div>
      )}
    </div>
  );
}
