"use client";

/**
 * Shared UI primitives.
 *
 * Pages should compose from here rather than hand-rolling `card + h2 + link`
 * blocks — that ad-hoc pattern is what made every panel look equally important
 * and the app feel flat. `Section` in particular encodes the hierarchy: a
 * heading, an optional "go deeper" action, and one level of visual weight.
 */

import Link from "next/link";
import { ReactNode } from "react";

/* ============================== iconography ==============================
   One line-icon set at a single stroke weight, shared by the sidebar and the
   pages. Emoji were doing this job before; they render differently on every
   OS, can't inherit colour, and read as decoration rather than navigation. */

export const ICONS = {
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
  users: (
    <>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
    </>
  ),
  monitor: (
    <>
      <rect x="2.5" y="4" width="19" height="13" rx="2" />
      <path d="M8.5 21h7M12 17v4" />
    </>
  ),
  flame: (
    <path d="M12 3s5 4.5 5 9a5 5 0 01-10 0c0-1.6.8-3 1.6-4 .2 1 .9 1.8 1.7 1.8 1.2 0 1.7-1 1.7-2.3C12 6 12 4.6 12 3z" />
  ),
  spark: <path d="M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4L12 3z" />,
  check: <path d="M4 12.5l5 5L20 6.5" />,
  alert: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5M12 16.2v.3" />
    </>
  ),
  arrowRight: <path d="M4 12h15m-6-6l6 6-6 6" />,
  chevronDown: <path d="M6 9.5l6 6 6-6" />,
  chevronRight: <path d="M9.5 6l6 6-6 6" />,
  plus: <path d="M12 5v14M5 12h14" />,
  logout: (
    <>
      <path d="M15 4h3a2 2 0 012 2v12a2 2 0 01-2 2h-3" />
      <path d="M10 8l-4 4 4 4M6 12h9" />
    </>
  ),
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
} as const;

export type IconName = keyof typeof ICONS;

export function Icon({
  name,
  className = "",
  size = 17,
}: {
  name: IconName;
  className?: string;
  size?: number;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
      aria-hidden="true"
    >
      {ICONS[name]}
    </svg>
  );
}

