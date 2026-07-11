# AI Evaluation Harness

Answers, on every prompt / retrieval / model / chunking change: **did we get
better or worse?** (biology-beta `05`). Without this you can silently break the
tutor — in a medical-exam context, that means misleading a student.

## Layout
- `datasets/biology_golden.jsonl` — human-verified golden set (grow it over time).
- `datasets/biotech_golden.jsonl` — 20-item Biotechnology gate (all 12 concepts +
  an out-of-syllabus refusal check). Run against the real model:
  `python -m eval.run_eval --dataset eval/datasets/biotech_golden.jsonl`
- `metrics.py` — pure, unit-tested scoring functions (no I/O).
- `run_eval.py` — DB-driven runner: runs the real pipeline, scores, writes a report.
- `reports/` — timestamped JSON reports, keyed by prompt version + model + provider.

## Run
```bash
cd backend
export PYTHONPATH=.
export DATABASE_URL_OVERRIDE="sqlite+aiosqlite:///./aarambh.db"   # a seeded DB
python -m app.db.seed                 # ensure content + NCERT chunks exist
python -m eval.run_eval               # mock provider (offline, free)
# or exercise the real model:
AI_PROVIDER=openai LLM_API_KEY=sk-... python -m eval.run_eval
```

## Metrics
- **retrieval_recall** — was the expected NCERT source retrieved?
- **citation_present / citation_relevant** — did the answer cite, and cite the right source?
- **grounding_ratio** — fraction of the answer supported by retrieved passages.
- **hallucination_rate** — `1 - grounding_ratio` (must trend toward 0).
- **rubric_coverage** — fraction of expected key facts present in the answer.
- **latency_ms / cost_usd** — from the call telemetry.
- **pass_rate** — items meeting all thresholds.

## The loop
1. Change a prompt/model/retrieval setting.
2. Run eval; compare `pass_rate` + `hallucination_rate` to the last report.
3. Regression on grounding/hallucination → **do not ship**.
4. Add every real "reported answer" (from the feedback endpoint) to the golden set —
   the dataset compounds with usage.

## Provenance note
This harness already earned its keep: it caught a retrieval bug where the tutor
refused questions that matched an NCERT chunk but no concept title
("trypsinogen activated"). The fix moved pass_rate 88% → 100%.
