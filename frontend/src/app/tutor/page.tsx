"use client";

import { useState, useRef, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Badge, Icon, PageHeader, Spinner } from "@/components/ui";

/** Thumbs up/down for tutor-answer feedback — an icon, not an emoji, so it
 *  inherits colour and renders identically on every platform. */
function ThumbIcon({ down = false }: { down?: boolean }) {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={down ? "rotate-180" : ""}
      aria-hidden="true"
    >
      <path d="M7 11v9H4a1 1 0 01-1-1v-7a1 1 0 011-1h3zm0 0l4.2-7.6a1.6 1.6 0 013 .8V9h4.4a1.8 1.8 0 011.76 2.2l-1.4 6.4A2 2 0 0117 19H7" />
    </svg>
  );
}

export default function TutorPage() {
  return (
    <Shell requireRole="student">
      <Tutor />
    </Shell>
  );
}

const SUGGESTIONS = [
  "Explain the fluid mosaic model of the cell membrane",
  "What's the difference between mitosis and meiosis?",
  "How does the small intestine absorb nutrients?",
  "Why are lysosomes called suicide bags?",
];

function Tutor() {
  const qc = useQueryClient();
  const [activeId, setActiveId] = useState<string | null>(null);
  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null);
  const convos = useQuery({ queryKey: ["convos"], queryFn: () => apiGet("/tutor/conversations") });

  async function newChat(prompt?: string) {
    const c = await apiPost("/tutor/conversations", {});
    await qc.invalidateQueries({ queryKey: ["convos"] });
    setActiveId(c.id);
    if (prompt) setPendingPrompt(prompt);
  }

  return (
    <div className="animate-fade-up space-y-5">
      <PageHeader
        eyebrow="Learn"
        title="AI Tutor"
        subtitle="Every answer is composed from your NCERT syllabus and cited back to it. If nothing grounds your question, the tutor says so rather than inventing an answer."
      />
      <div className="grid gap-4 md:grid-cols-[15rem_1fr]">
        <div className="card h-fit">
          <button className="btn-primary mb-3 w-full" onClick={() => newChat()}>
            <Icon name="plus" size={15} />
            New chat
          </button>
          <div className="scrollbar-thin max-h-[50vh] space-y-1 overflow-y-auto">
            {convos.data?.map((c: any) => (
              <button
                key={c.id}
                onClick={() => setActiveId(c.id)}
                className={`block w-full truncate rounded-xl px-3 py-2 text-left text-sm transition ${
                  activeId === c.id
                    ? "bg-brand-50 font-medium text-brand-700"
                    : "text-slate-600 hover:bg-slate-50"
                }`}
              >
                {c.title || "New conversation"}
              </button>
            ))}
            {!convos.data?.length && (
              <p className="px-1 text-xs text-slate-400">No conversations yet.</p>
            )}
          </div>
        </div>

        {activeId ? (
          <Conversation
            id={activeId}
            pendingPrompt={pendingPrompt}
            onPendingConsumed={() => setPendingPrompt(null)}
          />
        ) : (
          <div className="card flex flex-col items-center justify-center py-16 text-center">
            <div className="mb-3 grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-600">
              <Icon name="chat" size={24} />
            </div>
            <p className="t-title">Ask your NEET doubt</p>
            <p className="mt-1.5 max-w-sm t-body">
              Start with one of these, or type anything you&apos;re stuck on.
            </p>
            <div className="mt-5 grid w-full max-w-md gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  onClick={() => newChat(s)}
                  className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-left text-sm text-slate-600 transition hover:border-brand-300 hover:bg-brand-50/50"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Conversation({
  id,
  pendingPrompt,
  onPendingConsumed,
}: {
  id: string;
  pendingPrompt: string | null;
  onPendingConsumed: () => void;
}) {
  const qc = useQueryClient();
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const convo = useQuery({ queryKey: ["convo", id], queryFn: () => apiGet(`/tutor/conversations/${id}`) });

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [convo.data]);

  // auto-send a suggested prompt
  useEffect(() => {
    if (pendingPrompt) {
      onPendingConsumed();
      void sendMessage(pendingPrompt);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingPrompt, id]);

  async function sendMessage(content: string) {
    if (!content.trim()) return;
    setBusy(true);
    setError("");
    try {
      await apiPost(`/tutor/conversations/${id}/messages`, { content });
      setInput("");
      await qc.invalidateQueries({ queryKey: ["convo", id] });
      await qc.invalidateQueries({ queryKey: ["convos"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to send");
    } finally {
      setBusy(false);
    }
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    await sendMessage(input);
  }

  return (
    <div className="card flex h-[75vh] flex-col">
      <div className="scrollbar-thin flex-1 space-y-4 overflow-y-auto pr-1">
        {convo.isLoading ? (
          <Spinner />
        ) : (
          convo.data?.messages?.map((m: any) => (
            <div key={m.id} className={`flex ${m.role === "student" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                  m.role === "student"
                    ? "bg-brand-600 text-white shadow-[0_2px_8px_rgba(26,94,235,0.3)]"
                    : "bg-slate-100 text-slate-800"
                }`}
              >
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.citations?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {m.citations.map((c: any, i: number) => (
                      <Badge key={i} tone="brand">
                        <Icon name="read" size={12} />
                        {c.title}
                      </Badge>
                    ))}
                  </div>
                )}
                {m.role === "tutor" && <MessageFeedback messageId={m.id} />}
              </div>
            </div>
          ))
        )}
        {busy && <Spinner label="Tutor is thinking…" />}
        <div ref={endRef} />
      </div>
      {error && <p className="py-2 text-sm text-rose-600">{error}</p>}
      <form onSubmit={send} className="mt-3 flex gap-2 border-t border-slate-100 pt-3">
        <input
          className="input"
          placeholder="Ask a Biology doubt, e.g. Explain the cell theory"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={busy}
        />
        <button className="btn-primary shrink-0" disabled={busy}>
          Send
        </button>
      </form>
    </div>
  );
}

const REPORT_REASONS = [
  ["incorrect", "Incorrect / not accurate"],
  ["unclear", "Confusing or unclear"],
  ["off_topic", "Off-topic / ungrounded"],
  ["other", "Something else"],
] as const;

function MessageFeedback({ messageId }: { messageId: string }) {
  const [done, setDone] = useState<string | null>(null);
  const [reporting, setReporting] = useState(false);

  async function rate(rating: "up" | "down") {
    try {
      await apiPost("/feedback", { target_type: "tutor_message", target_id: messageId, rating });
      setDone(rating === "up" ? "Thanks!" : "Thanks — noted.");
    } catch {
      setDone("Couldn't save");
    }
  }
  async function report(reason: string) {
    try {
      await apiPost("/feedback", {
        target_type: "tutor_message",
        target_id: messageId,
        rating: "report",
        reason,
      });
      setDone("Reported — we'll review it.");
    } catch {
      setDone("Couldn't save");
    } finally {
      setReporting(false);
    }
  }

  if (done) return <div className="mt-2 text-xs text-slate-400">{done}</div>;

  return (
    <div className="mt-2 flex items-center gap-2 text-xs text-slate-400">
      <button onClick={() => rate("up")} className="rounded p-1 hover:bg-success-50 hover:text-success-600" title="Helpful" aria-label="Helpful">
        <ThumbIcon />
      </button>
      <button onClick={() => rate("down")} className="rounded p-1 hover:bg-danger-50 hover:text-danger-600" title="Not helpful" aria-label="Not helpful">
        <ThumbIcon down />
      </button>
      <button onClick={() => setReporting(!reporting)} className="hover:text-slate-700">
        Report
      </button>
      {reporting && (
        <span className="flex flex-wrap gap-1">
          {REPORT_REASONS.map(([val, label]) => (
            <button
              key={val}
              onClick={() => report(val)}
              className="rounded-lg border border-slate-200 px-1.5 py-0.5 hover:bg-slate-50"
            >
              {label}
            </button>
          ))}
        </span>
      )}
    </div>
  );
}
