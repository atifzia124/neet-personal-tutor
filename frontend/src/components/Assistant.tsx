"use client";

/**
 * Ask Aarambh — the assistant that sits on every screen.
 *
 * Three decisions in here are worth arguing about.
 *
 * **It knows what screen you are on.** A generic chat bubble makes you describe
 * your situation before it can help. This one opens already holding the context
 * and offers questions that belong to the page — so most of the time nobody
 * types anything at all.
 *
 * **It is switched off during a live exam.** Open a paper and the panel shows a
 * lock instead of an input. This is the only place in the product where the
 * answer is "no", and it says why rather than quietly hiding the button: an
 * assistant inside a scored paper would make every score the institute holds
 * meaningless, the student's own included. A student who sees the reason
 * understands the product is protecting the value of their own rank.
 *
 * **It only claims to answer what it can actually answer.** For a student it is
 * wired to the real tutor — grounded in NCERT, cited, and refusing to invent.
 * For a teacher or a parent there is no grounded corpus behind their questions,
 * so instead of a text box that would quietly hallucinate about their batch,
 * they get the page explained and pointed at the screen that holds the answer.
 * Fabricating "Genetics is weak because…" for a teacher who will repeat it to a
 * class is a worse failure than not offering the sentence.
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { apiPost, ApiError } from "@/lib/api";
import { Icon } from "./ui";

type Msg = { role: string; content: string; citations?: unknown[] | null };

/** Where the student is, in words the tutor and the student both use. */
function contextFor(pathname: string): { label: string; prompts: string[] } {
  const at = (p: string) => pathname === p || pathname.startsWith(`${p}/`);

  if (at("/practice"))
    return {
      label: "Practice",
      prompts: [
        "I keep getting this wrong — explain it properly",
        "What's the trick to eliminating options here?",
        "Give me a memory hook for this topic",
      ],
    };
  if (at("/read"))
    return {
      label: "the NCERT text",
      prompts: [
        "Explain this section in simpler words",
        "What is NEET most likely to ask from this chapter?",
        "Which lines here are worth memorising word for word?",
      ],
    };
  if (at("/revision"))
    return {
      label: "Revision",
      prompts: [
        "Why do I keep forgetting this one?",
        "Turn this into something easier to remember",
        "Test me on this properly",
      ],
    };
  if (at("/exams") || at("/mocks"))
    return {
      label: "Exams",
      prompts: [
        "Which paper should I take next?",
        "How do I stop running out of time?",
        "Is negative marking worth the risk on a 50/50?",
      ],
    };
  if (at("/progress") || at("/analytics"))
    return {
      label: "your progress",
      prompts: [
        "What should I fix first?",
        "Why is my accuracy dropping?",
        "What does 'marks at risk' actually mean?",
      ],
    };
  if (at("/material"))
    return {
      label: "Study material",
      prompts: [
        "Summarise this chapter for me",
        "What's the fastest way to revise this?",
        "Which chapters here carry the most marks?",
      ],
    };
  if (at("/planner"))
    return {
      label: "your study plan",
      prompts: [
        "Is this plan realistic for me?",
        "I fell behind this week — what do I drop?",
        "How much should I revise versus learn new?",
      ],
    };
  return {
    label: "Aarambh",
    prompts: [
      "What should I do today?",
      "Explain a concept I'm stuck on",
      "How do I use this app well?",
    ],
  };
}

/**
 * The non-student panels. No model behind them, so no text box — each entry is
 * a real explanation plus the screen that holds the real numbers.
 */
type Guide = { q: string; a: string; href?: string; cta?: string };

