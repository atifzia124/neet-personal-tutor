"""Turn the parsed Biotechnology question JSON into an app-ready seed dataset:
concepts (with objectives, summaries, grounding text), every usable question
tagged to a concept + inferred difficulty, plus a small rule-based misconception
layer. Emits biotech_dataset.json (canonical) and biotechnology.json (seed-ready).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

QB_DIR = sys.argv[1]  # content_pipeline/biotechnology
OUT_CANON = sys.argv[2]
OUT_SEED = sys.argv[3]

# ------------------------------------------------------------------ taxonomy
# Each concept: slug, title, summary, difficulty(1-5), minutes, objectives,
# prereqs, keywords (for tagging), grounding paragraph.
CH9 = {
    "class": "class_12",
    "title": "Biotechnology: Principles and Processes",
    "slug": "biotechnology-principles-and-processes",
    "number": 9,
    "concepts": [
        {
            "slug": "bt-principles",
            "title": "Principles of Biotechnology",
            "summary": "Modern biotechnology rests on two core techniques: genetic engineering (altering the genetic material via recombinant DNA technology) and maintaining a sterile ambience in chemical engineering for large-scale production of biotechnological products.",
            "difficulty": 2, "minutes": 20, "prereqs": [],
            "objectives": [("State the two core techniques underlying modern biotechnology", "understand"),
                           ("Outline the three key steps in genetically modifying an organism", "understand")],
            "keywords": ["principle", "genetic engineering", "recombinant dna technology", "chemical engineering",
                         "sterile", "ambience", "foreign dna", "three basic steps", "biotechnology is", "rdna technology"],
            "grounding": ("Principles of Biotechnology\n\nAmong many, the two core techniques that enabled modern "
                          "biotechnology are: (i) genetic engineering — techniques to alter the chemistry of genetic "
                          "material (DNA and RNA) to introduce these into host organisms and thus change the phenotype "
                          "of the host organism; and (ii) maintenance of sterile (microbial contamination-free) ambience "
                          "in chemical engineering processes to enable growth of only the desired microbe/eukaryotic cell "
                          "in large quantities for the manufacture of products like antibiotics, vaccines and enzymes."),
        },
        {
            "slug": "bt-restriction-enzymes",
            "title": "Restriction Enzymes",
            "summary": "Restriction endonucleases are the 'molecular scissors' of genetic engineering. They recognise specific palindromic sequences in double-stranded DNA and cut the backbone at defined positions, leaving sticky ends that help join DNA fragments.",
            "difficulty": 3, "minutes": 30, "prereqs": ["bt-principles"],
            "objectives": [("Explain how restriction enzymes recognise and cut DNA", "understand"),
                           ("Distinguish exonucleases from endonucleases and describe sticky ends", "analyze")],
            "keywords": ["restriction", "endonuclease", "exonuclease", "ecori", "eco ri", "hind", "bam", "palindrome",
                         "palindromic", "sticky end", "molecular scissor", "recognition sequence", "cleav", "nuclease"],
            "grounding": ("Restriction Enzymes\n\nIn 1963, two enzymes restricting bacteriophage growth in E. coli were "
                          "isolated; one added methyl groups to DNA while the other cut DNA — the latter was the first "
                          "restriction endonuclease, Hind II. Restriction endonucleases recognise a specific palindromic "
                          "nucleotide sequence and cut DNA at a point a little away from the centre of the sequence between "
                          "the same two bases on opposite strands. This leaves single-stranded overhanging 'sticky ends' "
                          "that can form hydrogen bonds with complementary ends, allowing DNA ligase to join fragments."),
            "misconceptions": [("bt-restriction-cuts-rna",
                                 "Believing restriction endonucleases cut RNA or single-stranded DNA rather than double-stranded DNA",
                                 lambda s, o, e: ("restrict" in (s + e).lower()) and ("rna" in o.lower() or "single" in o.lower()))],
        },
        {
            "slug": "bt-cloning-vectors",
            "title": "Cloning Vectors",
            "summary": "Vectors carry foreign DNA into a host and replicate it. A good vector needs an origin of replication (ori), a selectable marker, cloning sites, and a small size. Examples include pBR322, the Ti plasmid of Agrobacterium, cosmids and bacteriophages.",
            "difficulty": 3, "minutes": 30, "prereqs": ["bt-restriction-enzymes"],
            "objectives": [("List the features that make a plasmid a good cloning vector", "understand"),
                           ("Explain insertional inactivation as a selection method", "analyze")],
            "keywords": ["vector", "plasmid", "ori ", "origin of replication", "selectable marker", "pbr322", "pbr 322",
                         "ti plasmid", "cosmid", "bacteriophage", "agrobacterium", "insertional inactivation",
                         "cloning site", "antibiotic resistance", "shuttle"],
            "grounding": ("Cloning Vectors\n\nA cloning vector needs: an origin of replication (ori), a sequence from which "
                          "replication starts and which controls copy number; a selectable marker (e.g. antibiotic "
                          "resistance genes) that helps identify and eliminate non-transformants and selectively permit "
                          "the growth of transformants; and cloning sites — recognition sites for restriction enzymes. "
                          "pBR322 is a widely used E. coli cloning vector; the Ti plasmid of Agrobacterium tumefaciens is "
                          "used to deliver genes into plants."),
            "misconceptions": [("bt-plasmid-linear",
                                 "Thinking a plasmid is a linear DNA molecule rather than a small circular extrachromosomal DNA",
                                 lambda s, o, e: "plasmid" in (s + e).lower() and "linear" in o.lower())],
        },
        {
            "slug": "bt-competent-host",
            "title": "Competent Host and Gene Transfer",
            "summary": "Since DNA is hydrophilic and cannot cross the cell membrane, host cells are made 'competent' (e.g. with divalent calcium and a heat-shock) to take up recombinant DNA. Other methods include micro-injection, biolistics (gene gun) and disarmed pathogen vectors.",
            "difficulty": 3, "minutes": 25, "prereqs": ["bt-cloning-vectors"],
            "objectives": [("Explain why and how a host cell is made competent", "understand"),
                           ("Compare methods of introducing recombinant DNA into a host", "analyze")],
            "keywords": ["competent", "transformation", "calcium", "cacl", "heat shock", "micro-injection", "microinjection",
                         "gene gun", "biolistic", "disarmed", "host cell", "uptake", "membrane"],
            "grounding": ("Competent Host for Transformation\n\nDNA is a hydrophilic molecule and cannot pass through cell "
                          "membranes. Bacterial cells are made 'competent' to take up DNA by treating them with a specific "
                          "concentration of a divalent cation such as calcium, which increases the efficiency with which "
                          "DNA enters through pores in the cell wall. Recombinant DNA can then be forced in by incubating "
                          "the cells on ice, a brief heat-shock at 42 °C, and putting them back on ice. Other methods "
                          "include micro-injection and biolistics (the gene gun)."),
        },
        {
            "slug": "bt-pcr",
            "title": "PCR — Amplification of Gene of Interest",
            "summary": "The Polymerase Chain Reaction makes millions of copies of a target DNA in vitro using primers and the thermostable Taq polymerase (from Thermus aquaticus). Each cycle has three steps: denaturation, annealing (primer binding) and extension.",
            "difficulty": 3, "minutes": 30, "prereqs": ["bt-restriction-enzymes"],
            "objectives": [("Describe the three steps of a PCR cycle", "understand"),
                           ("Explain why a thermostable polymerase is required", "analyze")],
            "keywords": ["pcr", "polymerase chain reaction", "taq", "thermus aquaticus", "denaturation", "annealing",
                         "extension", "primer", "amplif", "mullis", "thermostable", "thermophilic", "in vitro"],
            "grounding": ("Polymerase Chain Reaction (PCR)\n\nIn PCR, multiple copies of the gene of interest are "
                          "synthesised in vitro using two sets of primers and the enzyme DNA polymerase. The enzyme "
                          "extends the primers using the nucleotides provided in the reaction and the genomic DNA as "
                          "template. Each cycle has three steps — denaturation (strand separation by heat), annealing "
                          "(primers base-pair with the template) and extension. A thermostable DNA polymerase (Taq "
                          "polymerase, isolated from the bacterium Thermus aquaticus) is used because it remains active "
                          "during the high-temperature denaturation step."),
            "misconceptions": [("bt-pcr-amplifies-protein",
                                 "Believing PCR amplifies protein/amino acids rather than DNA",
                                 lambda s, o, e: "pcr" in (s + e).lower() and ("protein" in o.lower() or "amino acid" in o.lower()))],
        },
        {
            "slug": "bt-rdna-process",
            "title": "Processes of Recombinant DNA Technology",
            "summary": "Making recombinant DNA involves isolating genetic material (freed by lysing cells with enzymes like lysozyme), cutting it with restriction enzymes, joining fragments with DNA ligase, separating fragments by gel electrophoresis, and cloning the gene in a host.",
            "difficulty": 2, "minutes": 30, "prereqs": ["bt-cloning-vectors"],
            "objectives": [("Sequence the steps of recombinant DNA technology", "apply"),
                           ("Explain the role of gel electrophoresis and DNA ligase", "understand")],
            "keywords": ["isolation", "lysis", "lysozyme", "cellulase", "ligase", "ligation", "gel electrophoresis",
                         "electrophoresis", "ethidium bromide", "agarose", "recombinant dna", "gene cloning",
                         "spooling", "elution", "fragment"],
            "grounding": ("Processes of Recombinant DNA Technology\n\nThe steps are: isolation of the genetic material "
                          "(DNA), which is freed by treating cells with enzymes such as lysozyme (bacteria), cellulase "
                          "(plants) or chitinase (fungi) and precipitated with chilled ethanol; cutting the DNA at "
                          "specific locations with restriction enzymes; separation and isolation of DNA fragments by "
                          "agarose gel electrophoresis, where fragments move towards the anode and are visualised as "
                          "bands after staining with ethidium bromide under UV; and joining (ligation) of the target DNA "
                          "into a vector using DNA ligase to form recombinant DNA."),
        },
        {
            "slug": "bt-bioreactors",
            "title": "Bioreactors and Downstream Processing",
            "summary": "Bioreactors provide the optimal conditions (temperature, pH, oxygen, substrate) to convert raw materials into products on a large scale (100–1000 L). Stirred-tank and sparged bioreactors are common. After production, downstream processing separates, purifies and formulates the product.",
            "difficulty": 2, "minutes": 25, "prereqs": ["bt-rdna-process"],
            "objectives": [("Describe the function and types of a bioreactor", "understand"),
                           ("Outline the steps of downstream processing", "understand")],
            "keywords": ["bioreactor", "stirred tank", "stirred-tank", "sparged", "downstream", "purification",
                         "formulation", "large scale", "agitator", "impeller", "fermentation", "vessel", "product"],
            "grounding": ("Bioreactors and Downstream Processing\n\nBioreactors are vessels in which raw materials are "
                          "biologically converted into specific products by microbes, plant or animal cells or their "
                          "enzymes. Large-scale production (100–1000 litres) is carried out in bioreactors that provide "
                          "optimum growth conditions (temperature, pH, substrate, vitamins, oxygen, salts). The commonly "
                          "used stirred-tank bioreactor has an agitator system, an oxygen delivery system, a foam control "
                          "and temperature/pH control. After the product is formed it undergoes downstream processing — "
                          "separation and purification — before being formulated and subjected to quality control."),
        },
    ],
}

CH10 = {
    "class": "class_12",
    "title": "Biotechnology and its Applications",
    "slug": "biotechnology-and-its-applications",
    "number": 10,
    "concepts": [
        {
            "slug": "bt-agriculture",
            "title": "Biotechnological Applications in Agriculture",
            "summary": "Genetically modified crops improve yield and resistance. Bt crops (e.g. Bt cotton) carry cry genes from Bacillus thuringiensis whose protein toxin kills specific insects; RNA interference (RNAi) is used to make plants nematode-resistant.",
            "difficulty": 3, "minutes": 30, "prereqs": [],
            "objectives": [("Explain how Bt toxin confers pest resistance", "understand"),
                           ("Describe RNAi-based crop protection", "analyze")],
            "keywords": ["bt cotton", "bt toxin", "bt brinjal", "bt crop", "cry", "cry1a", "bacillus thuringiensis",
                         "pest resistant", "pest-resistant", "insect resistant", "insecticid", "pesticide", "rnai",
                         "rna interference", "nematode", "meloidogyne", "gm crop", "genetically modified crop",
                         "transgenic plant", "transgenic crop", "golden rice", "flavr savr", "agriculture", "biofortif",
                         "herbicide", "glyphosate", "drought", "abiotic stress", "crop", "tobacco", "protoxin", "midgut"],
            "grounding": ("Biotechnological Applications in Agriculture\n\nBt toxin is produced by a bacterium, Bacillus "
                          "thuringiensis. Bt toxin genes (cry genes) were isolated and incorporated into crops such as "
                          "Bt cotton to provide resistance to insect pests. The Bt protein exists as inactive protoxins; "
                          "once ingested by an insect, the alkaline pH of the gut solubilises and activates the toxin, "
                          "which binds to the midgut epithelium and creates pores, causing cell swelling, lysis and death "
                          "of the insect. RNA interference (RNAi) — silencing of a specific mRNA by a complementary dsRNA "
                          "— has been used to protect plants from nematodes such as Meloidogyne incognita."),
            "misconceptions": [("bt-toxin-active-in-bacterium",
                                 "Thinking the Bt toxin is active (kills) inside the bacterium, rather than existing as an inactive protoxin activated in the insect gut",
                                 lambda s, o, e: "bt" in (s + e).lower() and "toxin" in (s + e).lower() and ("bacteri" in o.lower() and "inactive" not in o.lower() and "protoxin" not in o.lower() and "kill" in o.lower()))],
        },
        {
            "slug": "bt-medicine",
            "title": "Biotechnological Applications in Medicine",
            "summary": "Recombinant therapeutics include genetically engineered insulin (humulin — two chains A and B joined by disulphide bonds, made by Eli Lilly). Gene therapy corrects defective genes (e.g. ADA deficiency), and molecular diagnosis (PCR, ELISA) detects pathogens early.",
            "difficulty": 3, "minutes": 30, "prereqs": [],
            "objectives": [("Explain how recombinant human insulin is produced", "understand"),
                           ("Describe gene therapy for ADA deficiency and molecular diagnosis", "analyze")],
            "keywords": ["insulin", "humulin", "eli lilly", "proinsulin", "a chain", "b chain", "disulphide", "c-peptide",
                         "c peptide", "gene therapy", "ada ", "adenosine deaminase", "scid", "elisa", "molecular diagnosis",
                         "diagnostic", "diagnosis", "therapeutic", "vaccine", "antibody", "monoclonal", "interferon",
                         "clotting factor", "growth hormone", "pathogen", "probe", "autoradiograph", "hepatitis",
                         "hiv", "cancer", "recombinant vaccine", "gene therapy"],
            "grounding": ("Genetically Engineered Insulin\n\nInsulin consists of two short polypeptide chains: chain A and "
                          "chain B, linked together by disulphide bridges. In mammals, insulin is synthesised as a "
                          "prohormone (pro-insulin) that contains an extra stretch called the C-peptide, which is removed "
                          "during maturation. In 1983 Eli Lilly prepared two DNA sequences corresponding to chains A and B "
                          "of human insulin and introduced them into E. coli to produce the chains, which were then "
                          "combined by creating disulphide bonds to form human insulin (humulin). Gene therapy corrects a "
                          "defective gene — the first was given to a child with adenosine deaminase (ADA) deficiency."),
            "misconceptions": [("bt-mature-insulin-has-cpeptide",
                                 "Believing mature/secreted insulin retains the C-peptide (it is actually removed from pro-insulin during maturation)",
                                 lambda s, o, e: "insulin" in (s + e).lower() and "c-peptide" in o.lower().replace(" ", "-"))],
        },
        {
            "slug": "bt-transgenic-animals",
            "title": "Transgenic Animals",
            "summary": "Transgenic animals have a foreign gene deliberately introduced into their genome. They are used to study gene regulation and disease, to produce useful biological products (e.g. the cow Rosie produced human-protein-enriched milk), and to test vaccine safety.",
            "difficulty": 2, "minutes": 20, "prereqs": [],
            "objectives": [("Define a transgenic animal and give examples", "understand"),
                           ("List the purposes for which transgenic animals are produced", "understand")],
            "keywords": ["rosie", "alpha-lactalbumin", "transgenic animal", "transgenic mice", "transgenic mouse",
                         "transgenic cow", "transgenic rat", "transgenic rabbit", "transgenic sheep", "transgenic pig",
                         "enriched milk", "vaccine safety", "chemical safety", "biological product"],
            "grounding": ("Transgenic Animals\n\nAnimals that have had their DNA manipulated to possess and express an "
                          "extra (foreign) gene are known as transgenic animals. Transgenic mice, rats, rabbits, pigs, "
                          "sheep, cows and fish have been produced. They are used to study how genes are regulated and how "
                          "they affect normal functions and development; to study diseases; to produce biological products "
                          "(the transgenic cow Rosie produced human-protein-enriched milk containing alpha-lactalbumin); "
                          "and for testing the safety of vaccines and chemicals."),
        },
        {
            "slug": "bt-gmo-overview",
            "title": "Genetically Modified Organisms — Overview",
            "summary": "A genetically modified organism (GMO) is a plant, animal, fungus or bacterium whose genes have been altered by manipulation. GM has been used to make crops more tolerant to stresses, reduce post-harvest losses, use minerals efficiently, and create tailor-made organisms and useful biological products.",
            "difficulty": 2, "minutes": 15, "prereqs": [],
            "objectives": [("Define a genetically modified organism", "remember"),
                           ("List broad benefits of genetic modification", "understand")],
            "keywords": ["genetically modified organism", "gmo", "genetically modified", "genetic modification",
                         "modified organism", "gm plant", "gm animal", "application of biotechnology", "tailor-made"],
            "grounding": ("Genetically Modified Organisms\n\nPlants, bacteria, fungi and animals whose genes have been "
                          "altered by manipulation are called Genetically Modified Organisms (GMOs). Genetic modification "
                          "has been used to: make crops more tolerant to abiotic stresses (cold, drought, salt, heat); "
                          "reduce reliance on chemical pesticides (pest-resistant crops); help reduce post-harvest losses; "
                          "increase efficiency of mineral usage by plants; enhance nutritional value of food (e.g. "
                          "vitamin-A enriched rice); and to create tailor-made organisms that provide useful biological "
                          "products such as pharmaceuticals."),
        },
        {
            "slug": "bt-ethics-biosafety",
            "title": "Ethical Issues and Biosafety",
            "summary": "Genetic modification raises ethical and biosafety concerns. In India, the GEAC (Genetic Engineering Approval Committee) evaluates GM research and safety. Biopiracy is the exploitation of bio-resources without authorisation or fair compensation (e.g. Basmati, neem, turmeric patents).",
            "difficulty": 2, "minutes": 20, "prereqs": [],
            "objectives": [("Explain the role of GEAC", "understand"),
                           ("Define biopiracy and give examples", "understand")],
            "keywords": ["geac", "genetic engineering approval", "ethical", "ethics", "biopiracy", "patent", "basmati",
                         "neem", "turmeric", "biosafety", "protection of plant varieties", "farmers rights", "gm organism"],
            "grounding": ("Ethical Issues and Biosafety\n\nThe manipulation of living organisms raises ethical concerns, "
                          "and there is a need to evaluate the safety of introducing genetically modified organisms. In "
                          "India, the Genetic Engineering Approval Committee (GEAC) makes decisions regarding the validity "
                          "of GM research and the safety of introducing GM organisms for public services. Biopiracy is the "
                          "use of bio-resources by multinational companies and organisations without proper authorisation "
                          "from the countries and people concerned and without compensatory payment — for example, patents "
                          "sought on Basmati rice, neem and turmeric derived from traditional knowledge."),
        },
    ],
}

CH9["fallback"] = "bt-rdna-process"      # general rDNA process/overview
CH10["fallback"] = "bt-gmo-overview"      # honest catch-all for general questions
CHAPTERS = [CH9, CH10]


def infer_difficulty(stem: str, opts: list[str]) -> str:
    s = stem.lower()
    joined = " ".join(opts)
    has_roman = any(re.search(r"\b(I{1,3}|IV|V)\b", o) for o in opts)
    is_tf = any(o.strip().lower() in ("true", "false") for o in opts)
    is_assertion = "assertion" in s or ("reason" in s and "reason (r)" in s) or " (a)" in s and " (r)" in s
    is_statement = "statement" in s or "following is correct" in s or "consider the following" in s
    has_number = bool(re.search(r"\d", stem)) and bool(re.search(r"\d", joined))
    stem_len = len(stem)
    avg_opt_words = sum(len(o.split()) for o in opts) / max(1, len(opts))
    if is_assertion or has_roman or is_statement:
        return "neet_level"
    if is_tf or stem_len > 140 or avg_opt_words > 7 or has_number and stem_len > 90:
        return "hard"
    if stem_len < 62 and avg_opt_words <= 3:
        return "easy"
    return "medium"


def tag_concept(concepts: list[dict], text: str, fallback: str) -> tuple[str, bool]:
    scores = {}
    for c in concepts:
        scores[c["slug"]] = sum(text.count(k) for k in c["keywords"])
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return fallback, True
    return best, False


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return "bt-" + s[:40] if s else None


def main():
    dist = Counter()
    diff_dist = Counter()
    mis_audit = []
    fallback_count = 0
    enrich_used = 0
    for ch in CHAPTERS:
        fname = "ch09_questions.json" if ch["number"] == 9 else "ch10_questions.json"
        recs = json.load(open(f"{QB_DIR}/{fname}"))
        # optional LLM enrichment (from enrich_questions.py)
        efile = Path(f"{QB_DIR}/ch{ch['number']:02d}_enriched.json")
        enrich = json.loads(efile.read_text()) if efile.exists() else {}
        valid_slugs = {c["slug"] for c in ch["concepts"]}
        usable = [r for r in recs if r["usable"]]
        by_slug: dict[str, list] = {c["slug"]: [] for c in ch["concepts"]}
        # misconception rules per concept
        mis_rules = {c["slug"]: c.get("misconceptions", []) for c in ch["concepts"]}
        for r in usable:
            opts = [r["options"][k] for k in "abcd"]
            text = (r["stem"] + " " + " ".join(opts) + " " + (r["explanation"] or "")).lower()
            slug, was_fallback = tag_concept(ch["concepts"], text, ch["fallback"])
            enr = enrich.get(str(r["number"]))
            # LLM enrichment overrides the keyword concept tag when valid
            if enr and enr.get("concept") in valid_slugs:
                slug = enr["concept"]
                enrich_used += 1
            elif was_fallback:
                fallback_count += 1
            diff = infer_difficulty(r["stem"], opts)
            ans = r["answer_letter"]
            expl = (enr.get("explanation") if enr else None) or r["explanation"] \
                or f"The correct answer is: {r['answer_text']}."
            enr_wrong = (enr or {}).get("wrong_options", {})
            # build options with optional rationale + misconception on wrong answers
            option_tuples = []
            for k in "abcd":
                is_correct = (k == ans)
                rationale = None
                mis_slug = None
                if not is_correct:
                    meta = enr_wrong.get(k.upper()) or enr_wrong.get(k)
                    if meta:  # from LLM enrichment
                        rationale = meta.get("rationale") or None
                        mname = (meta.get("misconception") or "").strip()
                        if mname:
                            mis_slug = _slug(mname)
                            mis_audit.append((slug, r["number"], mname[:40], mis_slug))
                    else:  # fall back to rule-based misconceptions
                        for mslug, mdesc, rule in mis_rules[slug]:
                            try:
                                if rule(r["stem"], r["options"][k], r["explanation"] or ""):
                                    mis_slug = mslug
                                    mis_audit.append((slug, r["number"], r["options"][k][:40], mslug))
                                    break
                            except Exception:
                                pass
                option_tuples.append([r["options"][k], is_correct, rationale, mis_slug])
            by_slug[slug].append({
                "difficulty": diff, "stem": r["stem"], "options": option_tuples,
                "explanation": expl, "common_mistakes": None,
                "source": f"NEET QB {ch['slug']} Q{r['number']}",
            })
            dist[slug] += 1
            diff_dist[diff] += 1
        # attach questions to concepts
        for c in ch["concepts"]:
            c["questions"] = by_slug[c["slug"]]

    # canonical dataset (drop the non-serialisable misconception rule lambdas)
    canon = []
    for ch in CHAPTERS:
        cc = {k: v for k, v in ch.items() if k != "concepts"}
        cc["concepts"] = [{k: v for k, v in c.items() if k != "misconceptions"} for c in ch["concepts"]]
        canon.append(cc)
    json.dump(canon, open(OUT_CANON, "w"), ensure_ascii=False, indent=2)

    # seed-ready: strip keywords/misconception-rules; separate ncert_text
    ncert = {}
    seed_chapters = []
    for ch in CHAPTERS:
        sc = {k: ch[k] for k in ("class", "title", "slug", "number")}
        sc["concepts"] = []
        for c in ch["concepts"]:
            ncert[c["slug"]] = c["grounding"]
            sc["concepts"].append({
                "slug": c["slug"], "title": c["title"], "summary": c["summary"],
                "difficulty": c["difficulty"], "minutes": c["minutes"],
                "objectives": c["objectives"], "prereqs": c["prereqs"],
                "questions": c["questions"],
            })
        seed_chapters.append(sc)
    json.dump({"chapters": seed_chapters, "ncert_text": ncert},
              open(OUT_SEED, "w"), ensure_ascii=False, indent=2)

    # ------- report -------
    print("QUESTION DISTRIBUTION BY CONCEPT")
    for ch in CHAPTERS:
        print(f"\n  {ch['title']}")
        for c in ch["concepts"]:
            print(f"    {len(c['questions']):3d}  {c['slug']}")
    print("\nDIFFICULTY SPREAD:", dict(diff_dist))
    total = sum(dist.values())
    print(f"TOTAL usable questions seeded: {total}")
    print(f"keyword-matched: {total - fallback_count}  |  fallback-bucketed: {fallback_count} "
          f"({round(100*fallback_count/max(1,total))}%)")
    print(f"LLM-enriched concept tags: {enrich_used}")
    print(f"\nMISCONCEPTION TAGS (rule-based, {len(mis_audit)} total) — sample:")
    for row in mis_audit[:12]:
        print("   ", row)


if __name__ == "__main__":
    main()
