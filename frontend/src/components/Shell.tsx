"use client";

/**
 * App shell and navigation.
 *
 * The sidebar was a flat list of twelve items in which several destinations
 * overlapped — three of them showed mastery data, two of them started a timed
 * test. Flat lists of that length force the student to re-read every label on
 * every visit, and ambiguous labels make them guess.
 *
 * It is now nine destinations in three named groups that match how a study day
 * actually runs: **Learn** (take material in), **Practise** (produce answers),
 * **Track** (see where you stand). "Today" sits above the groups because it is
 * the one place you land every morning.
 */

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { Badge, Icon, IconName, Spinner } from "./ui";
import { Assistant } from "./Assistant";
import { useExamLocked } from "@/lib/examLock";

type NavItem = {
  href: string;
  label: string;
  icon: IconName;
  /** Routes that should also light this item up (merged/legacy paths). */
  match?: string[];
  /** Highlight only on an exact path. For a parent route that has children —
   *  otherwise "Dashboard" stays lit on every screen beneath /institute. */
  exact?: boolean;
};
type NavGroup = { group: string | null; items: NavItem[] };

const STUDENT_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/today", label: "Today", icon: "home", match: ["/dashboard"] }] },
  {
    group: "Learn",
    items: [
      { href: "/read", label: "Read", icon: "read", match: ["/books"] },
      // Only meaningful for students enrolled in an institute; the page says so
      // rather than the nav item disappearing, because a missing item reads as
      // a bug to a student whose friend has it.
      { href: "/material", label: "Material", icon: "layers" },
      { href: "/tutor", label: "AI Tutor", icon: "chat" },
    ],
  },
  {
    group: "Practise",
    items: [
      { href: "/practice", label: "Practice", icon: "target" },
      // CBT Mode absorbed the old Mock Tests page: NEET is going computer-based,
      // so there is no longer a reason to offer two different timed-test screens.
      { href: "/exams", label: "Exams", icon: "monitor", match: ["/exam", "/mocks"] },
      { href: "/solutions", label: "Solutions", icon: "read" },
      { href: "/revision", label: "Revision", icon: "refresh" },
      { href: "/notebook", label: "Notebook", icon: "book" },
    ],
  },
  {
    group: "Track",
    items: [
      { href: "/planner", label: "Study Plan", icon: "calendar" },
      // Progress, Analytics and Syllabus were three views of the same question
      // ("where do I stand?"). They are now tabs on one page.
      { href: "/progress", label: "Progress", icon: "trend", match: ["/analytics", "/syllabus"] },
      // Weakness earns its own destination: the correct response to it is an
      // action, and the action is one tap from that page.
      { href: "/weak-areas", label: "Weak Areas", icon: "alert" },
      { href: "/leaderboard", label: "Leaderboard", icon: "flame" },
    ],
  },
];

const PARENT_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/parent", label: "This week", icon: "home", exact: true }] },
  // Fees is the screen a parent opens most often and the one with least to do
  // with studying. It gets its own destination rather than being folded into
  // the weekly note, which a parent reads once and a fee they check monthly.
  { group: null, items: [{ href: "/parent/fees", label: "Fees & notices", icon: "calendar" }] },
];
const ADMIN_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/admin", label: "Content Ops", icon: "layers" }] },
];
// The institute console. A teacher is not a student with extra buttons — they
// see batches and cohorts, never a syllabus or a practice queue.
const TEACHER_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/institute", label: "Dashboard", icon: "home", exact: true }] },
  {
    group: "Assess",
    items: [
      { href: "/institute/tests", label: "Test Series", icon: "monitor" },
      { href: "/institute/live", label: "Live Monitor", icon: "flame" },
      { href: "/institute/bank", label: "Question Bank", icon: "layers" },
    ],
  },
  {
    group: "Insight",
    items: [
      { href: "/institute/compare", label: "Compare Batches", icon: "chart" },
      { href: "/institute/reports", label: "Report Cards", icon: "book" },
    ],
  },
  {
    group: "Manage",
    items: [
      { href: "/institute/batches", label: "Batches", icon: "users" },
      { href: "/institute/settings", label: "Settings", icon: "target" },
    ],
  },
];