function guideFor(role: string, pathname: string): { label: string; entries: Guide[] } {
  if (role === "parent")
    return {
      label: "your child's week",
      entries: [
        {
          q: "What does a band like 610–670 actually mean?",
          a: "It is a range, not a prediction. NEET 2027 is expected to run across roughly twenty computer-based shifts and be normalised into percentiles, so a single predicted number is not knowable — anyone quoting one is guessing. The band narrows as your child sits more papers.",
        },
        {
          q: "Should I be worried about a bad week?",
          a: "One week is noise. What matters is whether the pattern holds for three or four weeks — consistency of practice predicts far more than any single score, which is why the weekly note leads with days practised rather than marks.",
        },
        {
          q: "What should I ask about, without adding pressure?",
          a: "Ask about the topics listed under things to ask about, not the score. A student told 'you got 421' can only respond with pressure; a student asked 'was Genetics hard this week?' can respond with information.",
        },
      ],
    };

  const at = (p: string) => pathname === p || pathname.startsWith(`${p}/`);
  const teacher: Guide[] = [
    {
      q: "How do I get my students on?",
      a: "Open a batch, go to Students, download the template, fill in name and email, and upload it. Passwords are generated and shown once — download the sheet immediately, because they cannot be recovered. Re-uploading the same file is safe: nobody is duplicated and no password is reset.",
    },
    {
      q: "Can I use my own question paper?",
      a: "Yes. Material accepts your files, and a scheduled test can be drawn from the bank by blueprint. Anything you tag to a chapter is what the analytics can group by later — an untagged question can be scored but never diagnosed.",
    },
    {
      q: "Why is a ranking or an accuracy figure missing?",
      a: "It is withheld rather than shown thin. Rankings need at least five students in the batch and a per-student accuracy needs ten attempts. A number computed from three answers reads as fact and is not one.",
    },
    {
      q: "What does 'marks at risk' mean?",
      a: "Accuracy alone ranks a 4-mark chapter beside a 20-mark one. Marks at risk weights each weak chapter by what it is actually worth in the paper, so the list is ordered by what fixing it would earn.",
    },
  ];
  if (at("/institute"))
    return { label: "the institute console", entries: teacher };
  return { label: "Aarambh", entries: teacher };
}

