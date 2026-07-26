#!/usr/bin/env bash
# One-command LLM enrichment for the Biotechnology unit.
#
#   cd Application/backend
#   bash content_pipeline/run_enrichment.sh
#
# It runs a small test first, shows you sample results + the cost, asks you to
# confirm, then enriches all questions, rebuilds the dataset and re-seeds the DB.
# Needs AI_PROVIDER=openai and a real LLM_API_KEY in .env. Safe to re-run
# (resumable — it never repeats a question it already enriched).

set -euo pipefail
cd "$(dirname "$0")/.."          # -> Application/backend
export PYTHONPATH=.
QB="content_pipeline/biotechnology"
PY="${PYTHON_BIN:-python}"
command -v "$PY" >/dev/null 2>&1 || PY="python3"

echo "============================================================"
echo " Biotechnology question enrichment (uses your OpenAI key)"
echo "============================================================"

# ---- 1. small test on 15 questions of chapter 9 ----
echo
echo "Step 1/4  Test run — enriching 15 questions of Chapter 9…"
"$PY" content_pipeline/enrich_questions.py \
    "$QB/ch09_questions.json" 9 "$QB/ch09_enriched.json" --limit 15

# guard: if nothing got enriched, the key/endpoint is almost certainly wrong
COUNT=$("$PY" -c "import json;print(len(json.load(open('$QB/ch09_enriched.json'))))")
if [ "$COUNT" -eq 0 ]; then
  echo
  echo "❌ Nothing was enriched. This usually means the API key in .env is wrong"
  echo "   or has no credit. Fix LLM_API_KEY in .env and re-run this script."
  exit 1
fi

# ---- 2. show a couple of samples so you can judge quality ----
echo
echo "Step 2/4  Sample of what the model produced:"
"$PY" - <<PY
import json
enr=json.load(open("$QB/ch09_enriched.json"))
recs={str(r["number"]):r for r in json.load(open("$QB/ch09_questions.json"))}
for qn in list(enr)[:2]:
    q=recs[qn]; e=enr[qn]
    print("\n  Q:", q["stem"][:90])
    print("  ✓ correct:", q["answer_text"])
    print("  concept:", e.get("concept"))
    for L,meta in list(e.get("wrong_options",{}).items())[:2]:
        print(f"    {L}) why wrong: {meta.get('rationale','')[:90]}")
        if meta.get("misconception"): print(f"        misconception: {meta['misconception']}")
PY

# ---- 3. confirm before spending on the full run ----
echo
read -r -p "Step 3/4  Looks good? Enrich ALL ~649 questions now (≈ 8 cents)? [y/N] " ans
if [[ ! "$ans" =~ ^[Yy]$ ]]; then
  echo "Stopped. No changes made to the app. Re-run this script when ready."
  exit 0
fi

echo
echo "  Enriching Chapter 9 (full)…"
"$PY" content_pipeline/enrich_questions.py "$QB/ch09_questions.json" 9 "$QB/ch09_enriched.json"
echo "  Enriching Chapter 10 (full)…"
"$PY" content_pipeline/enrich_questions.py "$QB/ch10_questions.json" 10 "$QB/ch10_enriched.json"

# ---- 4. rebuild dataset + reseed ----
echo
echo "Step 4/4  Rebuilding dataset and re-seeding the database…"
"$PY" content_pipeline/build_biotechnology.py "$QB" "$QB/biotech_dataset.json" "$QB/biotech_seed.json"
cp "$QB/biotech_seed.json" app/db/biotech.json
"$PY" -m app.db.seed

echo
echo "✅ Done. The Biotechnology questions now have LLM rationales, misconception"
echo "   tags and tightened concept tags — reloaded into the app."
