"""LLM enrichment pass over parsed questions.

For each question it asks the model (via your configured OpenAI-compatible
endpoint) for three things that the raw question bank lacks:
  1. the best-fit concept slug (tightens the keyword tagging),
  2. a one-line rationale for each WRONG option (why it's wrong),
  3. a short misconception name where a wrong option reflects one,
plus a one-sentence explanation of the correct answer when missing.

Design for a cautious, cheap first run:
  - reads base_url / key / model from your app settings (.env)
  - resumable: skips questions already in the output file
  - cost-capped: --limit N processes only N new questions
  - writes after every batch so a crash never loses progress
  - low temperature, strict JSON, NCERT-level facts only

Usage (run locally, needs your live key in .env):
    cd Application/backend
    export PYTHONPATH=.
    # sanity-check 15 questions + see the cost first:
    python content_pipeline/enrich_questions.py \
        content_pipeline/biotechnology/ch09_questions.json 9 \
        content_pipeline/biotechnology/ch09_enriched.json --limit 15
    # then run the rest:
    python content_pipeline/enrich_questions.py \
        content_pipeline/biotechnology/ch09_questions.json 9 \
        content_pipeline/biotechnology/ch09_enriched.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.modules.ai.cost import estimate_cost_usd

CONCEPTS = {
    9: {
        "bt-principles": "Principles of Biotechnology",
        "bt-restriction-enzymes": "Restriction Enzymes",
        "bt-cloning-vectors": "Cloning Vectors",
        "bt-competent-host": "Competent Host and Gene Transfer",
        "bt-pcr": "PCR — Amplification of Gene of Interest",
        "bt-rdna-process": "Processes of Recombinant DNA Technology",
        "bt-bioreactors": "Bioreactors and Downstream Processing",
    },
    10: {
        "bt-agriculture": "Biotechnological Applications in Agriculture",
        "bt-medicine": "Biotechnological Applications in Medicine",
        "bt-transgenic-animals": "Transgenic Animals",
        "bt-gmo-overview": "Genetically Modified Organisms — Overview",
        "bt-ethics-biosafety": "Ethical Issues and Biosafety",
    },
    # Human Physiology unit (Class 11, Ch 14-19)
    14: {
        "resp-overview": "Breathing — Overview",
        "resp-organs": "Respiratory Organs & Human Respiratory System",
        "resp-breathing": "Mechanism of Breathing & Respiratory Volumes",
        "resp-gas-exchange": "Exchange of Gases",
        "resp-gas-transport": "Transport of Gases (O2 and CO2)",
        "resp-regulation": "Regulation of Respiration",
        "resp-disorders": "Disorders of the Respiratory System",
    },
    15: {
        "circ-overview": "Body Fluids & Circulation — Overview",
        "circ-blood": "Blood — Plasma & Formed Elements",
        "circ-blood-groups": "Blood Groups (ABO and Rh)",
        "circ-coagulation": "Coagulation of Blood",
        "circ-lymph": "Lymph (Tissue Fluid)",
        "circ-heart": "Human Circulatory System & the Heart",
        "circ-cardiac-cycle": "Cardiac Cycle, Heart Sounds & ECG",
        "circ-double": "Double Circulation",
        "circ-regulation": "Regulation of Cardiac Activity",
        "circ-disorders": "Disorders of the Circulatory System",
    },
    16: {
        "exc-overview": "Excretion & Nitrogenous Wastes",
        "exc-system": "Human Excretory System",
        "exc-urine-formation": "Urine Formation",
        "exc-tubule": "Function of the Tubules",
        "exc-concentration": "Mechanism of Concentration of the Filtrate",
        "exc-regulation": "Regulation of Kidney Function",
        "exc-micturition": "Micturition",
        "exc-other-organs": "Role of Other Organs in Excretion",
        "exc-disorders": "Disorders of the Excretory System",
    },
    17: {
        "loco-overview": "Locomotion & Movement — Types",
        "loco-movement-types": "Types of Movement",
        "loco-muscle": "Muscle & Contractile Proteins",
        "loco-contraction": "Mechanism of Muscle Contraction",
        "loco-skeleton": "Skeletal System",
        "loco-joints": "Joints",
        "loco-disorders": "Disorders of Muscular & Skeletal System",
    },
    18: {
        "neuro-overview": "Neural Control — Overview",
        "neuro-system": "Human Neural System",
        "neuro-neuron": "Neuron as Structural & Functional Unit",
        "neuro-impulse": "Generation & Conduction of Nerve Impulse",
        "neuro-synapse": "Transmission of Impulses (Synapse)",
        "neuro-brain": "Central Neural System — The Brain",
    },
    19: {
        "endo-overview": "Chemical Coordination — Overview",
        "endo-intro": "Endocrine Glands & Hormones",
        "endo-hypothalamus-pituitary": "Hypothalamus & Pituitary Gland",
        "endo-pineal-thymus": "Pineal Gland & Thymus",
        "endo-thyroid-parathyroid": "Thyroid & Parathyroid Glands",
        "endo-adrenal": "Adrenal Gland",
        "endo-pancreas": "Pancreas as an Endocrine Gland",
        "endo-gonads": "Gonadal Hormones (Testis & Ovary)",
        "endo-other": "Hormones of Heart, Kidney & Gut",
        "endo-hormone-action": "Mechanism of Hormone Action",
    },
}

SYSTEM = (
    "You are an expert NEET Biology teacher. "
    "You are given a multiple-choice question, its four options, and the correct answer. "
    "Return STRICT JSON only. Use well-established NCERT-level facts. Be concise."
)


def build_user_prompt(rec: dict, concept_map: dict[str, str]) -> str:
    opts = "\n".join(f"  {k.upper()}) {rec['options'][k]}" for k in "abcd")
    concepts = "\n".join(f"  - {slug}: {title}" for slug, title in concept_map.items())
    return (
        f"Question: {rec['stem']}\n{opts}\n"
        f"Correct answer: {rec['answer_letter'].upper()}) {rec['answer_text']}\n\n"
        f"Allowed concept slugs:\n{concepts}\n\n"
        "Return JSON with this exact shape:\n"
        "{\n"
        '  "concept": "<one slug from the list that best fits>",\n'
        '  "explanation": "<one sentence explaining why the correct answer is right>",\n'
        '  "wrong_options": {\n'
        '     "<LETTER>": {"rationale": "<why this option is wrong, one sentence>",\n'
        '                   "misconception": "<short name of the misconception, or empty string>"},\n'
        "     ... one entry for EACH incorrect option ...\n"
        "  }\n"
        "}"
    )


def call_llm(client: httpx.Client, base_url: str, key: str, model: str, rec: dict, cmap: dict):
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_user_prompt(rec, cmap)},
        ],
    }
    r = client.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json=payload,
        timeout=60,
    )
    r.raise_for_status()
    data = r.json()
    content = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    return json.loads(content), usage


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("questions_json")
    ap.add_argument("chapter", type=int, help="chapter number (must exist in CONCEPTS)")
    ap.add_argument("out_json")
    ap.add_argument("--limit", type=int, default=0, help="max NEW questions to process (0 = all)")
    ap.add_argument("--model", default=None, help="override model (default: tutor prompt model)")
    args = ap.parse_args()

    settings = get_settings()
    if settings.ai_provider != "openai" or settings.llm_api_key in ("", "change-me"):
        sys.exit("AI_PROVIDER must be 'openai' and LLM_API_KEY must be set in .env to run enrichment.")
    base_url = settings.litellm_base_url.rstrip("/")
    key = settings.llm_api_key
    from app.modules.ai.prompts.tutor import TUTOR_PROMPT

    model = args.model or TUTOR_PROMPT.model

    if args.chapter not in CONCEPTS:
        sys.exit(f"Unknown chapter {args.chapter}. Known chapters: {sorted(CONCEPTS)}")
    cmap = CONCEPTS[args.chapter]
    recs = [r for r in json.load(open(args.questions_json)) if r["usable"]]
    out_path = Path(args.out_json)
    done = json.loads(out_path.read_text()) if out_path.exists() else {}

    todo = [r for r in recs if str(r["number"]) not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"chapter {args.chapter}: {len(recs)} usable, {len(done)} already enriched, processing {len(todo)}")
    print(f"model: {model}\n")

    total_cost = 0.0
    t0 = time.time()
    with httpx.Client() as client:
        for i, rec in enumerate(todo, 1):
            try:
                result, usage = call_llm(client, base_url, key, model, rec, cmap)
            except Exception as exc:  # noqa: BLE001
                print(f"  ! Q{rec['number']} failed: {exc}")
                continue
            if result.get("concept") not in cmap:
                result["concept"] = None  # keep keyword tag if model returned junk
            done[str(rec["number"])] = result
            cost = estimate_cost_usd(model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
            total_cost += cost
            if i % 20 == 0 or i == len(todo):
                out_path.write_text(json.dumps(done, ensure_ascii=False, indent=2))
                print(f"  {i}/{len(todo)} done  |  running cost ${total_cost:.4f}")
    out_path.write_text(json.dumps(done, ensure_ascii=False, indent=2))
    print(f"\nDONE. enriched {len(done)} total. batch cost ${total_cost:.4f} in {round(time.time()-t0)}s")
    print(f"wrote: {out_path}")


if __name__ == "__main__":
    main()