export function Shell({
  children,
  requireRole,
}: {
  children: React.ReactNode;
  requireRole?: string;
}) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const examLocked = useExamLocked();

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

  // Lock body scroll while the mobile drawer is open.
  useEffect(() => {
    document.body.style.overflow = mobileOpen ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [mobileOpen]);

  if (loading || !user)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );

  const groups =
    user.role === "student"
      ? STUDENT_NAV
      : user.role === "parent"
      ? PARENT_NAV
      : user.role === "teacher"
      ? TEACHER_NAV
      : ADMIN_NAV;

  const isActive = (item: NavItem) =>
    pathname === item.href ||
    (!item.exact && pathname.startsWith(`${item.href}/`)) ||
    (item.match ?? []).some((m) => pathname === m || pathname.startsWith(`${m}/`));

  const navLinks = (
    <nav className="flex-1 space-y-1">
      {groups.map((g, gi) => (
        <div key={g.group ?? `g${gi}`}>
          {g.group && (
            <p className="px-2.5 pb-[7px] pt-4 text-[0.6875rem] font-semibold uppercase tracking-[0.06em] text-slate-400">
              {g.group}
            </p>
          )}
          <div className="space-y-[2px]">
            {g.items.map((item) => {
              const active = isActive(item);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`group relative flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-[0.84375rem] transition ${
                    active
                      ? "bg-brand-50 font-semibold text-brand-700"
                      : "font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  <Icon
                    name={item.icon}
                    size={16}
                    className={active ? "text-brand-600" : "text-slate-400 group-hover:text-slate-500"}
                  />
                  {item.label}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );

  const userBlock = (
    <div className="mt-4 border-t border-slate-100 pt-3 md:hidden">
      <button onClick={logout} className="btn-quiet w-full justify-start !px-2.5">
        <Icon name="logout" size={15} />
        Log out
      </button>
    </div>
  );

  const logo = (
    <Link href={homeFor(user.role)} className="flex items-center gap-2.5">
      <span className="grid h-7 w-7 place-items-center rounded-[9px] bg-gradient-to-br from-brand-500 to-brand-700 text-[0.875rem] font-bold text-white">
        आ
      </span>
      <span className="text-[0.9375rem] font-bold tracking-[-0.02em]">Aarambh</span>
    </Link>
  );

  return (
    <div className="min-h-screen">
      {/* --------------------------------- topbar ---------------------------
          A dark bar carrying the identity, so the working area below it is
          entirely white and slate. Putting the logo and the account in the
          sidebar made the sidebar do two unrelated jobs, and the eye had to
          skip past them to reach the navigation on every visit. */}
      <header className="topbar sticky top-0 z-50 flex h-[52px] items-center gap-4 bg-slate-900 px-5 text-white">
        <button
          aria-label={mobileOpen ? "Close menu" : "Open menu"}
          aria-expanded={mobileOpen}
          className="grid h-8 w-8 place-items-center rounded-[9px] bg-white/10 md:hidden"
          onClick={() => setMobileOpen(!mobileOpen)}
        >
          <Icon name={mobileOpen ? "close" : "menu"} size={17} />
        </button>
        {logo}

        <div className="ml-auto flex items-center gap-3">
          <Badge tone={user.tier === "free" ? "slate" : "brand"}>
            {user.tier.toUpperCase()}
          </Badge>
          <span className="hidden text-[0.8125rem] text-slate-300 sm:inline">
            {user.full_name || user.email}
          </span>
          <span className="grid h-7 w-7 place-items-center rounded-full bg-brand-600 text-[0.6875rem] font-semibold uppercase text-white">
            {initials(user.full_name || user.email)}
          </span>
          <button
            onClick={logout}
            aria-label="Log out"
            className="hidden h-[30px] w-[30px] place-items-center rounded-[9px] bg-white/10 text-white transition hover:bg-white/20 md:grid"
          >
            <Icon name="logout" size={15} />
          </button>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-52px)]">
        {/* ---------------------------- desktop rail --------------------- */}
        <aside className="sticky top-[52px] hidden h-[calc(100vh-52px)] w-[230px] shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white px-3 py-3.5 md:flex">
          {navLinks}
        </aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-40 md:hidden" onClick={() => setMobileOpen(false)}>
            <div className="absolute inset-0 bg-slate-900/30 backdrop-blur-sm" />
            <div
              className="animate-fade-up absolute inset-x-3 top-[60px] max-h-[80vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white p-3 shadow-e4"
              onClick={(e) => e.stopPropagation()}
            >
              {navLinks}
              {userBlock}
            </div>
          </div>
        )}

        <main className="min-w-0 flex-1 overflow-x-hidden">
          <div className="mx-auto max-w-[1220px] px-4 pb-16 pt-6 md:px-[30px] md:pt-[26px]">
            {children}
          </div>
        </main>
      </div>

      {/* On every screen, for every role — and locked, not hidden, during an
          exam. A student who sees the reason understands the product is
          protecting the value of their own rank. */}
      <Assistant role={user.role} locked={examLocked} />
    </div>
  );
}

function initials(name: string) {
  const parts = name.replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).slice(0, 2) || "?";
}

export function homeFor(role: string) {
  if (role === "parent") return "/parent";
  if (role === "admin") return "/admin";
  if (role === "teacher") return "/institute";
  return "/today";
}
