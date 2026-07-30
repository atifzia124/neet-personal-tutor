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

type NavItem = {
  href: string;
  label: string;
  icon: IconName;
  /** Routes that should also light this item up (merged/legacy paths). */
  match?: string[];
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
    ],
  },
];

const PARENT_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/parent", label: "Children", icon: "home" }] },
];
const ADMIN_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/admin", label: "Content Ops", icon: "layers" }] },
];
// The institute console. A teacher is not a student with extra buttons — they
// see batches and cohorts, never a syllabus or a practice queue.
const TEACHER_NAV: NavGroup[] = [
  { group: null, items: [{ href: "/institute", label: "Batches", icon: "users" }] },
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
    pathname.startsWith(`${item.href}/`) ||
    (item.match ?? []).some((m) => pathname === m || pathname.startsWith(`${m}/`));

  const navLinks = (
    <nav className="flex-1 space-y-5">
      {groups.map((g, gi) => (
        <div key={g.group ?? `g${gi}`}>
          {g.group && <p className="t-eyebrow mb-2 px-3">{g.group}</p>}
          <div className="space-y-0.5">
            {g.items.map((item) => {
              const active = isActive(item);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`group relative flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition ${
                    active
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <Icon
                    name={item.icon}
                    className={active ? "text-white" : "text-slate-400 group-hover:text-slate-500"}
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
    <div className="mt-5 border-t border-slate-100 pt-4">
      <div className="flex items-center gap-2.5 px-1">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-slate-100 text-xs font-semibold uppercase text-slate-500">
          {initials(user.full_name || user.email)}
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium text-slate-800">
            {user.full_name || user.email}
          </div>
          <Badge tone={user.tier === "free" ? "slate" : "brand"}>{user.tier.toUpperCase()}</Badge>
        </div>
      </div>
      <button onClick={logout} className="btn-quiet mt-2 w-full justify-start !px-3">
        <Icon name="logout" size={15} />
        Log out
      </button>
    </div>
  );

  const logo = (
    <Link href={homeFor(user.role)} className="flex items-center gap-2.5 px-1">
      <span className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 text-sm font-bold text-white shadow-e1">
        आ
      </span>
      <span className="text-[0.9375rem] font-semibold tracking-[-0.01em] text-slate-900">
        Aarambh
      </span>
    </Link>
  );

  return (
    <div className="flex min-h-screen">
      {/* ------------------------------ desktop rail ------------------------ */}
      <aside className="sticky top-0 hidden h-screen w-[15rem] shrink-0 flex-col border-r border-slate-200/70 bg-white px-3 py-4 md:flex">
        <div className="mb-6 px-2">{logo}</div>
        {navLinks}
        {userBlock}
      </aside>

      {/* ------------------------------ mobile bar -------------------------- */}
      <div className="fixed inset-x-0 top-0 z-40 flex items-center justify-between border-b border-slate-200/70 bg-white/85 px-4 py-2.5 backdrop-blur-md md:hidden">
        {logo}
        <button
          aria-label={mobileOpen ? "Close menu" : "Open menu"}
          aria-expanded={mobileOpen}
          className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 text-slate-600"
          onClick={() => setMobileOpen(!mobileOpen)}
        >
          <Icon name={mobileOpen ? "close" : "menu"} size={18} />
        </button>
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 z-30 md:hidden" onClick={() => setMobileOpen(false)}>
          <div className="absolute inset-0 bg-slate-900/30 backdrop-blur-sm" />
          <div
            className="animate-fade-up absolute inset-x-3 top-14 max-h-[80vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white p-3 shadow-e3"
            onClick={(e) => e.stopPropagation()}
          >
            {navLinks}
            {userBlock}
          </div>
        </div>
      )}

      <main className="min-w-0 flex-1 overflow-x-hidden pt-14 md:pt-0">
        <div className="mx-auto max-w-5xl px-4 py-7 md:px-10 md:py-10">{children}</div>
      </main>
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
