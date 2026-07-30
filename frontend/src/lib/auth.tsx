"use client";

import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { useRouter } from "next/navigation";
import { apiGet, apiPost, setTokens, clearTokens, getAccess } from "./api";

export type User = {
  id: string;
  email: string;
  role: "student" | "parent" | "admin" | "teacher";
  tier: "free" | "plus" | "pro";
  full_name?: string | null;
  onboarding_completed?: boolean | null;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  registerStudent: (b: any) => Promise<User>;
  registerParent: (b: any) => Promise<User>;
  logout: () => void;
  refreshUser: () => Promise<void>;
};

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  async function loadMe() {
    if (!getAccess()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiGet<User>("/auth/me");
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function afterAuth(): Promise<User> {
    const me = await apiGet<User>("/auth/me");
    setUser(me);
    return me;
  }

  const login = async (email: string, password: string) => {
    const t = await apiPost("/auth/login", { email, password });
    setTokens(t.access_token, t.refresh_token);
    return afterAuth();
  };
  const registerStudent = async (b: any) => {
    const t = await apiPost("/auth/register/student", b);
    if (!t.access_token) {
      throw new Error("Account created — check your email to verify before logging in.");
    }
    setTokens(t.access_token, t.refresh_token);
    return afterAuth();
  };
  const registerParent = async (b: any) => {
    const t = await apiPost("/auth/register/parent", b);
    if (!t.access_token) {
      throw new Error("Account created — check your email to verify before logging in.");
    }
    setTokens(t.access_token, t.refresh_token);
    return afterAuth();
  };
  const logout = () => {
    clearTokens();
    setUser(null);
    router.push("/login");
  };
  const refreshUser = async () => {
    await loadMe();
  };

  return (
    <Ctx.Provider
      value={{ user, loading, login, registerStudent, registerParent, logout, refreshUser }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth must be inside AuthProvider");
  return c;
}
