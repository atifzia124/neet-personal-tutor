"use client";

/**
 * Compare Batches.
 *
 * The comparison a head of department actually wants is between *teachers*, and
 * this is the closest honest approximation of it. Which makes the withholding
 * threshold matter more here than on any other screen: a batch of four with one
 * strong student would otherwise look like the best-taught class in the
 * institute, and somebody would quote it in an appraisal.
 *
 * So a batch under five students shows its turnout — which is a fact about
 * attendance, not about teaching — and nothing else.
 */

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Callout, EmptyState, PageHeader, Section, Spinner, Table } from "@/components/ui";

export default function ComparePage() {
  return (
    <Shell requireRole="teacher">
      <Compare />
    </Shell>
  );
}

type Row = {
  id: string;
  name: string;
  students: number;
  tests_run: number;
  average_score: number | null;
  average_accuracy: number | null;
  completion_rate: number | null;
  withheld: boolean;
  weak_chapters: { chapter?: string; title?: string; marks_at_risk?: number }[];
};

function Compare() {
  const q = useQuery({
    queryKey: ["institute-compare"],
    queryFn: () => apiGet<Row[]>("/institute/compare"),
  });

  if (q.isLoading) return <Spinner label="Comparing batches…" />;
  const rows = q.data ?? [];
  const shown = rows.filter((r) => !r.withheld);
  const best = Math.max(...shown.map((r) => r.average_score ?? 0), 0);

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Insight"
        title="Compare batches"
        subtitle="Same syllabus, different rooms."
      />

      {rows.length === 0 ? (
        <EmptyState
          icon="chart"
          title="No batches yet"
          message="Create a batch and upload a student list to start comparing."
        />
      ) : (
        <>
          <Section variant="flush">
            <Table>
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>Students</th>
                    <th>Tests</th>
                    <th>Turnout</th>
                    <th>Avg score</th>
                    <th>Accuracy</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <span className="font-medium text-slate-900">{r.name}</span>
                        {r.average_score != null && r.average_score === best && best > 0 && (
                          <Badge tone="green" className="ml-2">
                            highest
                          </Badge>
                        )}
                      </td>
                      <td className="tabular-nums">{r.students}</td>
                      <td className="tabular-nums">{r.tests_run}</td>
                      <td className="tabular-nums">
                        {r.completion_rate != null ? (
                          <span
                            className={
                              r.completion_rate < 0.7 ? "text-danger-600" : "text-slate-700"
                            }
                          >
                            {Math.round(r.completion_rate * 100)}%
                          </span>
                        ) : (
                          <span className="text-slate-300">—</span>
                        )}
                      </td>
                      <td className="tabular-nums">
                        {r.withheld ? (
                          <span className="t-caption">withheld</span>
                        ) : (
                          r.average_score ?? <span className="text-slate-300">—</span>
                        )}
                      </td>
                      <td className="tabular-nums">
                        {r.withheld ? (
                          <span className="t-caption">withheld</span>
                        ) : r.average_accuracy != null ? (
                          `${r.average_accuracy}%`
                        ) : (
                          <span className="text-slate-300">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
            </Table>
          </Section>

          {rows.some((r) => r.withheld) && (
            <Callout tone="info">
              Scores are withheld under five students — an average of three results reads
              as a fact about the teaching and is not one.
            </Callout>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            {shown
              .filter((r) => r.weak_chapters.length > 0)
              .map((r) => (
                <Section key={r.id} title={r.name} description="Weakest chapters" variant="flush">
                  <div>
                    {r.weak_chapters.map((c, i) => (
                      <div key={i} className="row">
                        <span className="min-w-0 truncate text-sm text-slate-800">
                          {c.chapter ?? c.title ?? "—"}
                        </span>
                        {c.marks_at_risk != null && (
                          <Badge tone="amber">~{Math.round(c.marks_at_risk)} marks</Badge>
                        )}
                      </div>
                    ))}
                  </div>
                </Section>
              ))}
          </div>
        </>
      )}
    </div>
  );
}
