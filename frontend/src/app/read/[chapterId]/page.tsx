"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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

// Extracted blocks stay behind the scenes: they drive the page→concept mapping,
// in-book search and the tutor's grounding. The reader itself shows the PDF.
type Block = { page: number | null; concept_id: string | null };
type Ann = {
  id: string;
  kind: "highlight" | "note" | "bookmark";
  color: string | null;
  start_offset: number | null;
  quote: string | null;
  note_text: string | null;
};

const HL_COLORS: Record<string, string> = {
  yellow: "#fde68a",
  green: "#bbf7d0",
  pink: "#fbcfe8",
  blue: "#bfdbfe",
};

/* ---- load pdf.js from CDN once (no npm dependency) ---- */
const PDFJS_VERSION = "3.11.174";
let pdfjsPromise: Promise<any> | null = null;
function loadPdfjs(): Promise<any> {
  if (typeof window === "undefined") return Promise.reject(new Error("no window"));
  if ((window as any).pdfjsLib) return Promise.resolve((window as any).pdfjsLib);
  if (!pdfjsPromise) {
    pdfjsPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = `https://cdnjs.cloudflare.com/ajax/libs/pdf.js/${PDFJS_VERSION}/pdf.min.js`;
      s.onload = () => {
        const lib = (window as any).pdfjsLib;
        lib.GlobalWorkerOptions.workerSrc = `https://cdnjs.cloudflare.com/ajax/libs/pdf.js/${PDFJS_VERSION}/pdf.worker.min.js`;
        resolve(lib);
      };
      s.onerror = () => reject(new Error("pdfjs failed to load"));
      document.body.appendChild(s);
    });
  }
  return pdfjsPromise;
}

