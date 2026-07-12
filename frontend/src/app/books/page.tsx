"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, PageHeader, EmptyState } from "@/components/ui";

export default function BooksPage() {
  return (
    <Shell requireRole="student">
      <Books />
    </Shell>
  );
}

function Books() {
  const books = useQuery({ queryKey: ["books"], queryFn: () => apiGet("/books") });

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        title="Books"
        subtitle="Read your NCERT textbooks with a tutor beside you — highlight, take notes, ask doubts, and practice as you go."
      />
      {books.isLoading ? (
        <Spinner />
      ) : books.data?.length ? (
        books.data.map((b: any) => (
          <div key={b.title} className="card">
            <h2 className="mb-3 font-semibold capitalize text-slate-900">{b.title}</h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {b.chapters.map((ch: any) => (
                <Link
                  key={ch.id}
                  href={`/books/${ch.id}`}
                  className="group flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 transition hover:border-brand-300 hover:bg-brand-50/40"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-800">
                      {ch.chapter_number ? `${ch.chapter_number}. ` : ""}
                      {ch.title}
                    </div>
                    <div className="text-xs text-slate-400">{ch.ncert_class.replace("_", " ")}</div>
                  </div>
                  <div className="ml-3 shrink-0 text-right">
                    {ch.progress_percent > 0 ? (
                      <span className="text-xs font-medium text-brand-600">
                        {Math.round(ch.progress_percent)}%
                      </span>
                    ) : (
                      <span className="text-xs text-slate-300 group-hover:text-brand-500">Read →</span>
                    )}
                  </div>
                </Link>
              ))}
            </div>
          </div>
        ))
      ) : (
        <EmptyState icon="📚" title="No books yet" message="Readable chapters will appear here." />
      )}
    </div>
  );
}
