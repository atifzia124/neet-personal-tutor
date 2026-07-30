"use client";

// Thin fetch wrapper with access-token handling and transparent refresh.
// Tokens are kept in memory + localStorage (client-only; no SSR access).

const ACCESS_KEY = "aarambh_access";
const REFRESH_KEY = "aarambh_refresh";

export function getAccess(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACCESS_KEY);
}
export function getRefresh(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(REFRESH_KEY);
}
export function setTokens(access: string, refresh: string) {
  localStorage.setItem(ACCESS_KEY, access);
  localStorage.setItem(REFRESH_KEY, refresh);
}
export function clearTokens() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(message: string, code: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function raw(path: string, options: RequestInit, retry = true): Promise<Response> {
  const access = getAccess();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };
  // A FormData body must set its own Content-Type, because only the browser
  // knows the multipart boundary it generated. Forcing application/json here
  // makes every file upload fail with an unparseable-body error that looks
  // like a server bug.
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = headers["Content-Type"] ?? "application/json";
  }
  if (access) headers["Authorization"] = `Bearer ${access}`;

  const res = await fetch(`/api/v1${path}`, { ...options, headers });

  if (res.status === 401 && retry && getRefresh()) {
    const refreshed = await tryRefresh();
    if (refreshed) return raw(path, options, false);
  }
  return res;
}

async function tryRefresh(): Promise<boolean> {
  const refresh = getRefresh();
  if (!refresh) return false;
  const res = await fetch(`/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!res.ok) {
    clearTokens();
    return false;
  }
  const data = await res.json();
  setTokens(data.access_token, data.refresh_token);
  return true;
}

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await raw(path, options);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const err = data?.error;
    throw new ApiError(
      err?.message || "Request failed",
      err?.code || "error",
      res.status
    );
  }
  return data as T;
}

export const apiGet = <T = any>(p: string) => api<T>(p);
export const apiPost = <T = any>(p: string, body?: any) =>
  api<T>(p, { method: "POST", body: body ? JSON.stringify(body) : undefined });
export const apiPut = <T = any>(p: string, body?: any) =>
  api<T>(p, { method: "PUT", body: body ? JSON.stringify(body) : undefined });
