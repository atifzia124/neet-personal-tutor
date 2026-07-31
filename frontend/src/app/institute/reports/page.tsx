"use client";

/**
 * Report Cards — the sheet that goes home.
 *
 * The column that earns this screen its place is **sat 3 of 7**, not the
 * average. A parent shown "average 412" learns nothing they can act on. A
 * parent shown that their child sat three of the seven tests set learns the
 * only thing that explains the 412, and it is the one thing they can change.
 *
 * There is a print stylesheet rather than a PDF export, because every institute
 * wants a different letterhead and none of them want ours. Print to PDF gets
 * them a file; a generator would get them a support ticket.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Callout, EmptyState, PageHeader, Section, Spinner, Table } from "@/components/ui";

export default function ReportCardsPage() {
  return (
    <Shell requireRole="teacher">
      <ReportCards />
    </Shell>
  );
}

type Batch = { id: string; name: string; student_count: number };

type Row = {
  student_id: string;
  full_name: string;
  roll_number: string | null;
  tests_taken: number;
  tests_set: number;
  average_score: number | null;
  best_score: number | null;
  average_accuracy: number | null;
  rank: number | null;
};

type Cards = {
  batch_name: string;
  students: number;
  tests_set: number;
  ranks_withheld: boolean;
  rows: Row[];
};

function ReportCards() {
  const [batchId, setBatchId] = useState<string>("");

  const batches = useQuery({
    queryKey: ["institute-batches"],
    queryFn: () => apiGet<Batch[]>("/institute/batches"),
  });
  const active = batchId || batches.data?.[0]?.id || "";

  const cards = useQuery({
    queryKey: ["report-cards", active],
    queryFn: () => apiGet<Cards>(`/institute/batches/${active}/report-cards`),
    enabled: !!active,
  });

  if (batches.isLoading) return <Spinner label="Loading batches…" />;
  if (!batches.data?.length)
    return (
      <EmptyState
        icon="book"
        title="No batches yet"
        message="Create a batch and upload a student list first."
      />
    );

  return (
    <div className="animate-fade-up space-y-6">
      <div className="print:hidden">
        <PageHeader
          eyebrow="Insight"
          title="Report cards"
          subtitle="One row per student. Print for a PDF on your own letterhead."
        />
      </div>

      <div className="flex flex-wrap items-center gap-3 print:hidden">
        <select
          className="input max-w-xs"
          value={active}
          onChange={(e) => setBatchId(e.target.value)}
        >
          {batches.data.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name} ({b.student_count})
            </option>
          ))}
        </select>
        <button className="btn-ghost text-sm" onClick={() => window.print()}>
          Print
        </button>
      </div>

      {cards.isLoading ? (
        <Spinner />
      ) : cards.data ? (
        <>
          <div className="hidden print:block">
            <h1 className="text-lg font-semibold">{cards.data.batch_name}</h1>
            <p className="text-sm text-slate-500">
              {cards.data.students} students · {cards.data.tests_set} tests set
            </p>
          </div>

          <Section variant="flush">
            <Table>
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Attended</th>
                    <th>Average</th>
                    <th>Best</th>
                    <th>Accuracy</th>
                    <th>Rank</th>
                  </tr>
                </thead>
                <tbody>
                  {cards.data.rows.map((r) => {
                    // The number that explains every other number in the row.
                    const turnout =
                      r.tests_set > 0 ? r.tests_taken / r.tests_set : null;
                    return (
                      <tr key={r.student_id}>
                        <td>
                          <span className="font-medium text-slate-900">{r.full_name}</span>
                          {r.roll_number && (
                            <span className="ml-2 t-caption">{r.roll_number}</span>
                          )}
                        </td>
                        <td className="tabular-nums">
                          <span
                            className={
                              turnout !== null && turnout < 0.6
                                ? "text-danger-600"
                                : "text-slate-700"
                            }
                          >
                            {r.tests_taken} of {r.tests_set}
                          </span>
                          {turnout !== null && turnout < 0.6 && (
                            <Badge tone="red" className="ml-2 print:hidden">
                              missing tests
                            </Badge>
                          )}
                        </td>
                        <td className="tabular-nums">
                          {r.average_score ?? <span className="text-slate-300">—</span>}
                        </td>
                        <td className="tabular-nums">
                          {r.best_score ?? <span className="text-slate-300">—</span>}
                        </td>
                        <td className="tabular-nums">
                          {r.average_accuracy != null ? (
                            `${r.average_accuracy}%`
                          ) : (
                            <span className="text-slate-300">—</span>
                          )}
                        </td>
                        <td className="tabular-nums">
                          {r.rank ?? <span className="text-slate-300">—</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
            </Table>
          </Section>

          {cards.data.ranks_withheld && (
            <Callout tone="info">
              Ranks are withheld below five students — in a class of three a rank is a
              label a child carries, not information.
            </Callout>
          )}
        </>
      ) : null}
    </div>
  );
}
