"use client";

/**
 * Institute settings — name, logo, colour, and the staff list.
 *
 * Seats and the contract date are shown here and **not editable**, on purpose.
 * They are what the institute is billed on, and a customer editing their own
 * seat count is not a settings screen — it is an invoice dispute waiting to
 * happen. Showing them read-only is honest; hiding them would make the renewal
 * conversation a surprise.
 */

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Callout, Icon, PageHeader, Section, Spinner, Stat } from "@/components/ui";

export default function SettingsPage() {
  return (
    <Shell requireRole="teacher">
      <Settings />
    </Shell>
  );
}

type Org = {
  id: string;
  name: string;
  slug: string;
  logo_url: string | null;
  primary_colour: string | null;
  seats: number | null;
  seats_used: number;
  contract_ends_on: string | null;
  teacher_name: string;
  is_owner: boolean;
};

type Teacher = {
  id: string;
  full_name: string;
  email: string;
  is_owner: boolean;
  is_faculty: boolean;
};

function Settings() {
  const qc = useQueryClient();
  const org = useQuery({ queryKey: ["institute"], queryFn: () => apiGet<Org>("/institute/me") });
  const staff = useQuery({
    queryKey: ["institute-teachers"],
    queryFn: () => apiGet<Teacher[]>("/institute/teachers"),
  });

  const [name, setName] = useState("");
  const [logo, setLogo] = useState("");
  const [colour, setColour] = useState("#4f46e5");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!org.data) return;
    setName(org.data.name);
    setLogo(org.data.logo_url ?? "");
    setColour(org.data.primary_colour ?? "#4f46e5");
  }, [org.data]);

  if (org.isLoading) return <Spinner label="Loading settings…" />;
  const o = org.data;
  if (!o) return null;

  async function save() {
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await api("/institute/me", {
        method: "PATCH",
        body: JSON.stringify({
          name,
          logo_url: logo || null,
          primary_colour: colour,
        }),
      });
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["institute"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save those settings.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="animate-fade-up space-y-6">
      <PageHeader eyebrow="Manage" title="Settings" subtitle={o.slug} />

      {error && <Callout tone="danger">{error}</Callout>}
      {saved && <Callout tone="success">Saved.</Callout>}

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat
          label="Seats"
          value={o.seats != null ? `${o.seats_used} / ${o.seats}` : String(o.seats_used)}
          sub="a student in two batches counts once"
        />
        <Stat label="Teachers" value={String(staff.data?.length ?? "—")} />
        <Stat label="Renews" value={o.contract_ends_on ?? "—"} />
      </div>

      <Section
        title="Your institute"
        description={
          o.is_owner
            ? "This is what students and parents see on their screens."
            : "Only an owner can change these."
        }
      >
        <div className="space-y-3">
          <div>
            <label className="label">Name</label>
            <input
              className="input"
              value={name}
              disabled={!o.is_owner}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label className="label">Logo URL</label>
            <input
              className="input"
              placeholder="https://…"
              value={logo}
              disabled={!o.is_owner}
              onChange={(e) => setLogo(e.target.value)}
            />
            <p className="mt-1 t-caption">
              Must start with http:// or https://. A link is refused otherwise — a
              <code className="mx-1">javascript:</code> URL rendered as a logo on every page
              would run on every student&rsquo;s screen.
            </p>
          </div>
          <div>
            <label className="label">Brand colour</label>
            <div className="flex items-center gap-3">
              <input
                type="color"
                className="h-9 w-14 cursor-pointer rounded-lg border border-slate-200"
                value={colour}
                disabled={!o.is_owner}
                onChange={(e) => setColour(e.target.value)}
              />
              <span className="font-mono text-sm text-slate-500">{colour}</span>
            </div>
          </div>
          {o.is_owner && (
            <button className="btn-primary text-sm" disabled={busy} onClick={save}>
              {busy ? "Saving…" : "Save"}
            </button>
          )}
        </div>
      </Section>

      <Section
        title="Billing"
        description="Read-only. Seats and the renewal date are what you are billed on — talk to us to change them."
      >
        <div className="space-y-1 text-sm text-slate-600">
          <div>
            <b>{o.seats_used}</b> of {o.seats ?? "unlimited"} seats in use
            {o.seats != null && o.seats_used > o.seats && (
              <Badge tone="amber" className="ml-2">
                over
              </Badge>
            )}
          </div>
          {o.contract_ends_on && <div>Renews {o.contract_ends_on}</div>}
        </div>
      </Section>

      <StaffPanel isOwner={o.is_owner} />
      <FeesPanel />
      <NoticesPanel />
    </div>
  );
}

