"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, ReactNode } from "react";
import { AuthProvider } from "@/lib/auth";
import { ExamLockProvider } from "@/lib/examLock";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } })
  );
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ExamLockProvider>{children}</ExamLockProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