/* ================================ feedback =============================== */

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 text-sm text-slate-500" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-200 border-t-brand-600" />
      {label ?? "Loading…"}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-slate-100 ${className}`} />;
}

export function EmptyState({
  icon,
  title,
  message,
  action,
}: {
  icon?: IconName;
  title: string;
  message?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-slate-200 bg-white px-6 py-10 text-center">
      {icon && (
        <div className="mb-3 grid h-10 w-10 place-items-center rounded-xl bg-slate-50 text-slate-400">
          <Icon name={icon} size={18} />
        </div>
      )}
      <p className="text-[0.9375rem] font-semibold text-slate-900">{title}</p>
      {message && <p className="mt-1 max-w-sm t-body">{message}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Inline notice. `tone` carries the meaning; there is no decorative variant. */
export function Callout({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: "info" | "warning" | "success" | "danger";
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
}) {
  // A left rule and a tint, rather than a fully bordered box. A page with three
  // outlined boxes on it reads as three warnings; a page with three tinted
  // rules reads as a page with notes on it.
  const tones = {
    info: "border-l-brand-500 bg-brand-50 text-slate-700",
    warning: "border-l-warning-500 bg-warning-50 text-warning-700",
    success: "border-l-success-500 bg-success-50 text-success-700",
    danger: "border-l-danger-500 bg-danger-50 text-danger-700",
  } as const;
  return (
    <div
      className={`flex flex-wrap items-center justify-between gap-3 rounded-r-xl border-l-[3px] px-3.5 py-2.5 ${tones[tone]}`}
    >
      <div className="min-w-0 text-[0.8125rem] leading-[1.6]">
        {title && <div className="font-semibold">{title}</div>}
        {children}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

/* ================================= layout ================================ */

/**
 * Every page starts with one of these. The eyebrow is what makes the app feel
 * navigable — it names which of the three areas you're standing in, which a
 * title alone never did.
 */
export function PageHeader({
  eyebrow,
  title,
  subtitle,
  action,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <p className="t-eyebrow mb-1">{eyebrow}</p>}
        <h1 className="t-display">{title}</h1>
        {/* One line. A three-line subtitle under every heading is the fastest
            way to make a product feel like it is explaining itself. */}
        {subtitle && <p className="mt-1 max-w-2xl t-body">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}

/**
 * A titled block. `href`/`actionLabel` render the "go deeper" link that used to
 * be copy-pasted into every panel.
 *
 * `flush` drops the padding so lists can run edge to edge; `plain` drops the
 * card entirely, for sections that group other cards rather than content.
 */
export function Section({
  title,
  description,
  href,
  actionLabel = "Open",
  action,
  variant = "card",
  children,
  className = "",
}: {
  title?: ReactNode;
  description?: ReactNode;
  href?: string;
  actionLabel?: string;
  action?: ReactNode;
  variant?: "card" | "flush" | "plain";
  children: ReactNode;
  className?: string;
}) {
  const hasHeader = Boolean(title || description || href || action);
  const header = hasHeader && (
    <div
      className={`flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 ${
        variant === "flush" ? "px-[1.125rem] pb-3 pt-4" : "mb-3"
      }`}
    >
      <div className="min-w-0">
        {title && <h2 className="t-heading">{title}</h2>}
        {description && <p className="mt-0.5 t-body">{description}</p>}
      </div>
      {action ??
        (href && (
          <Link href={href} className="link-action">
            {actionLabel}
            <Icon name="arrowRight" size={14} />
          </Link>
        ))}
    </div>
  );

  const shell = variant === "card" ? "card" : variant === "flush" ? "card-flush" : "";
  return (
    <section className={`${shell} ${className}`.trim()}>
      {header}
      {children}
    </section>
  );
}

/** Horizontal tab bar. Used where three pages were merged into one. */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { key: T; label: string; icon?: IconName }[];
  value: T;
  onChange: (key: T) => void;
}) {
  return (
    <div
      role="tablist"
      className="inline-flex w-fit max-w-full gap-0.5 overflow-x-auto rounded-xl border border-slate-200 bg-white p-[3px] shadow-e1"
    >
      {tabs.map((t) => {
        const active = t.key === value;
        return (
          <button
            key={t.key}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.key)}
            className={`inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-[0.9375rem] py-[0.375rem] text-[0.8125rem] font-medium transition ${
              active
                ? "bg-slate-900 text-white"
                : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            }`}
          >
            {t.icon && <Icon name={t.icon} size={15} />}
            {t.label}
          </button>
        );
      })}
    </div>
  );
}

/* ================================== data ================================= */

export function Stat({
  label,
  value,
  sub,
  accent,
  tone,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  accent?: string;
  tone?: "success" | "danger" | "warning" | "brand";
}) {
  const tones = {
    success: "text-success-600",
    danger: "text-danger-600",
    warning: "text-warning-600",
    brand: "text-brand-700",
  } as const;
  return (
    <div className="card">
      {/* The number leads. A label above it makes the eye read the label
          first, and the label is never the thing anyone came for. */}
      <div className={`t-metric ${accent ?? (tone ? tones[tone] : "")}`}>{value}</div>
      <div className="mt-1 text-[0.75rem] text-slate-600">{label}</div>
      {sub && <div className="mt-2 t-faint">{sub}</div>}
    </div>
  );
}

/** Label/value row with an optional week-over-week delta. */
export function MetricRow({
  label,
  value,
  delta,
  suffix = "",
  invert = false,
}: {
  label: ReactNode;
  value: ReactNode;
  delta?: number;
  suffix?: string;
  /** Set when *lower is better* (time lost, mistakes) so colour stays honest. */
  invert?: boolean;
}) {
  const good = delta != null && (invert ? delta < 0 : delta > 0);
  return (
    <div className="flex items-center justify-between gap-4 text-sm">
      <span className="text-slate-500">{label}</span>
      <span className="flex items-center gap-1.5 font-semibold tabular-nums text-slate-800">
        {value}
        {delta != null && delta !== 0 && (
          <span className={`text-xs font-medium ${good ? "text-success-600" : "text-danger-500"}`}>
            {delta > 0 ? "▲" : "▼"}
            {Math.abs(delta)}
            {suffix}
          </span>
        )}
      </span>
    </div>
  );
}

export function Bar({
  value,
  color = "bg-brand-500",
  className = "",
}: {
  value: number;
  color?: string;
  className?: string;
}) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className={`h-[7px] w-full overflow-hidden rounded-full bg-slate-100 ${className}`}>
      <div
        className={`h-full rounded-full ${color} transition-[width] duration-500 ease-out`}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

/** Mastery bar with the conventional three-band colouring. */
export function MasteryBar({ value }: { value: number }) {
  const color =
    value > 0.66 ? "bg-success-500" : value > 0.33 ? "bg-warning-400" : "bg-danger-400";
  return <Bar value={value} color={color} />;
}

export function Badge({
  children,
  tone = "slate",
  className = "",
}: {
  children: ReactNode;
  tone?: string;
  className?: string;
}) {
  const tones: Record<string, string> = {
    slate: "bg-slate-100 text-slate-600",
    green: "bg-success-50 text-success-700",
    red: "bg-danger-50 text-danger-700",
    amber: "bg-warning-50 text-warning-700",
    brand: "bg-brand-50 text-brand-700",
    purple: "bg-violet-50 text-violet-700",
    solid: "bg-slate-900 text-white",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-lg px-[0.5625rem] py-[0.15625rem] text-[0.71875rem] font-medium ${
        tones[tone] ?? tones.slate
      } ${className}`}
    >
      {children}
    </span>
  );
}

