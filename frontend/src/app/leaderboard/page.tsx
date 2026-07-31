"use client";

/**
 * Leaderboard.
 *
 * A rank is the most motivating number in this product for the top third and
 * the most corrosive for the bottom third. Three things keep it on the right
 * side of that line:
 *
 * **Everyone else is anonymous.** You see your own name and nobody else's.
 * A batch leaderboard that names who came 38th is a thing a classmate shows
 * them at break, and the motivation it buys the top three is not worth it.
 *
 * **You see your neighbourhood, not the whole list.** What a student can act on
 * is the gap to the person two places above — a number they can close in one
 * paper. The distance to first place is not information, it is a verdict.
 *
 * **It is withheld below five students, and it says why.** A rank in a class of
 * three tells you your position among people you already know by name.
 */

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Callout, EmptyState, PageHeader, Section, Spinner, Stat } from "@/components/ui";

export default function LeaderboardPage() {
  return (
    <Shell requireRole="student">
      <Leaderboard />
    </Shell>
  );
}

type Row = { rank: number; name: string; average_score: number; is_me: boolean };

type Board = {
  batch_name: string | null;
  students: number;
  withheld: boolean;
  reason: string | null;
  my_rank: number | null;
  my_average: number | null;
  top: Row[];
  around_me: Row[];
};

function Leaderboard() {
  const q = useQuery({
    queryKey: ["leaderboard"],
    queryFn: () => apiGet<Board>("/leaderboard"),
  });

  if (q.isLoading) return <Spinner label="Loading your batch…" />;
  const b = q.data;
  if (!b) return null;

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Track"
        title="Leaderboard"
        subtitle={b.batch_name ?? "Among the people sitting the same papers."}
      />

      {b.withheld ? (
        <EmptyState
          icon="chart"
          title="No rank yet"
          message={b.reason ?? "There is not enough here to rank honestly."}
        />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Your rank" value={b.my_rank ? `#${b.my_rank}` : "—"} />
            <Stat label="Your average" value={b.my_average != null ? String(b.my_average) : "—"} />
            <Stat label="In your batch" value={String(b.students)} />
          </div>

          <Section
            title="Around you"
            description="The gap you can close in one paper."
            variant="flush"
          >
            <div>
              {b.around_me.map((r) => (
                <RankRow key={r.rank} row={r} />
              ))}
            </div>
          </Section>

          <Section
            title="Top of the batch"
            description="Everyone except you is anonymous."
            variant="flush"
          >
            <div>
              {b.top.map((r) => (
                <RankRow key={r.rank} row={r} />
              ))}
            </div>
          </Section>

        </>
      )}
    </div>
  );
}

function RankRow({ row }: { row: Row }) {
  return (
    <div className={`row ${row.is_me ? "bg-brand-50/40" : ""}`}>
      <div className="flex min-w-0 items-center gap-3">
        <span className="w-8 shrink-0 text-sm tabular-nums text-slate-400">#{row.rank}</span>
        <span
          className={`truncate text-sm ${
            row.is_me ? "font-semibold text-brand-700" : "text-slate-700"
          }`}
        >
          {row.name}
        </span>
        {row.is_me && <Badge tone="brand">you</Badge>}
      </div>
      <span className="shrink-0 text-sm tabular-nums text-slate-600">{row.average_score}</span>
    </div>
  );
}
