"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, api } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Spinner, Badge } from "@/components/ui";

export default function ReaderPage() {
  return (
    <Shell requireRole="student">
      <Reader />
    </Shell>
  );
}

type Block = {
  id: string;
  order_index: number;
  type: "heading" | "paragraph" | "figure";
  level: number | null;
  text: string;
  section_ref: string | null;
  concept_id: string | null;
};
type Ann = {
  id: string;
  kind: "highlight" | "note" | "bookmark";
  color: string | null;
  start_block_id: string | null;
  start_offset: number | null;
  end_offset: number | null;
  quote: string | null;
  note_text: string | null;
};

const THEMES: Record<"light" | "dark", { bg: string; fg: string; muted: string; rule: string }> = {
  light: { bg: "#ffffff", fg: "#1f2937", muted: "#94a3b8", rule: "#eef1f5" },
  dark: { bg: "#17171a", fg: "#d8d8d8", muted: "#7a7a7a", rule: "#2a2a2e" },
};
const HL_COLORS: Record<string, string> = {
  yellow: "#fde68a",
  green: "#bbf7d0",
  pink: "#fbcfe8",
  blue: "#bfdbfe",
};

function Reader() {
  const { chapterId } = useParams() as { chapterId: string };
  const qc = useQueryClient();
  const router = useRouter();

  const content = useQuery({ queryKey: ["reader", chapterId], queryFn: () => apiGet(`/books/chapters/${chapterId}/content`) });
  const annotations = useQuery({ queryKey: ["annots", chapterId], queryFn: () => apiGet(`/books/chapters/${chapterId}/annotations`) });

  const [page, setPage] = useState(0);
  const [pages, setPages] = useState(1);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [font, setFont] = useState(20);
  const [sel, setSel] = useState<{ text: string; blockId: string; start: number; end: number; x: number; y: number } | null>(null);
  const [panel, setPanel] = useState<null | "notes" | "chat">(null);
  const [convoId, setConvoId] = useState<string | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [chromeHidden, setChromeHidden] = useState(false);

  const viewportRef = useRef<HTMLDivElement>(null);
  const flowRef = useRef<HTMLDivElement>(null);
  const [colW, setColW] = useState(0);
  const gap = 48;

  const blocks: Block[] = content.data?.blocks ?? [];
  const chapter = content.data?.chapter;
  const anns: Ann[] = annotations.data ?? [];
  const t = THEMES[theme];

  const hlByBlock = useMemo(() => {
    const m: Record<string, Ann[]> = {};
    anns.filter((a) => a.kind === "highlight" && a.start_block_id).forEach((a) => {
      (m[a.start_block_id!] ||= []).push(a);
    });
    return m;
  }, [anns]);

  // ── Pagination, two-phase so it is correct on the very first render ──
  // Phase 1: track the exact page width (viewport has no padding, so its
  // clientWidth is the real column width). ResizeObserver catches layout shifts.
  // Re-runs when the chapter's blocks arrive (the viewport ref only exists after
  // the loading spinner is replaced), so the width is measured on real content.
  useLayoutEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const apply = () => {
      if (vp.clientWidth) setColW(vp.clientWidth);
    };
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(vp);
    return () => ro.disconnect();
  }, [blocks.length]);

  // Phase 2: once the columns have actually laid out with the new width / font /
  // theme, read the real flowed width to get the page count. Runs after commit
  // (+ a frame) so scrollWidth reflects the applied column-width.
  useLayoutEffect(() => {
    const flow = flowRef.current;
    if (!flow || !colW) return;
    const raf = requestAnimationFrame(() => {
      const total = Math.max(1, Math.round((flow.scrollWidth + gap) / (colW + gap)));
      setPages(total);
      setPage((p) => Math.min(p, total - 1));
    });
    return () => cancelAnimationFrame(raf);
  }, [colW, font, theme, blocks.length]);

  // restore saved position once
  const restored = useRef(false);
  useEffect(() => {
    if (!restored.current && content.data?.progress && pages > 1) {
      restored.current = true;
      const pct = content.data.progress.percent || 0;
      setPage(Math.min(pages - 1, Math.round((pct / 100) * pages)));
    }
  }, [content.data, pages]);

  // save progress on page change
  useEffect(() => {
    if (!blocks.length) return;
    const pct = pages > 1 ? Math.round((page / (pages - 1)) * 100) : 0;
    const idx = Math.round((page / Math.max(1, pages)) * blocks.length);
    const id = setTimeout(() => {
      api(`/books/chapters/${chapterId}/progress`, {
        method: "PUT",
        body: JSON.stringify({ block_index: idx, percent: pct }),
      }).catch(() => {});
    }, 600);
    return () => clearTimeout(id);
  }, [page, pages, blocks.length, chapterId]);

  const go = useCallback((d: number) => setPage((p) => Math.max(0, Math.min(pages - 1, p + d))), [pages]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") go(1);
      if (e.key === "ArrowLeft") go(-1);
      if (e.key === "Escape") setPanel(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  function onSelect() {
    const s = window.getSelection();
    const text = s?.toString().trim() ?? "";
    if (text.length < 2 || text.length > 500 || !s) return setSel(null);
    let node = s.anchorNode as HTMLElement | null;
    while (node && !(node.dataset && node.dataset.blockId)) node = node.parentElement;
    if (!node) return setSel(null);
    const blockId = node.dataset.blockId!;
    const block = blocks.find((b) => b.id === blockId);
    if (!block) return setSel(null);
    const start = block.text.indexOf(text);
    const rect = s.getRangeAt(0).getBoundingClientRect();
    setSel({ text, blockId, start: start < 0 ? 0 : start, end: start < 0 ? text.length : start + text.length, x: rect.left + rect.width / 2, y: rect.top - 10 });
  }

  async function addHighlight(color: string) {
    if (!sel) return;
    await apiPost(`/books/chapters/${chapterId}/annotations`, {
      kind: "highlight", color, start_block_id: sel.blockId, start_offset: sel.start,
      end_block_id: sel.blockId, end_offset: sel.end, quote: sel.text,
    });
    await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
    clearSel();
  }
  async function addNote() {
    if (!sel) return;
    const note = window.prompt("Your note on: " + sel.text.slice(0, 40) + "…");
    if (note) {
      await apiPost(`/books/chapters/${chapterId}/annotations`, {
        kind: "note", start_block_id: sel.blockId, start_offset: sel.start,
        end_block_id: sel.blockId, end_offset: sel.end, quote: sel.text, note_text: note,
      });
      await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
      setPanel("notes");
    }
    clearSel();
  }
  async function bookmarkHere() {
    const firstBlock = blocks[Math.round((page / Math.max(1, pages)) * blocks.length)] ?? blocks[0];
    await apiPost(`/books/chapters/${chapterId}/annotations`, {
      kind: "bookmark", start_block_id: firstBlock?.id, quote: firstBlock?.text.slice(0, 60),
    });
    await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
  }
  async function removeAnn(id: string) {
    await api(`/books/annotations/${id}`, { method: "DELETE" });
    await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
  }
  function clearSel() {
    setSel(null);
    window.getSelection()?.removeAllRanges();
  }

  async function ask(kind: string) {
    if (!sel) return;
    let cid = convoId;
    if (!cid) {
      const c = await apiPost("/tutor/conversations", { title: `Book: ${chapter?.title}` });
      cid = c.id;
      setConvoId(cid);
    }
    const prompts: Record<string, string> = {
      explain: `Explain this from my textbook: "${sel.text}"`,
      why: `Why does this matter for NEET? From my textbook: "${sel.text}"`,
    };
    setPanel("chat");
    setChatBusy(true);
    clearSel();
    try {
      await apiPost(`/tutor/conversations/${cid}/messages`, { content: prompts[kind] });
      await qc.invalidateQueries({ queryKey: ["reader-convo", cid] });
    } finally {
      setChatBusy(false);
    }
  }

  function practice() {
    if (!sel) return;
    const b = blocks.find((x) => x.id === sel.blockId);
    router.push(b?.concept_id ? `/practice?concept=${b.concept_id}` : "/practice");
    clearSel();
  }

  if (content.isLoading) return <Spinner label="Opening book…" />;

  const noteCount = anns.filter((a) => a.kind !== "bookmark").length;
  const iconBtn =
    "grid h-8 w-8 place-items-center rounded-lg border border-slate-200 text-slate-500 transition hover:bg-slate-50 hover:text-slate-700";

  return (
    <div className="animate-fade-up" style={{ userSelect: "text" }}>
      {/* ── Toolbar ── */}
      {!chromeHidden && (
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <Link href="/books" className={iconBtn} title="Back to library" aria-label="Back to library">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M15 18l-6-6 6-6" />
              </svg>
            </Link>
            <h1 className="truncate text-base font-semibold text-slate-900">{chapter?.title}</h1>
          </div>

          <div className="flex items-center gap-2">
            {/* theme toggle */}
            <div className="flex overflow-hidden rounded-lg border border-slate-200 text-xs">
              {(["light", "dark"] as const).map((th) => (
                <button
                  key={th}
                  onClick={() => setTheme(th)}
                  className={`px-3 py-1.5 capitalize transition ${theme === th ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-50"}`}
                >
                  {th}
                </button>
              ))}
            </div>
            {/* font stepper */}
            <div className="flex items-center overflow-hidden rounded-lg border border-slate-200">
              <button className="px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50" onClick={() => setFont((f) => Math.max(16, f - 1))} title="Smaller text">A−</button>
              <span className="h-4 w-px bg-slate-200" />
              <button className="px-2.5 py-1.5 text-[15px] text-slate-600 hover:bg-slate-50" onClick={() => setFont((f) => Math.min(30, f + 1))} title="Larger text">A+</button>
            </div>
            {/* bookmark */}
            <button className={iconBtn} onClick={bookmarkHere} title="Bookmark this page" aria-label="Bookmark this page">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
                <path d="M6 3h12a1 1 0 011 1v17l-7-4-7 4V4a1 1 0 011-1z" />
              </svg>
            </button>
            {/* notes */}
            <button
              onClick={() => setPanel(panel === "notes" ? null : "notes")}
              className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                panel === "notes" ? "border-brand-300 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"
              }`}
            >
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 5h16M4 12h10M4 19h7" />
              </svg>
              Notes{noteCount ? ` · ${noteCount}` : ""}
            </button>
          </div>
        </div>
      )}

      {/* ── Reading surface (full width) ── */}
      <div
        className="relative overflow-hidden rounded-2xl border"
        style={{ background: t.bg, borderColor: t.rule, height: chromeHidden ? "90vh" : "84vh", padding: "30px 46px 40px" }}
      >
        <div
          ref={viewportRef}
          className="h-full overflow-hidden"
          onMouseUp={onSelect}
          onClick={(e) => {
            if ((e.target as HTMLElement).dataset?.reader === "surface") setChromeHidden((h) => !h);
          }}
        >
          <div
            ref={flowRef}
            data-reader="surface"
            style={{
              height: "100%",
              columnWidth: colW ? `${colW}px` : undefined,
              columnGap: `${gap}px`,
              columnFill: "auto",
              transform: `translateX(-${page * (colW + gap)}px)`,
              transition: "transform 0.28s ease",
              color: t.fg,
              fontSize: `${font}px`,
              lineHeight: 1.75,
            }}
          >
            {blocks.map((b) => (
              <BlockView key={b.id} block={b} highlights={hlByBlock[b.id] || []} theme={t} font={font} />
            ))}
          </div>
        </div>

        {/* page-turn zones */}
        <button aria-label="Previous page" onClick={() => go(-1)} disabled={page === 0}
          className="absolute left-0 top-0 h-full w-12 disabled:opacity-0" style={{ cursor: "w-resize" }} />
        <button aria-label="Next page" onClick={() => go(1)} disabled={page >= pages - 1}
          className="absolute right-0 top-0 h-full w-12 disabled:opacity-0" style={{ cursor: "e-resize" }} />

        {/* bottom progress bar */}
        <div className="absolute inset-x-0 bottom-0 flex items-center justify-between px-6 py-2.5 text-xs" style={{ color: t.muted, borderTop: `1px solid ${t.rule}` }}>
          <button onClick={() => go(-1)} disabled={page === 0} className="flex items-center gap-1 disabled:opacity-30">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6" /></svg>
            Prev
          </button>
          <span>page {page + 1} / {pages} · {pages > 1 ? Math.round((page / (pages - 1)) * 100) : 0}%</span>
          <button onClick={() => go(1)} disabled={page >= pages - 1} className="flex items-center gap-1 disabled:opacity-30">
            Next
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M9 6l6 6-6 6" /></svg>
          </button>
        </div>
      </div>

      {/* ── Slide-over drawer (notes or chat) ── */}
      {panel && (
        <div className="fixed inset-0 z-40" onMouseDown={() => setPanel(null)}>
          <div className="absolute inset-0 bg-slate-900/20 backdrop-blur-[1px]" />
          <aside
            className="absolute right-0 top-0 flex h-full w-[360px] max-w-[86vw] flex-col border-l border-slate-200 bg-white shadow-2xl animate-fade-up"
            onMouseDown={(e) => e.stopPropagation()}
          >
            {panel === "chat" ? (
              <ChatPanel convoId={convoId} busy={chatBusy} onClose={() => setPanel(null)} onNotes={() => setPanel("notes")} title={chapter?.title} />
            ) : (
              <NotesPanel anns={anns} onRemove={removeAnn} onClose={() => setPanel(null)} />
            )}
          </aside>
        </div>
      )}

      {/* selection toolbar */}
      {sel && (
        <div
          className="fixed z-50 -translate-x-1/2 -translate-y-full rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg"
          style={{ left: sel.x, top: sel.y }}
        >
          <div className="flex items-center gap-1.5">
            {Object.entries(HL_COLORS).map(([name, hex]) => (
              <button key={name} onClick={() => addHighlight(name)} title={name}
                className="h-5 w-5 rounded-full ring-1 ring-slate-200" style={{ background: hex }} />
            ))}
            <span className="mx-0.5 h-5 w-px bg-slate-200" />
            <PopBtn onClick={addNote}>Note</PopBtn>
            <PopBtn onClick={() => ask("explain")}>Ask</PopBtn>
            <PopBtn onClick={() => ask("why")}>Why NEET</PopBtn>
            <PopBtn onClick={practice}>Practice</PopBtn>
          </div>
        </div>
      )}
    </div>
  );
}

function BlockView({ block, highlights, theme, font }: { block: Block; highlights: Ann[]; theme: any; font: number }) {
  const common = { "data-block-id": block.id } as any;
  if (block.type === "heading") {
    const Tag = (block.level ?? 1) >= 2 ? "h3" : "h2";
    return (
      <Tag
        {...common}
        style={{
          fontSize: block.level && block.level >= 2 ? font + 2 : font + 6,
          fontWeight: 600,
          margin: "1.2em 0 0.5em",
          breakInside: "avoid",
          color: theme.fg,
        }}
      >
        {block.section_ref ? <span style={{ color: theme.muted }}>{block.section_ref} </span> : null}
        {block.text}
      </Tag>
    );
  }
  if (block.type === "figure") {
    return (
      <div {...common} style={{ margin: "1em 0", padding: "10px 14px", border: `1px dashed ${theme.muted}`, borderRadius: 10, fontSize: font - 3, color: theme.muted, breakInside: "avoid" }}>
        🖼 {block.text} — see original page in the textbook
      </div>
    );
  }
  return (
    <p {...common} style={{ margin: "0 0 0.9em", textAlign: "justify" }}>
      {renderHighlighted(block.text, highlights)}
    </p>
  );
}

function renderHighlighted(text: string, highlights: Ann[]) {
  if (!highlights.length) return text;
  const spans = [...highlights]
    .filter((h) => h.start_offset != null && h.end_offset != null)
    .sort((a, b) => (a.start_offset! - b.start_offset!));
  const out: any[] = [];
  let cursor = 0;
  spans.forEach((h, i) => {
    const s = Math.max(cursor, h.start_offset!);
    const e = Math.max(s, h.end_offset!);
    if (s > cursor) out.push(text.slice(cursor, s));
    out.push(
      <mark key={i} style={{ background: HL_COLORS[h.color || "yellow"], borderRadius: 3, padding: "0 1px", color: "inherit" }}>
        {text.slice(s, e)}
      </mark>
    );
    cursor = e;
  });
  if (cursor < text.length) out.push(text.slice(cursor));
  return out;
}

function PopBtn({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="rounded-lg px-2 py-1 text-xs font-medium text-slate-700 hover:bg-brand-50">
      {children}
    </button>
  );
}

function DrawerHeader({ title, onClose }: { title: string; onClose: () => void }) {
  return (
    <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      <button onClick={onClose} className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>
      </button>
    </div>
  );
}

function NotesPanel({ anns, onRemove, onClose }: { anns: Ann[]; onRemove: (id: string) => void; onClose: () => void }) {
  const items = anns.filter((a) => a.kind !== "bookmark");
  return (
    <>
      <DrawerHeader title={`Highlights & notes${items.length ? ` · ${items.length}` : ""}`} onClose={onClose} />
      <div className="flex-1 overflow-y-auto px-4 py-3">
        {items.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">Select any text in the book to highlight it or add a note. They collect here as your revision sheet.</p>
        ) : (
          <ul className="space-y-2.5">
            {items.map((a) => (
              <li key={a.id} className="group rounded-xl border border-slate-100 p-3">
                <div className="mb-1 flex items-center gap-2">
                  <Badge tone={a.kind === "note" ? "brand" : "amber"}>{a.kind}</Badge>
                  <button onClick={() => onRemove(a.id)} className="ml-auto text-xs text-slate-300 opacity-0 transition group-hover:opacity-100 hover:text-rose-500">
                    remove
                  </button>
                </div>
                {a.quote && (
                  <p className="text-sm italic text-slate-600" style={{ borderLeft: `3px solid ${HL_COLORS[a.color || "yellow"]}`, paddingLeft: 8 }}>
                    {a.quote}
                  </p>
                )}
                {a.note_text && <p className="mt-1 text-sm text-slate-800">{a.note_text}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

function ChatPanel({ convoId, busy, onClose, onNotes, title }: { convoId: string | null; busy: boolean; onClose: () => void; onNotes: () => void; title?: string }) {
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const qc = useQueryClient();
  const convo = useQuery({
    queryKey: ["reader-convo", convoId],
    queryFn: () => apiGet(`/tutor/conversations/${convoId}`),
    enabled: !!convoId,
    refetchInterval: busy ? 800 : false,
  });
  const messages = convo.data?.messages ?? [];

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!input.trim() || !convoId) return;
    setSending(true);
    try {
      await apiPost(`/tutor/conversations/${convoId}/messages`, { content: input });
      setInput("");
      await qc.invalidateQueries({ queryKey: ["reader-convo", convoId] });
    } finally {
      setSending(false);
    }
  }

  return (
    <>
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <h3 className="truncate text-sm font-semibold text-slate-900">Tutor · {title}</h3>
        <div className="flex items-center gap-1">
          <button onClick={onNotes} className="rounded-lg px-2 py-1 text-xs text-slate-500 hover:bg-slate-100">Notes</button>
          <button onClick={onClose} className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
      </div>
      <div className="scrollbar-thin flex-1 space-y-3 overflow-y-auto px-4 py-3">
        {messages.length === 0 && !busy && (
          <p className="mt-6 text-center text-sm text-slate-400">Ask about anything you select in the book.</p>
        )}
        {messages.map((m: any) => (
          <div key={m.id} className={`flex ${m.role === "student" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[88%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${m.role === "student" ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-800"}`}>
              <div className="whitespace-pre-wrap">{m.content}</div>
              {m.citations?.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.citations.map((c: any, i: number) => (
                    <Badge key={i} tone="brand">📖 {String(c.title).split("›").pop()?.trim()}</Badge>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
        {(busy || sending) && <Spinner label="Tutor is thinking…" />}
      </div>
      <form onSubmit={send} className="flex gap-2 border-t border-slate-100 px-4 py-3">
        <input className="input" placeholder="Ask a doubt…" value={input} onChange={(e) => setInput(e.target.value)} disabled={sending} />
        <button className="btn-primary shrink-0" disabled={sending}>Send</button>
      </form>
    </>
  );
}
