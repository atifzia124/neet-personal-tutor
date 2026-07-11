"use client";

import { ReactNode } from "react";

export function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-gradient-to-br from-brand-50 via-[#f6f7fb] to-purple-50 p-4">
      {/* soft decorative blobs */}
      <div className="pointer-events-none absolute -left-24 -top-24 h-72 w-72 rounded-full bg-brand-200/40 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-24 -right-24 h-72 w-72 rounded-full bg-purple-200/40 blur-3xl" />

      <div className="relative w-full max-w-md animate-fade-up">
        <div className="mb-6 flex items-center justify-center gap-2">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-brand-700 text-lg font-bold text-white shadow-[0_4px_16px_rgba(26,94,235,0.4)]">
            आ
          </span>
          <span className="text-2xl font-bold tracking-tight">Aarambh</span>
        </div>
        <div className="card !p-6 shadow-[0_8px_32px_rgba(16,24,40,0.08)]">
          <h1 className="text-xl font-bold text-slate-900">{title}</h1>
          <p className="mb-5 mt-1 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
        <p className="mt-4 text-center text-xs text-slate-400">Your personal AI tutor for NEET-UG</p>
      </div>
    </div>
  );
}
