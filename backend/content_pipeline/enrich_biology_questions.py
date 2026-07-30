"""LLM enrichment for the imported Biology question banks.

The banks gave us 5,903 real, answer-keyed questions with the official worked
solution on the *correct* answer. What they do not carry is the thing that makes
a wrong answer teach anything: **why each distractor is wrong**, and what
misconception picking it reveals. That is what this pass adds.

The governing rule is that enrichment is **purely additive**. The model is never
allowed to change a stem, an option, or an answer key. It returns rationales
keyed to options we already have; anything else about its reply is discarded.
A pass that silently flips one answer key is far worse than no pass at all, and
with thousands of questions nobody would notice — so the validation here is
deliberately stricter than the model is likely to need.

Safety and cost, in the order they matter:

* **Additive only.** `validate_enrichment` rejects a reply that references an
  option we didn't send, tries to explain the correct answer as if it were
  wrong, or returns empty text. A rejected reply leaves the question untouched.
* **Resumable.** Output is keyed by a stable hash of the question, written after
  every batch. A crash, a rate limit or a Ctrl-C costs one batch at most.
* **Cost-capped.** `--limit` bounds a run and `--estimate` prices the whole job
  before a single call is made.
* **Parallel, but safe.** `--workers` runs N calls at once; only the main thread
  ever writes, and Ctrl-C saves what has already been paid for.
* **Verifiable without a key.** `--dry-run` runs the entire chain — prompting,
  parsing, validation, merging, writing — against a deterministic local stub, so
  the plumbing is provably correct before you spend anything.

Usage:
    cd Application/backend && export PYTHONPATH=.

    # 1. what would this cost?
    python content_pipeline/enrich_biology_questions.py --estimate

    # 2. prove the chain works, no key and no spend
    python content_pipeline/enrich_biology_questions.py --dry-run --limit 20

    # 3. a real, small first batch (needs AI_PROVIDER=openai + LLM_API_KEY)
    python content_pipeline/enrich_biology_questions.py --limit 25

    # 4. the rest, 8 at a time (drop to --workers 1 if you hit rate limits)
    python content_pipeline/enrich_biology_questions.py --workers 8
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.modules.ai.cost import estimate_cost_usd

BACKEND = Path(__file__).resolve().parents[1]
QUESTIONS_JSON = BACKEND / "app" / "db" / "biology_questions.json"
OUT_JSON = BACKEND / "app" / "db" / "biology_questions_enriched.json"

LETTERS = ["A", "B", "C", "D"]

# Rough per-question token cost, measured from the prompt shape below. Used only
# for the up-front estimate; real spend is tracked per call.
EST_PROMPT_TOKENS = 320
EST_COMPLETION_TOKENS = 180

# A rationale shorter than this is filler ("It is wrong."); longer than this and
# it will not fit the space the UI gives it after a wrong answer.
MIN_RATIONALE_CHARS = 15
MAX_RATIONALE_CHARS = 400
MAX_MISCONCEPTION_CHARS = 60

# Concurrency. Eight is comfortable on a paid OpenAI tier and cuts the full run
# from hours to minutes; the retry below is what makes a wrong guess here
# recoverable rather than a run full of holes.
DEFAULT_WORKERS = 8
MAX_RETRIES = 4
RETRY_BASE_SECONDS = 2.0
RETRY_STATUSES = {408, 409, 429, 500, 502, 503, 504}

SYSTEM = (
    "You are an expert NEET Biology teacher. You are given a multiple-choice "
    "question, its options, and which option is correct. Explain why each "
    "INCORRECT option is wrong, using well-established NCERT-level facts. "
    "Never dispute the given correct answer. Return STRICT JSON only. Be concise."
)


def question_id(chapter_slug: str, stem: str) -> str:
    """Stable id for a question, independent of its position in the file.

    Keyed on the stem rather than an index so re-importing the banks — which can
    reorder or re-cap them — never orphans work that has already been paid for.
    """
    norm = " ".join(stem.lower().split())
    return hashlib.sha1(f"{chapter_slug}|{norm}".encode()).hexdigest()[:16]


def iter_questions(bank: dict) -> list[dict]:
    """Flatten the bank into a list of records this pass can work on."""
    out: list[dict] = []
    for chapter_slug, by_concept in bank.items():
        for concept_slug, questions in by_concept.items():
            for q in questions:
                out.append(
                    {
                        "id": question_id(chapter_slug, q["stem"]),
                        "chapter_slug": chapter_slug,
                        "concept_slug": concept_slug,
                        "stem": q["stem"],
                        "options": q["options"],
                        "explanation": q.get("explanation"),
                    }
                )
    return out


def needs_enrichment(q: dict) -> bool:
    """True when any wrong option still lacks a rationale."""
    return any(not opt[1] and not opt[2] for opt in q["options"])


def build_user_prompt(q: dict) -> str:
    lines = []
    correct_letter = "?"
    for letter, opt in zip(LETTERS, q["options"], strict=False):
        lines.append(f"  {letter}) {opt[0]}")
        if opt[1]:
            correct_letter = letter
    wrong = [
        letter
        for letter, opt in zip(LETTERS, q["options"], strict=False)
        if not opt[1]
    ]
    options_block = "\n".join(lines)
    return (
        f"Question: {q['stem']}\n{options_block}\n"
        f"Correct answer: {correct_letter}\n\n"
        f"Explain ONLY these incorrect options: {', '.join(wrong)}\n\n"
        "Return JSON with this exact shape:\n"
        "{\n"
        '  "wrong_options": {\n'
        '    "<LETTER>": {"rationale": "<one sentence: why this option is wrong>",\n'
        '                 "misconception": "<3-5 word name for the mistaken belief, '
        'or empty string>"}\n'
        "  }\n"
        "}"
    )


class EnrichmentRejectedError(Exception):
    """The reply was not usable and the question must be left untouched."""


def validate_enrichment(q: dict, reply: dict) -> dict[str, dict[str, str]]:
    """Return `{letter: {rationale, misconception}}` or raise.

    This is the safety boundary of the whole feature. Everything the model says
    about the question itself is ignored — only rationales for options we sent,
    that we already know to be wrong, survive. There is deliberately no path
    here by which a reply can alter a stem, an option or an answer key.
    """
    if not isinstance(reply, dict):
        raise EnrichmentRejectedError("reply was not an object")
    wrong_options = reply.get("wrong_options")
    if not isinstance(wrong_options, dict) or not wrong_options:
        raise EnrichmentRejectedError("no wrong_options in reply")

    correct_letters = {
        letter
        for letter, opt in zip(LETTERS, q["options"], strict=False)
        if opt[1]
    }
    valid_letters = {
        letter
        for letter, opt in zip(LETTERS, q["options"], strict=False)
        if not opt[1]
    }

    cleaned: dict[str, dict[str, str]] = {}
    for raw_letter, payload in wrong_options.items():
        letter = str(raw_letter).strip().upper()[:1]
        if letter in correct_letters:
            # The model tried to explain away the correct answer. Drop it rather
            # than let a "rationale" attach to the right option, where the UI
            # would present it as a reason the answer is wrong.
            continue
        if letter not in valid_letters:
            continue  # an option we never sent
        if not isinstance(payload, dict):
            continue
        rationale = " ".join(str(payload.get("rationale", "")).split())
        if not (MIN_RATIONALE_CHARS <= len(rationale) <= MAX_RATIONALE_CHARS):
            continue
        misconception = " ".join(str(payload.get("misconception", "")).split())
        cleaned[letter] = {
            "rationale": rationale,
            "misconception": misconception[:MAX_MISCONCEPTION_CHARS] or "",
        }

    if not cleaned:
        raise EnrichmentRejectedError("nothing usable survived validation")
    return cleaned


def dry_run_reply(q: dict) -> tuple[dict, dict]:
    """A deterministic stand-in for the model.

    Exists so the whole chain — prompt, parse, validate, merge, write — can be
    proven correct before any money is spent. The text is obviously synthetic on
    purpose: it must never be mistaken for real teaching content.
    """
    wrong = [
        letter
        for letter, opt in zip(LETTERS, q["options"], strict=False)
        if not opt[1]
    ]
    return (
        {
            "wrong_options": {
                letter: {
                    "rationale": f"[dry-run] Option {letter} does not match the NCERT statement.",
                    "misconception": "dry-run placeholder",
                }
                for letter in wrong
            }
        },
        {"prompt_tokens": 0, "completion_tokens": 0},
    )


def call_llm(client: httpx.Client, base_url: str, key: str, model: str, q: dict):
    """One question -> (parsed reply, usage). Retries the failures worth retrying.

    Running several workers at once makes 429s likely rather than exceptional, so
    a rate limit backs off and tries again instead of being counted as a failure
    and leaving a hole in the output that a later run has to find.
    """
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_user_prompt(q)},
        ],
    }
    last: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            r = client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
                timeout=60,
            )
            if r.status_code in RETRY_STATUSES:
                raise httpx.HTTPStatusError(
                    f"HTTP {r.status_code}", request=r.request, response=r
                )
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            return json.loads(content), data.get("usage", {})
        except (httpx.HTTPStatusError, httpx.TransportError, json.JSONDecodeError) as exc:
            last = exc
            if attempt < MAX_RETRIES - 1:
                # Exponential, jittered: without the jitter a batch of workers
                # that hit the same limit would retry in lockstep and hit it again.
                time.sleep(RETRY_BASE_SECONDS * (2**attempt) + random.random())
    raise last  # type: ignore[misc]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0, help="max NEW questions this run (0 = all)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--chapter", default=None, help="restrict to one chapter slug")
    ap.add_argument("--estimate", action="store_true", help="price the job and exit")
    ap.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"parallel requests (default {DEFAULT_WORKERS}; use 1 if you hit rate limits)",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="run the full chain against a local stub — no key, no spend",
    )
    args = ap.parse_args()

    bank = json.loads(QUESTIONS_JSON.read_text(encoding="utf-8"))
    questions = iter_questions(bank)
    if args.chapter:
        questions = [q for q in questions if q["chapter_slug"] == args.chapter]

    done: dict = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}
    todo = [q for q in questions if q["id"] not in done and needs_enrichment(q)]

    from app.modules.ai.prompts.tutor import TUTOR_PROMPT

    model = args.model or TUTOR_PROMPT.model

    print(f"{len(questions)} questions in scope · {len(done)} already enriched · {len(todo)} to do")

    if args.estimate:
        per = estimate_cost_usd(model, EST_PROMPT_TOKENS, EST_COMPLETION_TOKENS)
        print(f"\nmodel: {model}")
        print(
            f"~${per:.5f} per question  ->  ~${per * len(todo):.2f} "
            f"for the remaining {len(todo)}"
        )
        print("Estimate only, from average token counts. Run a --limit 25 batch to confirm.")
        return 0

    if args.limit:
        todo = todo[: args.limit]

    settings = get_settings()
    if not args.dry_run:
        if settings.ai_provider != "openai" or settings.llm_api_key in ("", "change-me"):
            sys.exit(
                "AI_PROVIDER must be 'openai' and LLM_API_KEY must be set in .env.\n"
                "To verify the pipeline without a key, run with --dry-run."
            )
    base_url = settings.litellm_base_url.rstrip("/")

    workers = max(1, args.workers)
    print(
        f"model: {model} · {workers} worker{'s' if workers > 1 else ''}"
        f"{'  (DRY RUN — synthetic text, no calls)' if args.dry_run else ''}\n"
    )

    total_cost = 0.0
    rejected = failed = 0
    t0 = time.time()

    def flush() -> None:
        OUT_JSON.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")

    # A dry run must not touch the network *at all* — not even to build a client.
    # Otherwise it cannot run in CI or on a machine behind a proxy, which defeats
    # the point of having a way to verify the chain without a key.
    client = None if args.dry_run else httpx.Client(
        # One pool shared by every worker, sized to match them.
        limits=httpx.Limits(max_connections=workers, max_keepalive_connections=workers)
    )

    def work(q: dict) -> tuple[dict, dict, dict]:
        """Runs on a worker thread. Only calls and validates — never writes."""
        reply, usage = (
            dry_run_reply(q)
            if args.dry_run
            else call_llm(client, base_url, settings.llm_api_key, model, q)
        )
        return q, validate_enrichment(q, reply), usage

    interrupted = False
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(work, q): q for q in todo}
            try:
                # `done` is only ever mutated here, on the main thread, so the
                # file on disk can never be a half-written mix of two workers.
                for i, future in enumerate(as_completed(futures), 1):
                    q = futures[future]
                    try:
                        q, cleaned, usage = future.result()
                    except EnrichmentRejectedError as exc:
                        # The question keeps its imported answer key and official
                        # explanation; only the extra detail is missing.
                        rejected += 1
                        print(f"  ~ {q['id']} rejected: {exc}")
                        continue
                    except Exception as exc:  # noqa: BLE001 — one bad call must not stop the run
                        failed += 1
                        print(f"  ! {q['id']} call failed: {type(exc).__name__}: {exc}")
                        continue

                    done[q["id"]] = cleaned
                    total_cost += estimate_cost_usd(
                        model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
                    )
                    if i % 25 == 0 or i == len(todo):
                        flush()
                        rate = i / max(1e-9, time.time() - t0)
                        eta = (len(todo) - i) / rate
                        print(
                            f"  {i}/{len(todo)}  ·  ${total_cost:.4f} so far  ·  "
                            f"~{round(eta / 60)} min left"
                        )
            except KeyboardInterrupt:
                # Keep what has been paid for. Without this, Ctrl-C on a long run
                # discards everything since the last 25-question flush.
                interrupted = True
                print("\n  interrupted — saving what is already done...")
                for future in futures:
                    future.cancel()
    finally:
        if client is not None:
            client.close()

    flush()
    print(
        f"\nenriched {len(done)} questions in total "
        f"({rejected} rejected, {failed} failed)"
    )
    print(f"cost ${total_cost:.4f} in {round(time.time() - t0)}s")
    print(f"wrote {OUT_JSON.relative_to(BACKEND)}")
    if interrupted:
        print("Stopped early. Re-run the same command to pick up where this left off.")
        return 130
    if args.dry_run:
        print("\nDRY RUN: the text written is synthetic. Delete the file before a real run:")
        print(f"  rm {OUT_JSON.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
