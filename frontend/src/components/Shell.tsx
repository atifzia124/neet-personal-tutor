"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { Spinner, Badge } from "./ui";

type NavItem = [href: string, label: string, icon: keyof typeof ICONS];

const STUDENT_NAV: NavItem[] = [
  ["/dashboard", "Dashboard", "home"],
  ["/books", "Books", "read"],
  ["/tutor", "AI Tutor", "chat"],
  ["/practice", "Practice", "target"],
  ["/mocks", "Mock Tests", "clock"],
  ["/notebook", "Notebook", "book"],
  ["/revision", "Revision", "refresh"],
  ["/planner", "Study Plan", "calendar"],
  ["/progress", "Progress", "trend"],
  ["/syllabus", "Syllabus", "layers"],
  ["/analytics", "Analytics", "chart"],
];
const PARENT_NAV: NavItem[] = [["/parent", "Children", "home"]];
const ADMIN_NAV: NavItem[] = [["/admin", "Content Ops", "layers"]];

const ICONS = {
  home: <path d="M3 10.5L12 3l9 7.5V21a1 1 0 01-1 1h-5v-7h-6v7H4a1 1 0 01-1-1v-10.5z" />,
  chat: <path d="M21 12a8 8 0 01-8 8H4l2-3a8 8 0 1115-5z" />,
  target: (
    <>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="12" cy="12" r="0.5" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 3" />
    </>
  ),
  book: <path d="M4 4h7a3 3 0 013 3v13a2 2 0 00-2-2H4V4zm16 0h-6a3 3 0 00-3 3v13a2 2 0 012-2h7V4z" />,
  read: (
    <>
      <path d="M12 7v14" />
      <path d="M3 5.5A2.5 2.5 0 015.5 3H10a2 2 0 012 2v14a2 2 0 00-2-1.5H5.5A2.5 2.5 0 013 15V5.5z" />
      <path d="M21 5.5A2.5 2.5 0 0018.5 3H14a2 2 0 00-2 2v14a2 2 0 012-1.5h4.5A2.5 2.5 0 0021 15V5.5z" />
    </>
  ),
  refresh: <path d="M20 11a8 8 0 10-2.34 5.66M20 5v6h-6" />,
  calendar: (
    <>
      <rect x="3" y="5" width="18" height="16" rx="2" />
      <path d="M8 3v4M16 3v4M3 11h18" />
    </>
  ),
  trend: <path d="M3 17l6-6 4 4 8-8M15 7h6v6" />,
  layers: <path d="M12 3l9 5-9 5-9-5 9-5zm-9 9l9 5 9-5" />,
  chart: <path d="M4 20V10m6 10V4m6 16v-7m4 7H2" />,
} as const;

function Icon({ name, className = "" }: { name: keyof typeof ICONS; className?: string }) {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      {ICONS[name]}
    </svg>
  );
}

export function Shell({ children, requireRole }: { children: React.ReactNode; requireRole?: string }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
    if (!loading && user && requireRole && user.role !== requireRole) {
      router.replace(homeFor(user.role));
    }
    if (!loading && user?.role === "student" && user.onboarding_completed === false) {
      router.replace("/onboarding");
    }
  }, [loading, user, requireRole, router]);

  useEffect(() => setMobileOpen(false), [pathname]);

  if (loading || !user)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );

  const nav = user.role === "student" ? STUDENT_NAV : user.role === "parent" ? PARENT_NAV : ADMIN_NAV;

  const navLinks = (
    <nav className="flex-1 space-y-0.5">
      {nav.map(([href, label, icon]) => {
        const active = pathname === href;
        return (
          <Link
            key={href}
            href={href}
            className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition ${
              active
                ? "bg-brand-600 text-white shadow-[0_2px_8px_rgba(26,94,235,0.35)]"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Icon name={icon} className={active ? "text-white" : "text-slate-400"} />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  const userBlock = (
    <div className="mt-4 border-t border-slate-100 pt-4">
      <div className="truncate px-2 text-sm font-medium">{user.full_name || user.email}</div>
      <div className="mb-2 px-2">
        <Badge tone={user.tier === "free" ? "slate" : "brand"}>{user.tier.toUpperCase()}</Badge>
      </div>
      <button onClick={logout} className="btn-ghost w-full">
        Log out
      </button>
    </div>
  );

  const logo = (
    <Link href={homeFor(user.role)} className="flex items-center gap-2 px-2">
      <span className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 font-bold text-white shadow-[0_2px_8px_rgba(26,94,235,0.4)]">
        आ
      </span>
      <span className="text-lg font-bold tracking-tight">Aarambh</span>
    </Link>
  );

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-slate-200/80 bg-white p-4 md:flex">
        <div className="mb-6">{logo}</div>
        {navLinks}
        {userBlock}
      </aside>

      {/* Mobile top bar */}
      <div className="fixed inset-x-0 top-0 z-40 flex items-center justify-between border-b border-slate-200/80 bg-white/90 px-4 py-2.5 backdrop-blur md:hidden">
        {logo}
        <button
          aria-label="Menu"
          className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 text-slate-600"
          onClick={() => setMobileOpen(!mobileOpen)}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            {mobileOpen ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
          </svg>
        </button>
      </div>
      {mobileOpen && (
        <div className="fixed inset-0 z-30 md:hidden" onClick={() => setMobileOpen(false)}>
          <div className="absolute inset-0 bg-slate-900/30 backdrop-blur-sm" />
          <div
            className="absolute right-3 top-14 w-64 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl animate-fade-up"
            onClick={(e) => e.stopPropagation()}
          >
            {navLinks}
            {userBlock}
          </div>
        </div>
      )}

      <main className="min-w-0 flex-1 overflow-x-hidden pt-14 md:pt-0">
        <div className="mx-auto max-w-6xl px-4 py-6 md:px-8 md:py-8">{children}</div>
      </main>
    </div>
  );
}

export function homeFor(role: string) {
  if (role === "parent") return "/parent";
  if (role === "admin") return "/admin";
  return "/dashboard";
}