/** Circular progress — the daily goal ring. */
export function ProgressRing({
  value,
  size = 72,
  stroke = 7,
  label,
  sublabel,
}: {
  value: number; // 0..1
  size?: number;
  stroke?: number;
  label?: ReactNode;
  sublabel?: ReactNode;
}) {
  const clamped = Math.max(0, Math.min(1, value));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <div
      className="relative inline-flex items-center justify-center"
      style={{ width: size, height: size }}
    >
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth={stroke}
          className="stroke-slate-100"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - clamped)}
          className={clamped >= 1 ? "stroke-success-500" : "stroke-brand-500"}
          style={{ transition: "stroke-dashoffset 0.6s cubic-bezier(0.22,1,0.36,1)" }}
        />
      </svg>
      <div className="absolute flex flex-col items-center leading-none">
        {label && <span className="text-sm font-semibold tabular-nums text-slate-900">{label}</span>}
        {sublabel && <span className="mt-1 text-[10px] text-slate-400">{sublabel}</span>}
      </div>
    </div>
  );
}

/** Bookmark toggle (star). */
export function BookmarkButton({
  bookmarked,
  onToggle,
  busy,
}: {
  bookmarked: boolean;
  onToggle: () => void;
  busy?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      disabled={busy}
      aria-pressed={bookmarked}
      title={bookmarked ? "Remove bookmark" : "Bookmark this question"}
      className={`grid h-8 w-8 place-items-center rounded-lg border transition ${
        bookmarked
          ? "border-warning-200 bg-warning-50 text-warning-500"
          : "border-slate-200 bg-white text-slate-300 hover:text-warning-400"
      }`}
    >
      <svg
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill={bookmarked ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      >
        <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z" />
      </svg>
    </button>
  );
}

/* ============================== composition ============================== */

/**
 * A stepper across the top of a multi-stage form.
 *
 * Its job is not decoration: it tells someone filling in step 2 how much is
 * left, which is the difference between a form people finish and a form people
 * abandon. Completed steps go emerald rather than staying accent, so "done" and
 * "here" are never the same colour.
 */
export function Steps({
  steps,
  current,
}: {
  steps: string[];
  /** Zero-based index of the step being worked on. */
  current: number;
}) {
  return (
    <div className="flex overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-e1">
      {steps.map((label, i) => {
        const done = i < current;
        const here = i === current;
        return (
          <div
            key={label}
            className={`flex flex-1 items-center gap-2 border-b-2 px-4 py-3 text-[0.8125rem] font-medium ${
              here
                ? "border-brand-600 text-brand-700"
                : done
                ? "border-transparent text-success-600"
                : "border-transparent text-slate-400"
            }`}
          >
            <span
              className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-[0.6875rem] font-semibold ${
                here
                  ? "bg-brand-600 text-white"
                  : done
                  ? "bg-success-500 text-white"
                  : "bg-slate-200 text-slate-600"
              }`}
            >
              {done ? "✓" : i + 1}
            </span>
            <span className="truncate">{label}</span>
          </div>
        );
      })}
    </div>
  );
}

/**
 * A large selectable card — the shape a decision should take when the options
 * are not comparable at a glance.
 *
 * A radio list makes someone read four labels and infer the difference. This
 * gives each option a sentence and a set of tags, which is what "upload my own
 * paper" versus "draw from the bank" actually needs: they are different
 * workflows, not different values of one field.
 */
export function SourcePick({
  icon,
  title,
  description,
  tags,
  hint,
  selected,
  onClick,
}: {
  icon: IconName;
  title: string;
  description: string;
  tags?: string[];
  /** A short line under the tags — "most institutes start here". */
  hint?: string;
  selected?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={`rounded-2xl border p-4 text-left shadow-e1 transition ${
        selected
          ? "border-brand-600 bg-brand-50 ring-[3px] ring-brand-100"
          : "border-slate-200 bg-white hover:border-brand-200 hover:shadow-e3"
      }`}
    >
      <span
        className={`mb-2.5 grid h-9 w-9 place-items-center rounded-xl ${
          selected ? "bg-brand-600 text-white" : "bg-brand-50 text-brand-600"
        }`}
      >
        <Icon name={icon} size={17} />
      </span>
      <span className="block text-[0.875rem] font-semibold text-slate-900">{title}</span>
      <span className="mt-1.5 block t-body">{description}</span>
      {tags && tags.length > 0 && (
        <span className="mt-2.5 flex flex-wrap gap-1.5">
          {tags.map((tag) => (
            <Badge key={tag}>{tag}</Badge>
          ))}
        </span>
      )}
      {hint && (
        <span className="mt-2.5 block">
          <Badge tone="brand">{hint}</Badge>
        </span>
      )}
    </button>
  );
}

/**
 * One line in a "needs attention" list: an icon tile carrying the severity, a
 * name, and the sentence that says what to do about it.
 *
 * The tile is the only place colour appears. A whole row tinted rose reads as
 * an error the product has made; a rose tile next to a name reads as a fact
 * about that student, which is what it is.
 */
export function FlagRow({
  tone = "warning",
  glyph,
  name,
  meta,
  detail,
  action,
}: {
  tone?: "danger" | "warning" | "brand" | "success";
  glyph: ReactNode;
  name: ReactNode;
  meta?: ReactNode;
  detail: ReactNode;
  action?: ReactNode;
}) {
  const tones = {
    danger: "bg-danger-50 text-danger-600",
    warning: "bg-warning-50 text-warning-600",
    brand: "bg-brand-50 text-brand-600",
    success: "bg-success-50 text-success-600",
  } as const;
  return (
    <div className="flex items-start gap-3 border-b border-slate-100 px-[1.125rem] py-3 last:border-b-0">
      <span
        className={`grid h-[1.875rem] w-[1.875rem] shrink-0 place-items-center rounded-lg text-[0.8125rem] ${tones[tone]}`}
      >
        {glyph}
      </span>
      <div className="min-w-0 flex-1">
        <span className="text-[0.8125rem] font-semibold text-slate-900">{name}</span>
        {meta && <span className="ml-1.5 t-faint">· {meta}</span>}
        <p className="t-caption">{detail}</p>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

/** A table that fills a flush card. Horizontal scroll is on the wrapper so a
 *  narrow screen scrolls the data rather than squashing it. */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="scrollbar-thin overflow-x-auto">
      <table className="tbl">{children}</table>
    </div>
  );
}