export function Assistant({ role, locked }: { role: string; locked?: boolean }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [convoId, setConvoId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState<number | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const ctx = contextFor(pathname);
  const guide = guideFor(role, pathname);

  // Closing on the way into an exam, rather than leaving a panel floating over
  // a paper that is already being timed.
  useEffect(() => {
    if (locked) setOpen(false);
  }, [locked]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  async function send(text: string) {
    const content = text.trim();
    if (!content || busy) return;
    setDraft("");
    setError("");
    setBusy(true);
    setMessages((m) => [...m, { role: "student", content }]);
    try {
      let id = convoId;
      if (!id) {
        const c = await apiPost<{ id: string }>("/tutor/conversations", {});
        id = c.id;
        setConvoId(id);
      }
      const reply = await apiPost<Msg[]>(`/tutor/conversations/${id}/messages`, { content });
      // The API returns both messages; the student's is already on screen.
      const tutor = reply.filter((m) => m.role !== "student");
      setMessages((m) => [...m, ...tutor]);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "The tutor could not be reached just now.",
      );
    } finally {
      setBusy(false);
    }
  }

  const isStudent = role === "student";

  return (
    <>
      {/* ------------------------------------------------------- the button */}
      <button
        onClick={() => setOpen((v) => !v)}
        aria-label={open ? "Close assistant" : "Ask Aarambh"}
        aria-expanded={open}
        className={`fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full px-4 py-3 text-sm font-medium shadow-e3 transition ${
          locked
            ? "bg-slate-200 text-slate-500"
            : "bg-slate-900 text-white hover:bg-slate-800"
        }`}
      >
        <Icon name={open ? "close" : locked ? "alert" : "chat"} size={17} />
        <span className="hidden sm:inline">{open ? "Close" : "Ask Aarambh"}</span>
      </button>

      {/* -------------------------------------------------------- the panel */}
      {open && (
        <div className="animate-fade-up fixed bottom-20 right-4 z-40 flex max-h-[70vh] w-[min(24rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-e3">
          <div className="flex items-start justify-between gap-2 border-b border-slate-100 px-4 py-3">
            <div className="min-w-0">
              <div className="text-sm font-semibold text-slate-900">
                {isStudent ? "Aarambh Tutor" : role === "parent" ? "Parent assistant" : "Teaching assistant"}
              </div>
              <div className="truncate t-caption">
                Looking at: {isStudent ? ctx.label : guide.label}
              </div>
            </div>
            <button
              onClick={() => setOpen(false)}
              aria-label="Close"
              className="shrink-0 rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
            >
              <Icon name="close" size={16} />
            </button>
          </div>

          {/* ------------------------------------------------------ locked */}
          {locked ? (
            <div className="px-4 py-5">
              <div className="mb-2 inline-flex items-center gap-1.5 text-sm font-medium text-slate-900">
                <Icon name="alert" size={15} />
                Switched off during an exam
              </div>
              <p className="text-sm leading-relaxed text-slate-600">
                An assistant inside a scored paper would make every score your institute holds
                meaningless — including yours. It comes back the moment you submit, and the
                report will tell you exactly which questions to bring here.
              </p>
            </div>
          ) : isStudent ? (
            <>
              <div className="scrollbar-thin flex-1 space-y-3 overflow-y-auto px-4 py-3">
                {messages.length === 0 && (
                  <>
                    <p className="text-sm leading-relaxed text-slate-600">
                      Ask anything from your syllabus. Every answer is composed from your NCERT
                      text and cited back to it — if nothing grounds the question, it says so
                      rather than inventing an answer.
                    </p>
                    <div className="space-y-1.5 pt-1">
                      {ctx.prompts.map((p) => (
                        <button
                          key={p}
                          onClick={() => send(p)}
                          className="block w-full rounded-xl border border-slate-200 px-3 py-2 text-left text-sm text-slate-700 transition hover:border-brand-300 hover:bg-brand-50/40"
                        >
                          {p}
                        </button>
                      ))}
                    </div>
                  </>
                )}

                {messages.map((m, i) => (
                  <div
                    key={i}
                    className={
                      m.role === "student"
                        ? "ml-6 rounded-2xl rounded-br-sm bg-slate-900 px-3 py-2 text-sm text-white"
                        : "mr-4 rounded-2xl rounded-bl-sm bg-slate-50 px-3 py-2 text-sm leading-relaxed text-slate-800"
                    }
                  >
                    <div className="whitespace-pre-wrap">{m.content}</div>
                    {Array.isArray(m.citations) && m.citations.length > 0 && (
                      <div className="mt-1.5 t-caption">
                        From your NCERT text · {m.citations.length} reference
                        {m.citations.length === 1 ? "" : "s"}
                      </div>
                    )}
                  </div>
                ))}

                {busy && (
                  <div className="mr-4 rounded-2xl rounded-bl-sm bg-slate-50 px-3 py-2 text-sm text-slate-400">
                    Thinking…
                  </div>
                )}
                {error && <p className="text-xs text-danger-600">{error}</p>}
                <div ref={endRef} />
              </div>

              <div className="border-t border-slate-100 p-2">
                <div className="flex items-end gap-2">
                  <textarea
                    rows={1}
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        send(draft);
                      }
                    }}
                    placeholder="Ask about anything on this screen…"
                    className="max-h-28 flex-1 resize-none rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand-400"
                  />
                  <button
                    className="btn-primary shrink-0 px-3 py-2 text-sm"
                    disabled={busy || !draft.trim()}
                    onClick={() => send(draft)}
                  >
                    <Icon name="arrowRight" size={15} />
                  </button>
                </div>
                <div className="px-1 pt-1 t-caption">
                  <Link href="/tutor" className="link-action">
                    Open the full tutor
                  </Link>
                </div>
              </div>
            </>
          ) : (
            /* ------------------------------------------- teacher / parent */
            <div className="scrollbar-thin flex-1 space-y-1.5 overflow-y-auto px-4 py-3">
              <p className="pb-1 text-sm leading-relaxed text-slate-600">
                Answers about this screen and how to read it. It will not guess at your
                {role === "parent" ? " child's" : " students'"} numbers — those live on the page
                itself, where they can be checked.
              </p>
              {guide.entries.map((g, i) => (
                <div key={g.q} className="rounded-xl border border-slate-200">
                  <button
                    onClick={() => setExpanded(expanded === i ? null : i)}
                    className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-slate-800"
                  >
                    <span className="flex-1">{g.q}</span>
                    <Icon name={expanded === i ? "chevronDown" : "chevronRight"} size={15} />
                  </button>
                  {expanded === i && (
                    <div className="px-3 pb-3 text-sm leading-relaxed text-slate-600">
                      {g.a}
                      {g.href && (
                        <div className="pt-2">
                          <Link href={g.href} className="link-action text-xs">
                            {g.cta ?? "Open"}
                          </Link>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </>
  );
}
