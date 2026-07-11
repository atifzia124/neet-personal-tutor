"""AI evaluation harness (biology-beta 05).

Answers, on every prompt/retrieval/model change: did we get better or worse?
Pure metric functions live in `metrics.py` (unit-tested, no I/O); the DB-driven
runner lives in `run_eval.py`.
"""