function StaffPanel({ isOwner }: { isOwner: boolean }) {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [password, setPassword] = useState("");

  const staff = useQuery({
    queryKey: ["institute-teachers"],
    queryFn: () => apiGet<Teacher[]>("/institute/teachers"),
  });

  async function invite() {
    setBusy(true);
    setError("");
    try {
      const res = await apiPost<{ password: string | null }>("/institute/teachers", {
        email,
        full_name: fullName,
        is_faculty: true,
      });
      // Shown once and never recoverable, the same as a student's. So it is
      // put in front of the person who has to pass it on, not emailed into a
      // spam folder.
      if (res.password) setPassword(res.password);
      setEmail("");
      setFullName("");
      setAdding(false);
      qc.invalidateQueries({ queryKey: ["institute-teachers"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add that teacher.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      title="Teachers"
      description="Faculty can set tests and publish material. Owners can also add and remove staff."
      action={
        isOwner && !adding ? (
          <button className="btn-ghost text-sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={15} />
            Add a teacher
          </button>
        ) : null
      }
      variant={staff.data?.length ? "flush" : undefined}
    >
      {error && <Callout tone="danger">{error}</Callout>}
      {password && (
        <Callout tone="warning">
          <b>Password: {password}</b> — shown once and not recoverable. Pass it on now.
        </Callout>
      )}

      {adding && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/60 p-3">
          <input
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm"
            placeholder="Full name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
          <input
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm"
            placeholder="email@institute.in"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <button
            className="btn-primary text-sm"
            disabled={busy || !email.includes("@") || fullName.length < 2}
            onClick={invite}
          >
            Add
          </button>
          <button className="btn-ghost text-sm" onClick={() => setAdding(false)}>
            Cancel
          </button>
        </div>
      )}

      {staff.isLoading ? (
        <Spinner />
      ) : (
        <div>
          {(staff.data ?? []).map((t) => (
            <div key={t.id} className="row">
              <div className="min-w-0">
                <span className="block truncate text-sm font-medium text-slate-900">
                  {t.full_name}
                </span>
                <span className="block t-caption">{t.email}</span>
              </div>
              <div className="flex shrink-0 gap-1.5">
                {t.is_owner && <Badge tone="brand">owner</Badge>}
                {t.is_faculty && <Badge>faculty</Badge>}
              </div>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

/* ------------------------------ fees & notices --------------------------- */

type Fee = {
  id: string;
  student_id: string;
  student_name: string | null;
  title: string;
  amount: number;
  due_on: string;
  status: "due" | "paid" | "waived";
  days_overdue: number;
};

type NoticeRow = {
  id: string;
  title: string;
  body: string;
  audience: string;
  is_pinned: boolean;
  created_at: string;
};

const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;

/**
 * The institute's own ledger.
 *
 * **This does not take payment**, and the copy says so out loud rather than
 * leaving a teacher to discover it. It exists so a parent can see what is
 * outstanding without phoning the front desk — which is the whole problem worth
 * solving, and the one an institute already has a payment method for.
 */
function FeesPanel() {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const fees = useQuery({ queryKey: ["institute-fees"], queryFn: () => apiGet<Fee[]>("/institute/fees") });

  async function mark(id: string, status: "paid" | "due") {
    setError("");
    try {
      await api(`/institute/fees/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      qc.invalidateQueries({ queryKey: ["institute-fees"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update that fee.");
    }
  }

  const rows = fees.data ?? [];
  const outstanding = rows.filter((f) => f.status === "due").reduce((n, f) => n + f.amount, 0);

  return (
    <Section
      title="Fees"
      description="A ledger for families to read. Nothing here collects money — mark an instalment paid once you have been."
      action={
        !adding ? (
          <button className="btn-ghost text-sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={15} />
            Raise a fee
          </button>
        ) : null
      }
      variant={rows.length ? "flush" : undefined}
    >
      {error && <Callout tone="danger">{error}</Callout>}
      {adding && (
        <RaiseFee
          onDone={() => {
            setAdding(false);
            qc.invalidateQueries({ queryKey: ["institute-fees"] });
          }}
          onCancel={() => setAdding(false)}
          busy={busy}
          setBusy={setBusy}
        />
      )}

      {fees.isLoading ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-500">
          Nothing raised yet. Parents see this on their Fees screen the moment you add one.
        </p>
      ) : (
        <>
          <div className="border-b border-slate-100 px-4 py-2 text-sm text-slate-600">
            {rupees(outstanding)} outstanding across {rows.filter((f) => f.status === "due").length}{" "}
            instalments
          </div>
          <div>
            {rows.map((f) => (
              <div key={f.id} className="row">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-900">
                      {f.student_name ?? "—"}
                    </span>
                    <span className="t-caption">{f.title}</span>
                    {f.status === "paid" && <Badge tone="green">paid</Badge>}
                    {f.days_overdue > 0 && <Badge tone="red">{f.days_overdue}d overdue</Badge>}
                  </div>
                  <div className="t-caption">due {f.due_on}</div>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-sm tabular-nums text-slate-700">{rupees(f.amount)}</span>
                  <button
                    className="link-action text-xs"
                    onClick={() => mark(f.id, f.status === "paid" ? "due" : "paid")}
                  >
                    {f.status === "paid" ? "Undo" : "Mark paid"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </Section>
  );
}

function RaiseFee({
  onDone,
  onCancel,
  busy,
  setBusy,
}: {
  onDone: () => void;
  onCancel: () => void;
  busy: boolean;
  setBusy: (v: boolean) => void;
}) {
  const [batchId, setBatchId] = useState("");
  const [studentId, setStudentId] = useState("");
  const [title, setTitle] = useState("Term fee");
  const [amount, setAmount] = useState(0);
  const [dueOn, setDueOn] = useState("");
  const [error, setError] = useState("");

  const batches = useQuery({
    queryKey: ["institute-batches"],
    queryFn: () => apiGet<{ id: string; name: string }[]>("/institute/batches"),
  });
  const roster = useQuery({
    queryKey: ["roster", batchId],
    queryFn: () =>
      apiGet<{ student_id: string; full_name: string }[]>(
        `/institute/batches/${batchId}/roster`,
      ),
    enabled: !!batchId,
  });

  async function save() {
    setBusy(true);
    setError("");
    try {
      await apiPost("/institute/fees", {
        student_id: studentId,
        batch_id: batchId || null,
        title,
        amount,
        due_on: dueOn,
      });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not raise that fee.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mb-3 space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label">Batch</label>
          <select className="input" value={batchId} onChange={(e) => setBatchId(e.target.value)}>
            <option value="">Pick a batch</option>
            {(batches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label">Student</label>
          <select
            className="input"
            value={studentId}
            disabled={!batchId}
            onChange={(e) => setStudentId(e.target.value)}
          >
            <option value="">Pick a student</option>
            {(roster.data ?? []).map((s) => (
              <option key={s.student_id} value={s.student_id}>
                {s.full_name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label">What for</label>
          <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div>
          <label className="label">Amount (₹)</label>
          <input
            type="number"
            className="input"
            value={amount || ""}
            onChange={(e) => setAmount(Number(e.target.value))}
          />
          {/* Whole rupees only — a fraction of a rupee would eventually show a
              parent ₹24,999.999999. */}
        </div>
        <div>
          <label className="label">Due on</label>
          <input
            type="date"
            className="input"
            value={dueOn}
            onChange={(e) => setDueOn(e.target.value)}
          />
        </div>
      </div>
      <div className="flex gap-2">
        <button
          className="btn-primary text-sm"
          disabled={busy || !studentId || !dueOn || amount < 1 || title.length < 2}
          onClick={save}
        >
          Raise it
        </button>
        <button className="btn-ghost text-sm" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

/** Announcements. `audience` is the field that matters — see the router. */
function NoticesPanel() {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [audience, setAudience] = useState("everyone");
  const [pinned, setPinned] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const notices = useQuery({
    queryKey: ["institute-notices"],
    queryFn: () => apiGet<NoticeRow[]>("/institute/notices"),
  });

  async function post() {
    setBusy(true);
    setError("");
    try {
      await apiPost("/institute/notices", { title, body, audience, is_pinned: pinned });
      setTitle("");
      setBody("");
      setAdding(false);
      qc.invalidateQueries({ queryKey: ["institute-notices"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not post that notice.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    await api(`/institute/notices/${id}`, { method: "DELETE" });
    qc.invalidateQueries({ queryKey: ["institute-notices"] });
  }

  return (
    <Section
      title="Notices"
      description="Announcements for families. Choose who sees it — a fee reminder aimed at a student adds pressure and changes nothing."
      action={
        !adding ? (
          <button className="btn-ghost text-sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={15} />
            Post a notice
          </button>
        ) : null
      }
      variant={notices.data?.length ? "flush" : undefined}
    >
      {error && <Callout tone="danger">{error}</Callout>}

      {adding && (
        <div className="mb-3 space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
          <input
            className="input"
            placeholder="Diwali holiday"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <textarea
            className="input"
            rows={4}
            placeholder="The centre will be closed from…"
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
          <div className="flex flex-wrap items-center gap-3">
            <select
              className="input max-w-[12rem]"
              value={audience}
              onChange={(e) => setAudience(e.target.value)}
            >
              <option value="everyone">Everyone</option>
              <option value="parents">Parents only</option>
              <option value="students">Students only</option>
            </select>
            <label className="flex items-center gap-2 text-sm text-slate-600">
              <input
                type="checkbox"
                checked={pinned}
                onChange={(e) => setPinned(e.target.checked)}
              />
              Pin to the top
            </label>
            <button
              className="btn-primary ml-auto text-sm"
              disabled={busy || title.length < 2 || body.length < 2}
              onClick={post}
            >
              Post
            </button>
            <button className="btn-ghost text-sm" onClick={() => setAdding(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {notices.isLoading ? (
        <Spinner />
      ) : notices.data?.length ? (
        <div>
          {notices.data.map((n) => (
            <div key={n.id} className="row">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="truncate text-sm font-medium text-slate-900">{n.title}</span>
                  <Badge>{n.audience}</Badge>
                  {n.is_pinned && <Badge tone="amber">pinned</Badge>}
                </div>
                <p className="line-clamp-2 t-caption">{n.body}</p>
              </div>
              <button className="link-action shrink-0 text-xs" onClick={() => remove(n.id)}>
                Take down
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-500">Nothing posted yet.</p>
      )}
    </Section>
  );
}
