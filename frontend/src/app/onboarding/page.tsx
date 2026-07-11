"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { apiPut } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AuthLayout } from "@/components/AuthLayout";

export default function OnboardingPage() {
  const { refreshUser } = useAuth();
  const router = useRouter();
  const nextYear = new Date();
  nextYear.setMonth(nextYear.getMonth() + 10);
  const [form, setForm] = useState<any>({
    target_score: 320,
    exam_date: nextYear.toISOString().slice(0, 10),
    daily_hours_target: 6,
    preferred_study_time: "evening",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function set(k: string, v: any) {
    setForm((f: any) => ({ ...f, [k]: v }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await apiPut("/students/me/onboarding", {
        target_score: Number(form.target_score),
        exam_date: form.exam_date,
        daily_hours_target: Number(form.daily_hours_target),
        preferred_study_time: form.preferred_study_time,
      });
      await refreshUser();
      router.push("/dashboard");
    } catch (err: any) {
      setError(err.message || "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout title="Let's set your target" subtitle="This shapes your daily plan and score prediction.">
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label">Target Biology score (out of 360)</label>
          <input className="input" type="number" min={0} max={360} value={form.target_score}
            onChange={(e) => set("target_score", e.target.value)} required />
        </div>
        <div>
          <label className="label">Target exam date</label>
          <input className="input" type="date" value={form.exam_date}
            onChange={(e) => set("exam_date", e.target.value)} required />
        </div>
        <div>
          <label className="label">Study hours per day</label>
          <input className="input" type="number" min={1} max={16} step={0.5}
            value={form.daily_hours_target}
            onChange={(e) => set("daily_hours_target", e.target.value)} required />
        </div>
        <div>
          <label className="label">Preferred study time</label>
          <select className="input" value={form.preferred_study_time}
            onChange={(e) => set("preferred_study_time", e.target.value)}>
            <option value="morning">Morning</option>
            <option value="afternoon">Afternoon</option>
            <option value="evening">Evening</option>
            <option value="night">Night</option>
          </select>
        </div>
        {error && <p className="text-sm text-rose-600">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>
          {busy ? "Saving…" : "Start learning"}
        </button>
      </form>
    </AuthLayout>
  );
}