function Reader() {
  const { chapterId } = useParams() as { chapterId: string };
  const qc = useQueryClient();
  const router = useRouter();

  const content = useQuery({ queryKey: ["reader", chapterId], queryFn: () => apiGet(`/books/chapters/${chapterId}/content`) });
  const annotations = useQuery({ queryKey: ["annots", chapterId], queryFn: () => apiGet(`/books/chapters/${chapterId}/annotations`) });

  const chapter = content.data?.chapter;
  const blocks: Block[] = content.data?.blocks ?? [];
  const anns: Ann[] = annotations.data ?? [];

  const [page, setPage] = useState(1);
  const [numPages, setNumPages] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [panel, setPanel] = useState<null | "notes" | "chat">(null);
  const [convoId, setConvoId] = useState<string | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [sel, setSel] = useState<{ text: string; x: number; top: number; bottom: number } | null>(null);
  const [loadingPdf, setLoadingPdf] = useState(true);

  const wrapRef = useRef<HTMLDivElement>(null);
  const pageBoxRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textRef = useRef<HTMLDivElement>(null);
  const hlRef = useRef<HTMLDivElement>(null);
  const pdfRef = useRef<any>(null);
  const renderSeq = useRef(0);
  const annsRef = useRef<Ann[]>([]);
  annsRef.current = anns;

  // paint saved highlights for the current page. We store each highlight's
  // rectangles (normalised to the page 0..1) at creation time, so painting is
  // just scaling them back — no fragile text re-matching.
  const paintHighlights = useCallback(() => {
    const overlay = hlRef.current;
    const box = pageBoxRef.current;
    if (!overlay || !box) return;
    overlay.innerHTML = "";
    const W = box.clientWidth;
    const H = box.clientHeight;
    for (const h of annsRef.current) {
      if (h.kind !== "highlight" || h.start_offset !== page || !h.note_text) continue;
      let rects: { x: number; y: number; w: number; h: number }[];
      try {
        rects = JSON.parse(h.note_text);
      } catch {
        continue;
      }
      if (!Array.isArray(rects)) continue;
      for (const r of rects) {
        const d = document.createElement("div");
        d.style.cssText =
          `position:absolute;left:${r.x * W}px;top:${r.y * H}px;width:${r.w * W}px;height:${r.h * H}px;` +
          `background:${HL_COLORS[h.color || "yellow"]};opacity:0.3;border-radius:2px;pointer-events:none;`;
        overlay.appendChild(d);
      }
    }
  }, [page]);

  useEffect(() => {
    paintHighlights();
  }, [anns, paintHighlights]);

  // page (1-indexed pdf) -> dominant concept id, from the extracted blocks
  const pageConcept = useMemo(() => {
    const tally: Record<number, Record<string, number>> = {};
    for (const b of blocks) {
      if (b.page == null || !b.concept_id) continue;
      const p = b.page + 1;
      (tally[p] ||= {})[b.concept_id] = (tally[p]?.[b.concept_id] || 0) + 1;
    }
    const out: Record<number, string> = {};
    for (const p of Object.keys(tally)) {
      const m = tally[+p];
      out[+p] = Object.keys(m).sort((a, b) => m[b] - m[a])[0];
    }
    return out;
  }, [blocks]);

  // load the PDF document
  useEffect(() => {
    let cancelled = false;
    if (!chapter?.pdf_url) return;
    setLoadingPdf(true);
    loadPdfjs()
      .then((lib) => lib.getDocument(chapter.pdf_url).promise)
      .then((pdf) => {
        if (cancelled) return;
        pdfRef.current = pdf;
        setNumPages(pdf.numPages);
        const pct = content.data?.progress?.percent || 0;
        setPage(pct > 0 ? Math.min(pdf.numPages, Math.max(1, Math.round((pct / 100) * pdf.numPages))) : 1);
        setLoadingPdf(false);
      })
      .catch(() => setLoadingPdf(false));
    return () => {
      cancelled = true;
    };
  }, [chapter?.pdf_url]); // eslint-disable-line react-hooks/exhaustive-deps

  // render the current page (canvas + selectable text layer)
  const render = useCallback(async () => {
    const pdf = pdfRef.current;
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    const textLayer = textRef.current;
    if (!pdf || !canvas || !wrap || !textLayer) return;
    const seq = ++renderSeq.current;
    const pageObj = await pdf.getPage(page);
    if (seq !== renderSeq.current) return;
    const avail = wrap.clientWidth - 4;
    const base = pageObj.getViewport({ scale: 1 });
    const scale = (avail / base.width) * zoom;
    const viewport = pageObj.getViewport({ scale });
    const ctx = canvas.getContext("2d")!;
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    canvas.style.width = `${viewport.width}px`;
    canvas.style.height = `${viewport.height}px`;
    await pageObj.render({ canvasContext: ctx, viewport }).promise;
    if (seq !== renderSeq.current) return;
    textLayer.innerHTML = "";
    textLayer.style.width = `${viewport.width}px`;
    textLayer.style.height = `${viewport.height}px`;
    // pdf.js v3 positions text spans relative to this CSS variable — without it
    // the text layer is mis-sized, causing ghost/duplicate text and off selections.
    textLayer.style.setProperty("--scale-factor", String(scale));
    const textContent = await pageObj.getTextContent();
    if (seq !== renderSeq.current) return;
    const lib = (window as any).pdfjsLib;
    await lib.renderTextLayer({ textContent, container: textLayer, viewport, textDivs: [] }).promise;
    if (seq !== renderSeq.current) return;
    paintHighlights();
  }, [page, zoom, paintHighlights]);

  useEffect(() => {
    render();
  }, [render, numPages]);

  useEffect(() => {
    const onResize = () => render();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [render]);

  // save progress by page
  useEffect(() => {
    if (!numPages) return;
    const pct = Math.round((page / numPages) * 100);
    const id = setTimeout(() => {
      api(`/books/chapters/${chapterId}/progress`, {
        method: "PUT",
        body: JSON.stringify({ block_index: 0, percent: pct }),
      }).catch(() => {});
    }, 500);
    return () => clearTimeout(id);
  }, [page, numPages, chapterId]);

  const go = useCallback(
    (d: number) => setPage((p) => Math.max(1, Math.min(numPages, p + d))),
    [numPages],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") go(1);
      if (e.key === "ArrowLeft") go(-1);
      if (e.key === "Escape") setPanel(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  // Show the selection toolbar on any mouse-up whose selection is inside the
  // text layer — global, so it fires no matter where the drag ends.
  useEffect(() => {
    const onUp = () => {
      const s = window.getSelection();
      const text = s?.toString().trim() ?? "";
      const anchor = s?.anchorNode ?? null;
      if (
        s && s.rangeCount && text.length >= 2 && text.length <= 600 &&
        textRef.current && anchor && textRef.current.contains(anchor)
      ) {
        const rect = s.getRangeAt(0).getBoundingClientRect();
        setSel({ text, x: rect.left + rect.width / 2, top: rect.top, bottom: rect.bottom });
      } else {
        setSel(null);
      }
    };
    document.addEventListener("mouseup", onUp);
    return () => document.removeEventListener("mouseup", onUp);
  }, []);
  function clearSel() {
    setSel(null);
    window.getSelection()?.removeAllRanges();
  }

  async function addHighlight(color: string) {
    const s = window.getSelection();
    const box = pageBoxRef.current;
    if (!sel || !s || !s.rangeCount || !box) return;
    const b = box.getBoundingClientRect();
    const rects = Array.from(s.getRangeAt(0).getClientRects())
      .filter((r) => r.width > 1 && r.height > 1)
      .map((r) => ({
        x: (r.left - b.left) / b.width,
        y: (r.top - b.top) / b.height,
        w: r.width / b.width,
        h: r.height / b.height,
      }));
    await apiPost(`/books/chapters/${chapterId}/annotations`, {
      kind: "highlight", color, quote: sel.text, start_offset: page,
      note_text: JSON.stringify(rects),
    });
    await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
    clearSel();
  }
  async function addNote() {
    if (!sel) return;
    const note = window.prompt("Your note on: " + sel.text.slice(0, 40) + "…");
    if (note) {
      await apiPost(`/books/chapters/${chapterId}/annotations`, {
        kind: "note", quote: sel.text, note_text: note, start_offset: page,
      });
      await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
      setPanel("notes");
    }
    clearSel();
  }
  async function removeAnn(id: string) {
    await api(`/books/annotations/${id}`, { method: "DELETE" });
    await qc.invalidateQueries({ queryKey: ["annots", chapterId] });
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
    const cid = pageConcept[page];
    router.push(cid ? `/practice?concept=${cid}` : "/practice");
    clearSel();
  }

  if (content.isLoading) return <Spinner label="Opening book…" />;

  const noteCount = anns.filter((a) => a.kind !== "bookmark").length;
  const iconBtn =
    "grid h-8 w-8 place-items-center rounded-lg border border-slate-200 text-slate-500 transition hover:bg-slate-50 hover:text-slate-700";

  return (
    <div className="animate-fade-up">
      <style>{TEXT_LAYER_CSS}</style>

      {/* toolbar */}
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <Link href="/read" className={iconBtn} title="Back to library" aria-label="Back to library">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6" /></svg>
          </Link>
          <h1 className="truncate text-base font-semibold text-slate-900">{chapter?.title}</h1>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border border-slate-200 text-xs">
            {(["light", "dark"] as const).map((th) => (
              <button key={th} onClick={() => setTheme(th)} className={`px-3 py-1.5 capitalize transition ${theme === th ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-50"}`}>{th}</button>
            ))}
          </div>
          <div className="flex items-center overflow-hidden rounded-lg border border-slate-200">
            <button className="px-2.5 py-1.5 text-sm text-slate-600 hover:bg-slate-50" onClick={() => setZoom((z) => Math.max(0.6, z - 0.15))} title="Zoom out">−</button>
            <span className="h-4 w-px bg-slate-200" />
            <button className="px-2.5 py-1.5 text-sm text-slate-600 hover:bg-slate-50" onClick={() => setZoom((z) => Math.min(2.2, z + 0.15))} title="Zoom in">+</button>
          </div>
          <button
            onClick={() => setPanel(panel === "notes" ? null : "notes")}
            className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${panel === "notes" ? "border-brand-300 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
          >
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d="M4 5h16M4 12h10M4 19h7" /></svg>
            Notes{noteCount ? ` · ${noteCount}` : ""}
          </button>
        </div>
      </div>

        {/* PDF page surface */}
        <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-slate-100" style={{ height: "84vh" }}>
          <div ref={wrapRef} className="scrollbar-thin h-full overflow-auto px-3 pb-16 pt-4">
            {loadingPdf && <div className="grid h-full place-items-center"><Spinner label="Loading page…" /></div>}
            <div ref={pageBoxRef} className="relative mx-auto" style={{ width: "fit-content", filter: theme === "dark" ? "invert(0.92) hue-rotate(180deg)" : "none" }}>
              <canvas ref={canvasRef} className="block rounded shadow-sm" />
              <div ref={hlRef} className="pointer-events-none absolute inset-0" style={{ zIndex: 1 }} />
              <div ref={textRef} className="textLayer" />
            </div>
          </div>

          {/* floating page-turn buttons (always visible + clickable) */}
          <button aria-label="Previous page" onClick={() => go(-1)} disabled={page <= 1}
            className="absolute left-3 top-1/2 z-20 grid h-11 w-11 -translate-y-1/2 place-items-center rounded-full border border-slate-200 bg-white/95 text-slate-700 shadow-lg backdrop-blur transition hover:bg-white hover:text-brand-600 disabled:pointer-events-none disabled:opacity-25">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6" /></svg>
          </button>
          <button aria-label="Next page" onClick={() => go(1)} disabled={page >= numPages}
            className="absolute right-3 top-1/2 z-20 grid h-11 w-11 -translate-y-1/2 place-items-center rounded-full border border-slate-200 bg-white/95 text-slate-700 shadow-lg backdrop-blur transition hover:bg-white hover:text-brand-600 disabled:pointer-events-none disabled:opacity-25">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M9 6l6 6-6 6" /></svg>
          </button>

          {/* bottom bar */}
          <div className="absolute inset-x-0 bottom-0 z-20 flex items-center justify-between border-t border-slate-200 bg-white/95 px-4 py-2 text-xs text-slate-600 backdrop-blur">
            <button onClick={() => go(-1)} disabled={page <= 1} className="flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 font-medium transition hover:bg-slate-50 disabled:opacity-30">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6" /></svg>Prev
            </button>
            <span className="font-medium">page {page} / {numPages || "…"}{numPages ? ` · ${Math.round((page / numPages) * 100)}%` : ""}</span>
            <button onClick={() => go(1)} disabled={page >= numPages} className="flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 font-medium transition hover:bg-slate-50 disabled:opacity-30">
              Next<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M9 6l6 6-6 6" /></svg>
            </button>
          </div>
        </div>

      {/* drawer */}
      {panel && (
        <div className="fixed inset-0 z-40" onMouseDown={() => setPanel(null)}>
          <div className="absolute inset-0 bg-slate-900/20 backdrop-blur-[1px]" />
          <aside className="absolute right-0 top-0 flex h-full w-[360px] max-w-[86vw] flex-col border-l border-slate-200 bg-white shadow-2xl animate-fade-up" onMouseDown={(e) => e.stopPropagation()}>
            {panel === "chat" ? (
              <ChatPanel convoId={convoId} busy={chatBusy} onClose={() => setPanel(null)} onNotes={() => setPanel("notes")} title={chapter?.title} />
            ) : (
              <NotesPanel anns={anns} onRemove={removeAnn} onClose={() => setPanel(null)} />
            )}
          </aside>
        </div>
      )}

      {/* selection toolbar — clamped to the viewport, flips below near the top */}
      {sel && (
        <div
          className="fixed z-50 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg"
          style={{
            left: Math.min(Math.max(sel.x, 205), (typeof window !== "undefined" ? window.innerWidth : 1200) - 205),
            top: sel.top < 80 ? sel.bottom + 8 : sel.top - 8,
            transform: sel.top < 80 ? "translateX(-50%)" : "translate(-50%, -100%)",
          }}
        >
          <div className="flex items-center gap-1.5">
            {Object.entries(HL_COLORS).map(([name, hex]) => (
              <button key={name} onClick={() => addHighlight(name)} title={name} className="h-5 w-5 rounded-full ring-1 ring-slate-200" style={{ background: hex }} />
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

const TEXT_LAYER_CSS = `
.textLayer { position:absolute; inset:0; overflow:hidden; line-height:1; z-index:2;
  text-align:initial; transform-origin:0 0; -webkit-text-size-adjust:none; text-size-adjust:none; forced-color-adjust:none; }
.textLayer span, .textLayer br { color:transparent !important; position:absolute; white-space:pre; cursor:text; transform-origin:0% 0%; }
.textLayer span.markedContent { top:0; height:0; }
/* keep selected text transparent too — otherwise the browser reveals the layer
   text and it ghosts over the crisp canvas text during selection */
.textLayer ::selection { background:rgba(37,99,235,0.30); color:transparent !important; }
.textLayer ::-moz-selection { background:rgba(37,99,235,0.30); color:transparent !important; }
`;


function PopBtn({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="rounded-lg px-2 py-1 text-xs font-medium text-slate-700 hover:bg-brand-50">
      {children}
    </button>
  );
}

function NotesPanel({ anns, onRemove, onClose }: { anns: Ann[]; onRemove: (id: string) => void; onClose: () => void }) {
  const items = anns.filter((a) => a.kind !== "bookmark");
  return (
    <>
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <h3 className="text-sm font-semibold text-slate-900">Highlights &amp; notes{items.length ? ` · ${items.length}` : ""}</h3>
        <button onClick={onClose} className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-4 py-3">
        {items.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">Select any text in the book to highlight it or add a note. They collect here as your revision sheet.</p>
        ) : (
          <ul className="space-y-2.5">
            {items.map((a) => (
              <li key={a.id} className="group rounded-xl border border-slate-100 p-3">
                <div className="mb-1 flex items-center gap-2">
                  <Badge tone={a.kind === "note" ? "brand" : "amber"}>{a.kind}</Badge>
                  {a.start_offset ? <span className="text-[11px] text-slate-400">p{a.start_offset}</span> : null}
                  <button onClick={() => onRemove(a.id)} className="ml-auto text-xs text-slate-300 opacity-0 transition group-hover:opacity-100 hover:text-rose-500">remove</button>
                </div>
                {a.quote && (
                  <p className="text-sm italic text-slate-600" style={{ borderLeft: `3px solid ${HL_COLORS[a.color || "yellow"]}`, paddingLeft: 8 }}>{a.quote}</p>
                )}
                {a.kind === "note" && a.note_text && <p className="mt-1 text-sm text-slate-800">{a.note_text}</p>}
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
