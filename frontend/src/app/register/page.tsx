"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/components/Shell";
import { AuthLayout } from "@/components/AuthLayout";

export default function RegisterPage() {
  const { registerStudent, registerParent } = useAuth();
  const router = useRouter();
  const [role, setRole] = useState<"student" | "parent">("student");
  const [form, setForm] = useState<any>({
    email: "", password: "", full_name: "", is_dropper: false, student_email: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function set(k: string, v: any) {
    setForm((f: any) => ({ ...f, [k]: v }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (role === "student") {
        const body: any = {
          email: form.email, password: form.password, full_name: form.full_name,
          is_dropper: form.is_dropper,
        };
        if (form.grade) body.grade = Number(form.grade);
        const user = await registerStudent(body);
        router.push(user.onboarding_completed === false ? "/onboarding" : "/dashboard");
      } else {
        const body: any = {
          email: form.email, password: form.password, full_name: form.full_name,
        };
        if (form.student_email) body.student_email = form.student_email;
        const user = await registerParent(body);
        router.push(homeFor(user.role));
      }
    } catch (err: any) {
      setError(err.message || "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout title="Create your account" subtitle="Start your personalized NEET journey.">
      <div className="mb-4 grid grid-cols-2 gap-2">
        {(["student", "parent"] as const).map((r) => (
          <button key={r} type="button" onClick={() => setRole(r)}
            className={`rounded-lg border px-3 py-2 text-sm font-medium capitalize ${
              role === r ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-200"
            }`}>
            {r}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="space-y-3">
        <div>
          <label className="label">Full name</label>
          <input className="input" value={form.full_name} required
            onChange={(e) => set("full_name", e.target.value)} />
        </div>
        <div>
          <label className="label">Email</label>
          <input className="input" type="email" value={form.email} required
            onChange={(e) => set("email", e.target.value)} />
        </div>
        <div>
          <label className="label">Password (min 8 chars)</label>
          <input className="input" type="password" value={form.password} required minLength={8}
            onChange={(e) => set("password", e.target.value)} />
        </div>
        {role === "student" ? (
          <div className="flex items-center gap-4">
            <div className="flex-1">
              <label className="label">Class</label>
              <select className="input" value={form.grade || ""}
                onChange={(e) => set("grade", e.target.value)}>
                <option value="">—</option>
                <option value="11">Class 11</option>
                <option value="12">Class 12</option>
              </select>
            </div>
            <label className="mt-6 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.is_dropper}
                onChange={(e) => set("is_dropper", e.target.checked)} />
              Dropper
            </label>
          </div>
        ) : (
          <div>
            <label className="label">Link child by email (optional)</label>
            <input className="input" type="email" value={form.student_email}
              onChange={(e) => set("student_email", e.target.value)} />
          </div>
        )}
        {error && <p className="text-sm text-rose-600">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>
          {busy ? "Creating…" : "Create account"}
        </button>
      </form>
      <p className="mt-4 text-center text-sm text-slate-500">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-brand-600">Log in</Link>
      </p>
    </AuthLayout>
  );
}
