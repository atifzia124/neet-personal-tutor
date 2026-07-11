"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/components/Shell";
import { Spinner } from "@/components/ui";

export default function Home() {
  const { user, loading } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (user.role === "student" && user.onboarding_completed === false)
      router.replace("/onboarding");
    else router.replace(homeFor(user.role));
  }, [user, loading, router]);
  return (
    <div className="flex min-h-screen items-center justify-center">
      <Spinner label="Starting Aarambh…" />
    </div>
  );
}
