"use client";

/**
 * One flag: is a scored paper running right now?
 *
 * It cannot be inferred from the URL. The exam runner renders *inside* the
 * `/exams` route rather than navigating to one of its own, so the path is the
 * same whether the student is browsing the lobby or forty minutes into a
 * ninety-minute paper. A path check would therefore either lock the lobby (and
 * annoy everyone) or leave the assistant open during the paper (and quietly
 * destroy the meaning of every score the institute holds).
 *
 * So the runner declares it. `useExamLock(true)` on mount, released on unmount
 * — including the unmount that happens when the student submits, or refreshes,
 * or the tab is closed and reopened.
 */

import { createContext, useContext, useEffect, useState } from "react";

const Ctx = createContext<{ locked: boolean; setLocked: (v: boolean) => void }>({
  locked: false,
  setLocked: () => {},
});

export function ExamLockProvider({ children }: { children: React.ReactNode }) {
  const [locked, setLocked] = useState(false);
  return <Ctx.Provider value={{ locked, setLocked }}>{children}</Ctx.Provider>;
}

/** Read the flag. For the shell. */
export function useExamLocked(): boolean {
  return useContext(Ctx).locked;
}

/** Declare the flag for as long as this component is mounted. For the runner. */
export function useExamLock(active: boolean): void {
  const { setLocked } = useContext(Ctx);
  useEffect(() => {
    setLocked(active);
    return () => setLocked(false);
  }, [active, setLocked]);
}
