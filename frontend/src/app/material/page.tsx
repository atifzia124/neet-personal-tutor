"use client";

/**
 * What a student's institutes have shared with them.
 *
 * Grouped by institute rather than by subject, because a student enrolled in
 * three places needs to know *who* set the worksheet — "Sunrise said to do
 * this" is the actionable form, and three institutes' Genetics notes in one
 * undifferentiated list is not.
 *
 * Files download through an authenticated route rather than a direct URL. That
 * is deliberate on the server side too: there is no static mount, so a link
 * copied out of this page and pasted by someone else's student does not work.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet, getAccess } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, EmptyState, Icon, PageHeader, Section, Spinner } from "@/components/ui";

export default function MaterialPage() {
  return (
    <Shell requireRole="student">
      <Material />
    </Shell>
  );
}

type Shared = {
  id: string;
  kind: "notes" | "assignment" | "video" | "reference";
  title: string;
  description: string | null;
  institute_name: string;
  batch_name: string | null;
  chapter_title: string | null;
  topic: string | null;
  is_file: boolean;
  original_filename: string | null;
  size_bytes: number | null;
  external_url: string | null;
  created_at: string;
};

const KIND_LABEL: Record<string, string> = {
  notes: "Notes",
  assignment: "Assignment",
  video: "Video",
  reference: "Reference",
};

function fileSize(bytes: number | null): string {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function Material() {
  const [busy, setBusy] = useState("");
  const shared = useQuery({
    queryKey: ["shared-content"],
    queryFn: () => apiGet<Shared[]>("/content/shared"),
  });

  /**
   * Fetch with the auth header, then hand the blob to the browser. An anchor
   * straight to the API would arrive without a token and 401 — the file route
   * is authenticated precisely so a copied link is worthless to anyone else.
   */
  async function download(item: Shared) {
    setBusy(item.id);
    try {
      const res = await fetch(`/api/v1/content/shared/${item.id}/download`, {
        headers: { Authorization: `Bearer ${getAccess() ?? ""}` },
      });
      if (!res.ok) throw new Error();
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = item.original_filename ?? item.title;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      // Left silent on purpose: the row stays, and a retry is one tap away.
    } finally {
      setBusy("");
    }
  }

  const rows = shared.data ?? [];
  const byInstitute = new Map<string, Shared[]>();
  for (const row of rows) {
    byInstitute.set(row.institute_name, [...(byInstitute.get(row.institute_name) ?? []), row]);
  }

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader
        eyebrow="Learn"
        title="Material"
        subtitle="Notes, worksheets and lectures your institutes have shared with you."
      />

      {shared.isLoading ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <EmptyState
          icon="book"
          title="Nothing shared yet"
          message="When your institute uploads notes or a worksheet, it appears here."
        />
      ) : (
        [...byInstitute.entries()].map(([institute, items]) => (
          <Section key={institute} title={institute} variant="flush">
            <div>
              {items.map((item) => (
                <div key={item.id} className="row">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium text-slate-900">
                        {item.title}
                      </span>
                      <Badge>{KIND_LABEL[item.kind] ?? item.kind}</Badge>
                    </div>
                    <div className="t-caption">
                      {item.batch_name ?? "Everyone"}
                      {item.chapter_title ? ` · ${item.chapter_title}` : ""}
                      {item.is_file ? ` · ${fileSize(item.size_bytes)}` : ""}
                      {item.description ? ` · ${item.description}` : ""}
                    </div>
                  </div>
                  <div className="shrink-0">
                    {item.is_file ? (
                      <button
                        className="link-action text-xs"
                        disabled={busy === item.id}
                        onClick={() => download(item)}
                      >
                        {busy === item.id ? "Opening…" : "Download"}
                      </button>
                    ) : item.external_url ? (
                      <a
                        className="link-action inline-flex items-center gap-1 text-xs"
                        href={item.external_url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        Open
                        <Icon name="arrowRight" size={13} />
                      </a>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </Section>
        ))
      )}
    </div>
  );
}
