"""Evaluation runner (biology-beta 05.3).

Loads the golden dataset, runs the current AI pipeline (retrieval + the configured
provider + versioned prompt) over each item, scores it, and writes a timestamped
report keyed by prompt version + model + provider — so two runs are directly
comparable.

Run:
    PYTHONPATH=. python -m eval.run_eval
    PYTHONPATH=. python -m eval.run_eval --dataset eval/datasets/biology_golden.jsonl

Requires a seeded database (the same one the app uses). With AI_PROVIDER=mock it
runs fully offline; with AI_PROVIDER=openai it exercises the real model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings
from app.core.database import Database
from app.modules.ai.mock_provider import MockAIProvider
from app.modules.ai.prompts import TUTOR_PROMPT
from app.modules.ai.provider import StudentContext
from app.modules.ai.retrieval import retrieve_chunks
from eval.metrics import aggregate, score_tutor_item

_REPORTS = Path(__file__).parent / "reports"


def _load(path: Path) -> list[dict]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            items.append(json.loads(line))
    return items


async def run(dataset_path: str) -> dict:
    settings = get_settings()
    db = Database(settings)
    # Build the provider the same way the app container does.
    if settings.ai_provider == "openai" and settings.llm_api_key not in ("", "change-me"):
        from app.modules.ai.openai_provider import OpenAIProvider

        provider = OpenAIProvider(settings.litellm_base_url, settings.llm_api_key)
    else:
        provider = MockAIProvider()

    items = _load(Path(dataset_path))
    scores = []
    answers: dict[str, dict] = {}
    async with db.session() as session:
        for item in items:
            passages = await retrieve_chunks(session, item["question"], limit=4)
            passages_text = "\n\n".join(p.text for p in passages)
            reply = await provider.tutor_reply(
                session,
                question=item["question"],
                context=StudentContext(student_id="eval", full_name="Eval Runner"),
                history=[],
            )
            tel = reply.token_usage or {}
            score = score_tutor_item(
                item=item,
                answer=reply.content,
                citation_titles=[c.title for c in reply.citations],
                passages_text=passages_text,
                latency_ms=int(tel.get("latency_ms", 0)),
                cost_usd=float(tel.get("estimated_cost_usd", 0.0)),
            )
            scores.append(score)
            # keep the actual answer + citations so failures are inspectable
            answers[score.item_id] = {
                "question": item["question"],
                "answer": reply.content,
                "citations": [c.title for c in reply.citations],
            }
    await db.dispose()

    agg = aggregate(scores)
    report = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "provider": provider.name,
        "prompt_ref": TUTOR_PROMPT.ref,
        "model": TUTOR_PROMPT.model,
        "dataset": dataset_path,
        "n": agg.n,
        "pass_rate": agg.pass_rate,
        "means": agg.means,
        "items": [{**asdict(s), **answers.get(s.item_id, {})} for s in scores],
    }
    return report


def _print_summary(report: dict) -> None:
    m = report["means"]
    print("\n" + "=" * 60)
    print(f"EVAL  provider={report['provider']}  prompt={report['prompt_ref']}")
    print(f"  items={report['n']}  pass_rate={report['pass_rate']:.0%}")
    print(f"  retrieval_recall   {m['retrieval_recall']:.2f}")
    print(f"  citation_present   {m['citation_present']:.2f}")
    print(f"  citation_relevant  {m['citation_relevant']:.2f}")
    print(f"  grounding_ratio    {m['grounding_ratio']:.2f}")
    print(f"  hallucination_rate {m['hallucination_rate']:.2f}   (target ~0)")
    print(f"  rubric_coverage    {m['rubric_coverage']:.2f}")
    print(f"  latency_ms (avg)   {m['latency_ms']:.0f}")
    print(f"  cost_usd (avg)     {m['cost_usd']:.6f}")
    fails = [s["item_id"] for s in report["items"] if not s["passed"]]
    if fails:
        print(f"  FAILED: {', '.join(fails)}")
    print("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="eval/datasets/biology_golden.jsonl")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()

    report = asyncio.run(run(args.dataset))
    _print_summary(report)

    if not args.no_save:
        _REPORTS.mkdir(exist_ok=True)
        ref = report["prompt_ref"].replace("@", "_").replace(":", "-")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        out = _REPORTS / f"{stamp}__{report['provider']}__{ref}.json"
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"report → {out}")


if __name__ == "__main__":
    main()
