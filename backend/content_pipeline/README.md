# Content Pipeline

Turns NEET question-bank + textbook PDFs into the app's structured seed content.
Built and validated on the **Biotechnology** unit (Class 12, Ch 9 & 10) as the
first vertical slice; the same two scripts run on any other unit.

## What it produced (Biotechnology)

- **649 usable MCQs** (Ch 9: 313, Ch 10: 336) — 100% answer-keyed, 461 with explanations
- **12 concepts** across the two chapters, each with objectives, a summary, prerequisites and an NCERT grounding passage (cited by the tutor)
- A **45-question Biotechnology unit mock**
- Difficulty spread: 142 easy / 319 medium / 86 hard / 102 NEET-level

All of it loads through the normal seed with no schema changes.

## The two steps

### 1. Parse the question-bank PDF → structured questions
```bash
cd Application/backend
python content_pipeline/import_question_bank.py \
  "<path to>/09 - Biotechnology - Principles and Processes.pdf" \
  content_pipeline/biotechnology/ch09_questions.json
```
Handles the NEET QB layout (questions section + compact ANSWER KEY grid +
HINTS AND SOLUTIONS), normalises styled-unicode text, and flags/excludes
figure-dependent and duplicate questions. Prints a validation report.

### 2. Tag questions to concepts + difficulty → app-ready dataset
```bash
python content_pipeline/build_biotechnology.py \
  content_pipeline/biotechnology \
  content_pipeline/biotechnology/biotech_dataset.json \
  content_pipeline/biotechnology/biotech_seed.json
```
Defines the concept taxonomy (summaries, objectives, keywords, grounding text)
in `build_biotechnology.py`, tags every usable question to a concept by keyword match
(with an honest per-chapter overview bucket for general questions), infers a
difficulty band, and applies a small rule-based misconception layer.

Then the seed-ready JSON is copied to `app/db/biotech.json`, loaded by
`app/db/biotechnology_seed_data.py`, and merged into `SYLLABUS` / `NCERT_TEXT` in
`app/db/seed_data.py`. Running `python -m app.db.seed` loads the whole unit.

## Files

```
content_pipeline/
  import_question_bank.py     # step 1 — PDF -> questions JSON (reusable)
  build_biotechnology.py            # step 2 — questions -> concept-tagged dataset
  biotechnology/
    ch09_questions.json       # parsed questions (raw structured)
    ch10_questions.json
    biotech_dataset.json      # canonical dataset (concepts + questions + keywords)
    biotech_seed.json         # seed-ready (also copied to app/db/biotech.json)
```

## Adding another unit

1. Run step 1 on that unit's question-bank PDFs.
2. Add the unit's concept taxonomy (keywords, grounding, objectives) in a copy of
   `build_biotechnology.py`, run step 2.
3. Copy the seed JSON into `app/db/`, point a loader at it, extend `SYLLABUS`.
4. `python -m app.db.seed`.

## Step 3 (optional, needs live LLM key) — enrich with the model

`enrich_questions.py` calls your configured OpenAI-compatible endpoint to add,
per question: a tightened concept tag, a one-line rationale for each wrong
option, and a misconception name where one applies. `build_biotechnology.py`
automatically uses `chNN_enriched.json` when present.

```bash
cd Application/backend
export PYTHONPATH=.

# 0. make sure .env has AI_PROVIDER=openai and a real LLM_API_KEY

# 1. small test first — 15 questions, check quality + cost printed at the end
python content_pipeline/enrich_questions.py \
    content_pipeline/biotechnology/ch09_questions.json 9 \
    content_pipeline/biotechnology/ch09_enriched.json --limit 15

# 2. full runs (resumable; re-run to continue if interrupted)
python content_pipeline/enrich_questions.py \
    content_pipeline/biotechnology/ch09_questions.json 9 \
    content_pipeline/biotechnology/ch09_enriched.json
python content_pipeline/enrich_questions.py \
    content_pipeline/biotechnology/ch10_questions.json 10 \
    content_pipeline/biotechnology/ch10_enriched.json

# 3. rebuild the dataset (now picks up the enrichment) and re-seed
python content_pipeline/build_biotechnology.py content_pipeline/biotechnology \
    content_pipeline/biotechnology/biotech_dataset.json \
    content_pipeline/biotechnology/biotech_seed.json
cp content_pipeline/biotechnology/biotech_seed.json app/db/biotech.json
python -m app.db.seed
```

Estimated cost: a few cents for all ~649 questions on `gpt-4o-mini`
(each call is small; the script prints running cost as it goes).

## Still-open follow-ups

- **Figure questions**: ~20 image-dependent questions were excluded; they need
  the figures captured to be usable.
- **Missing chapter QBs** (if expanding the unit later): none for Biotechnology —
  both chapters are complete.
