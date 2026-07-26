"""Human Physiology unit (Class 11, Ch 14-19) — questions -> concept-tagged dataset.

Mirrors build_biotechnology.py (the Biotechnology builder) but for the 6-chapter
Human Physiology unit. Concept grounding passages are auto-derived from the
reader blocks (reading_data/human_physiology) so the tutor cites real NCERT
wording instead of hand-written text.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/build_human_physiology.py \
        content_pipeline/human_physiology \
        content_pipeline/human_physiology/hp_dataset.json \
        content_pipeline/human_physiology/hp_seed.json
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

QB_DIR = sys.argv[1]
OUT_CANON = sys.argv[2]
OUT_SEED = sys.argv[3]
BLOCKS_DIR = Path(QB_DIR)  # chNN_blocks.json live alongside chNN_questions.json


# --------------------------------------------------------------------------
# Section -> concept map (also used to tag reader blocks and pull grounding)
# --------------------------------------------------------------------------
SECTION_CONCEPT: dict[int, dict[str, str]] = {
    14: {
        "14.1": "resp-organs", "14.1.1": "resp-organs",
        "14.2": "resp-breathing", "14.3": "resp-gas-exchange",
        "14.4": "resp-gas-transport", "14.4.1": "resp-gas-transport", "14.4.2": "resp-gas-transport",
        "14.5": "resp-regulation", "14.6": "resp-disorders",
    },
    15: {
        "15.1": "circ-blood", "15.1.1": "circ-blood", "15.1.2": "circ-blood",
        "15.1.3": "circ-blood-groups", "15.1.4": "circ-coagulation",
        "15.2": "circ-lymph",
        "15.3": "circ-heart", "15.3.1": "circ-heart",
        "15.3.2": "circ-cardiac-cycle", "15.3.3": "circ-cardiac-cycle",
        "15.4": "circ-double", "15.5": "circ-regulation", "15.6": "circ-disorders",
    },
    16: {
        "16.1": "exc-system", "16.2": "exc-urine-formation", "16.3": "exc-tubule",
        "16.4": "exc-concentration", "16.5": "exc-regulation", "16.6": "exc-micturition",
        "16.7": "exc-other-organs", "16.8": "exc-disorders",
    },
    17: {
        "17.1": "loco-movement-types", "17.2": "loco-muscle", "17.2.1": "loco-muscle",
        "17.2.2": "loco-contraction", "17.3": "loco-skeleton", "17.4": "loco-joints",
        "17.5": "loco-disorders",
    },
    18: {
        "18.1": "neuro-system", "18.2": "neuro-system",
        "18.3": "neuro-neuron", "18.3.1": "neuro-impulse", "18.3.2": "neuro-synapse",
        "18.4": "neuro-brain", "18.4.1": "neuro-brain", "18.4.2": "neuro-brain", "18.4.3": "neuro-brain",
    },
    19: {
        "19.1": "endo-intro",
        "19.2": "endo-intro",
        "19.2.1": "endo-hypothalamus-pituitary", "19.2.2": "endo-hypothalamus-pituitary",
        "19.2.3": "endo-pineal-thymus", "19.2.6": "endo-pineal-thymus",
        "19.2.4": "endo-thyroid-parathyroid", "19.2.5": "endo-thyroid-parathyroid",
        "19.2.7": "endo-adrenal", "19.2.8": "endo-pancreas",
        "19.2.9": "endo-gonads", "19.2.10": "endo-gonads",
        "19.3": "endo-other", "19.4": "endo-hormone-action",
    },
}


def C(slug, title, summary, diff, minutes, prereqs, objectives, keywords):
    return {
        "slug": slug, "title": title, "summary": summary, "difficulty": diff,
        "minutes": minutes, "prereqs": prereqs, "objectives": objectives,
        "keywords": keywords,
    }


CH14 = {
    "class": "class_11", "title": "Breathing and Exchange of Gases",
    "slug": "breathing-and-exchange-of-gases", "number": 14, "fallback": "resp-overview",
    "concepts": [
        C("resp-overview", "Breathing — Overview",
          "Breathing (respiration) supplies O2 for cellular oxidation of nutrients and removes the CO2 produced. The chapter covers respiratory organs, the mechanism and regulation of breathing, and gas exchange and transport.",
          1, 15, [], [("Define breathing and cellular respiration", "understand")],
          ["respiration", "breathing", "oxygen", "carbon dioxide", "gaseous exchange"]),
        C("resp-organs", "Respiratory Organs & Human Respiratory System",
          "In humans air passes through the nostrils, pharynx, larynx, trachea, bronchi and bronchioles to the alveoli — the thin, vascularised sacs where gas exchange occurs. Lungs are enclosed in double-walled pleura.",
          2, 25, ["resp-overview"],
          [("Trace the path of air through the conducting parts", "understand"),
           ("Relate alveolar structure to gas exchange", "analyze")],
          ["respiratory organ", "trachea", "bronchi", "bronchiole", "alveoli", "alveolus", "larynx",
           "pharynx", "glottis", "epiglottis", "lung", "pleura", "nostril", "conducting part", "diaphragm"]),
        C("resp-breathing", "Mechanism of Breathing & Respiratory Volumes",
          "Inspiration and expiration result from pressure gradients created by the diaphragm and intercostal muscles. Respiratory volumes and capacities (tidal volume, vital capacity, residual volume) are measured with a spirometer.",
          3, 30, ["resp-organs"],
          [("Explain how pressure changes drive inspiration and expiration", "understand"),
           ("Define and relate respiratory volumes and capacities", "apply")],
          ["inspiration", "expiration", "diaphragm", "intercostal", "pressure", "spirometer", "tidal volume",
           "vital capacity", "residual volume", "inspiratory reserve", "expiratory reserve", "respiratory volume",
           "pulmonary", "breathing rate", "functional residual"]),
        C("resp-gas-exchange", "Exchange of Gases",
          "Gases diffuse across the alveolar (respiratory) membrane down partial-pressure gradients. Solubility of CO2 and the thin diffusion membrane make exchange efficient; pO2 and pCO2 differ between alveoli, blood and tissues.",
          3, 25, ["resp-breathing"],
          [("Use partial-pressure gradients to explain diffusion of O2 and CO2", "analyze"),
           ("List factors affecting the rate of diffusion", "understand")],
          ["partial pressure", "po2", "pco2", "diffusion", "exchange of gas", "solubility", "diffusion membrane",
           "alveoli", "concentration gradient", "respiratory membrane"]),
        C("resp-gas-transport", "Transport of Gases (O2 and CO2)",
          "Oxygen is carried mainly as oxyhaemoglobin; the sigmoid O2-dissociation curve shifts with pCO2, pH and temperature. CO2 travels as bicarbonate (via carbonic anhydrase), as carbamino-haemoglobin, and dissolved in plasma.",
          3, 30, ["resp-gas-exchange"],
          [("Describe oxygen transport and interpret the dissociation curve", "analyze"),
           ("Explain the three modes of carbon dioxide transport", "understand")],
          ["oxyhaemoglobin", "oxygen dissociation", "dissociation curve", "bohr", "transport of oxygen",
           "transport of carbon dioxide", "bicarbonate", "carbamino", "carbonic anhydrase", "chloride shift",
           "haemoglobin", "haematocrit"]),
        C("resp-regulation", "Regulation of Respiration",
          "The respiratory rhythm centre in the medulla, moderated by the pneumotaxic centre in the pons and a chemosensitive area responding to CO2 and H+, adjusts breathing to the body's needs.",
          2, 20, ["resp-gas-transport"],
          [("Identify the neural centres regulating respiration", "understand"),
           ("Explain the role of CO2/H+ in respiratory control", "analyze")],
          ["respiratory centre", "rhythm centre", "medulla", "pneumotaxic", "chemosensitive", "regulation of respiration",
           "pons"]),
        C("resp-disorders", "Disorders of the Respiratory System",
          "Common respiratory disorders include asthma (inflammation and constriction of bronchi/bronchioles), emphysema (damaged alveolar walls), and occupational diseases from long-term dust exposure.",
          2, 15, ["resp-overview"],
          [("Match respiratory disorders to their causes and effects", "understand")],
          ["asthma", "emphysema", "occupational", "bronchitis", "respiratory disorder", "silicosis", "asbestosis"]),
    ],
}

CH15 = {
    "class": "class_11", "title": "Body Fluids and Circulation",
    "slug": "body-fluids-and-circulation", "number": 15, "fallback": "circ-overview",
    "concepts": [
        C("circ-overview", "Body Fluids & Circulation — Overview",
          "Blood and lymph are the fluid connective tissues that transport nutrients, gases, wastes and hormones. A closed circulatory system with a myogenic heart moves blood through arteries, veins and capillaries.",
          1, 15, [], [("State the functions of blood and lymph as circulatory fluids", "understand")],
          ["body fluid", "circulation", "blood", "lymph", "circulatory system"]),
        C("circ-blood", "Blood — Plasma & Formed Elements",
          "Blood is a fluid connective tissue of plasma (~55%, mostly water with proteins like albumin, globulin, fibrinogen) and formed elements (~45%): erythrocytes (RBCs), leucocytes (WBCs) and platelets.",
          2, 30, ["circ-overview"],
          [("Distinguish plasma from formed elements and their roles", "understand"),
           ("Compare the types of blood cells", "analyze")],
          ["plasma", "formed element", "erythrocyte", "rbc", "leucocyte", "wbc", "platelet", "thrombocyte",
           "neutrophil", "lymphocyte", "monocyte", "eosinophil", "basophil", "haemoglobin", "serum",
           "albumin", "globulin", "fibrinogen"]),
        C("circ-blood-groups", "Blood Groups (ABO and Rh)",
          "ABO grouping is based on surface antigens A/B and plasma antibodies; Rh grouping on the Rh antigen. Matching prevents agglutination in transfusion; Rh incompatibility can cause erythroblastosis foetalis.",
          3, 25, ["circ-blood"],
          [("Predict transfusion compatibility from ABO/Rh groups", "apply"),
           ("Explain Rh incompatibility and its consequence", "analyze")],
          ["blood group", "abo", "rh", "antigen", "antibody", "agglutin", "universal donor", "universal recipient",
           "erythroblastosis", "transfusion", "rhesus"]),
        C("circ-coagulation", "Coagulation of Blood",
          "Injury triggers a clotting cascade: platelets and damaged tissue release factors, prothrombin is converted to thrombin, which turns fibrinogen into fibrin threads that trap cells to form a clot. Calcium ions are essential.",
          3, 20, ["circ-blood"],
          [("Sequence the events of blood clotting", "apply"),
           ("Identify the roles of thrombin, fibrin and calcium", "understand")],
          ["coagulation", "clotting", "thrombin", "fibrin", "fibrinogen", "prothrombin", "clot", "clotting factor",
           "platelet", "heparin"]),
        C("circ-lymph", "Lymph (Tissue Fluid)",
          "Lymph is the interstitial fluid that filters from capillaries; it returns proteins and fluid to blood via lymphatic vessels, carries fats absorbed from the intestine (via lacteals), and contains lymphocytes.",
          2, 15, ["circ-overview"],
          [("Describe the formation and functions of lymph", "understand")],
          ["lymph", "tissue fluid", "lymphatic", "lacteal", "interstitial"]),
        C("circ-heart", "Human Circulatory System & the Heart",
          "The four-chambered heart, its valves (tricuspid, bicuspid, semilunar) and the conducting system (SA node the pacemaker, AV node, bundle of His, Purkinje fibres) drive the myogenic heartbeat.",
          3, 30, ["circ-overview"],
          [("Label the chambers, valves and conducting system of the heart", "understand"),
           ("Explain why the heartbeat is myogenic", "analyze")],
          ["heart", "atria", "ventricle", "auricle", "sa node", "sinoatrial", "av node", "atrioventricular",
           "pacemaker", "purkinje", "bundle of his", "valve", "tricuspid", "bicuspid", "semilunar", "septum",
           "myogenic", "circulatory system"]),
        C("circ-cardiac-cycle", "Cardiac Cycle, Heart Sounds & ECG",
          "The cardiac cycle (systole and diastole) produces the 'lub' and 'dup' sounds; stroke volume × heart rate gives cardiac output. The ECG (P, QRS, T waves) records the heart's electrical activity.",
          3, 30, ["circ-heart"],
          [("Relate the phases of the cardiac cycle to pressure and sounds", "analyze"),
           ("Interpret the P, QRS and T waves of an ECG", "apply")],
          ["cardiac cycle", "systole", "diastole", "heart sound", "lub", "dup", "stroke volume", "cardiac output",
           "ecg", "electrocardiogram", "qrs", "p wave", "t wave", "joint diastole"]),
        C("circ-double", "Double Circulation",
          "Mammals have double circulation: the pulmonary circuit carries deoxygenated blood to the lungs and back, and the systemic circuit carries oxygenated blood to the body — the two never mix.",
          2, 20, ["circ-heart"],
          [("Distinguish pulmonary from systemic circulation", "understand")],
          ["double circulation", "pulmonary circulation", "systemic circulation", "hepatic portal", "coronary",
           "deoxygenated", "oxygenated"]),
        C("circ-regulation", "Regulation of Cardiac Activity",
          "The heart is myogenic but modulated by the autonomic nervous system and hormones: sympathetic signals and adrenaline raise heart rate and output, parasympathetic signals lower them.",
          2, 15, ["circ-cardiac-cycle"],
          [("Explain neural and hormonal regulation of heart rate", "understand")],
          ["regulation of cardiac", "medulla", "sympathetic", "parasympathetic", "adrenal", "cardiac activity",
           "autonomic"]),
        C("circ-disorders", "Disorders of the Circulatory System",
          "Circulatory disorders include hypertension (high blood pressure), coronary artery disease/atherosclerosis, angina pectoris, and heart failure.",
          2, 15, ["circ-overview"],
          [("Match circulatory disorders to their causes", "understand")],
          ["hypertension", "coronary artery", "angina", "heart failure", "atherosclerosis", "blood pressure",
           "circulatory disorder"]),
    ],
}

CH16 = {
    "class": "class_11", "title": "Excretory Products and their Elimination",
    "slug": "excretory-products-and-their-elimination", "number": 16, "fallback": "exc-overview",
    "concepts": [
        C("exc-overview", "Excretion & Nitrogenous Wastes",
          "Excretion removes nitrogenous wastes. Based on the main waste, animals are ammonotelic (ammonia), ureotelic (urea) or uricotelic (uric acid); humans are ureotelic. The kidneys are the principal excretory organs.",
          2, 20, [], [("Classify animals by their nitrogenous waste", "understand")],
          ["excretion", "ammonotelism", "ureotelism", "uricotelism", "ammonia", "urea", "uric acid",
           "nitrogenous waste", "ammonotelic", "ureotelic", "uricotelic"]),
        C("exc-system", "Human Excretory System",
          "The excretory system is a pair of kidneys, ureters, a urinary bladder and urethra. The nephron — with glomerulus, Bowman's capsule, PCT, loop of Henle and DCT — is the functional unit.",
          2, 30, ["exc-overview"],
          [("Identify the parts of the kidney and nephron", "understand"),
           ("Distinguish cortical from juxtamedullary nephrons", "analyze")],
          ["excretory system", "kidney", "nephron", "ureter", "urinary bladder", "urethra", "malpighian",
           "glomerulus", "bowman", "renal", "cortex", "medulla", "henle", "pct", "dct"]),
        C("exc-urine-formation", "Urine Formation",
          "Urine forms in three steps: glomerular filtration (ultrafiltration under blood pressure, ~125 mL/min GFR), tubular reabsorption of useful substances, and tubular secretion of H+, K+ and ammonia.",
          3, 30, ["exc-system"],
          [("Sequence glomerular filtration, reabsorption and secretion", "apply"),
           ("Define GFR and its significance", "understand")],
          ["urine formation", "glomerular filtration", "gfr", "ultrafiltration", "filtration", "filtrate"]),
        C("exc-tubule", "Function of the Tubules",
          "Different tubule segments reabsorb and secrete selectively: the PCT reabsorbs most filtrate, the loop of Henle sets up the medullary gradient, and the DCT and collecting duct fine-tune ions and water.",
          3, 25, ["exc-urine-formation"],
          [("Match tubule segments to their reabsorption/secretion roles", "analyze")],
          ["tubule", "reabsorption", "secretion", "pct", "dct", "proximal", "distal", "collecting duct"]),
        C("exc-concentration", "Mechanism of Concentration of the Filtrate",
          "The counter-current mechanism of the loop of Henle and vasa recta maintains a high osmolarity gradient in the medulla, enabling the kidney to produce concentrated (hyperosmotic) urine.",
          3, 25, ["exc-tubule"],
          [("Explain the counter-current mechanism", "analyze")],
          ["counter current", "counter-current", "henle", "vasa recta", "concentration of filtrate", "medullary",
           "osmolarity", "hyperosmotic", "gradient"]),
        C("exc-regulation", "Regulation of Kidney Function",
          "The hypothalamus (via ADH), the juxtaglomerular apparatus (via the renin-angiotensin-aldosterone system) and the atrial natriuretic factor regulate the volume and osmolarity of body fluids.",
          3, 20, ["exc-concentration"],
          [("Explain ADH and RAAS control of kidney function", "analyze")],
          ["adh", "vasopressin", "renin", "angiotensin", "aldosterone", "jga", "juxtaglomerular", "raas",
           "regulation of kidney", "atrial natriuretic", "osmoreceptor"]),
        C("exc-micturition", "Micturition",
          "Micturition is the release of urine. Stretch receptors in the filled bladder trigger a reflex, relaxing sphincters so urine is voided via the urethra.",
          1, 10, ["exc-system"],
          [("Describe the micturition reflex", "understand")],
          ["micturition", "urination", "bladder", "sphincter", "stretch receptor", "micturition reflex"]),
        C("exc-other-organs", "Role of Other Organs in Excretion",
          "Besides kidneys, the lungs (CO2, water vapour), skin (sweat and sebaceous glands) and liver (bile pigments, cholesterol) help eliminate wastes.",
          1, 10, ["exc-overview"],
          [("List the accessory excretory organs and their products", "understand")],
          ["other organ", "lung excretion", "skin", "sweat", "sebaceous", "liver", "bile pigment"]),
        C("exc-disorders", "Disorders of the Excretory System",
          "Kidney malfunction leads to uraemia (urea accumulation), treated by dialysis or transplant. Other disorders include renal calculi (stones) and glomerulonephritis.",
          2, 15, ["exc-overview"],
          [("Match excretory disorders to their causes and treatments", "understand")],
          ["uremia", "uraemia", "renal failure", "dialysis", "artificial kidney", "kidney stone", "renal calculi",
           "glomerulonephritis", "excretory disorder", "transplant"]),
    ],
}

CH17 = {
    "class": "class_11", "title": "Locomotion and Movement",
    "slug": "locomotion-and-movement", "number": 17, "fallback": "loco-overview",
    "concepts": [
        C("loco-overview", "Locomotion & Movement — Types",
          "Movement is a fundamental feature of living beings; locomotion is voluntary movement causing change of place. Human movements are amoeboid, ciliary or muscular.",
          1, 15, [], [("Distinguish movement from locomotion and list their types", "understand")],
          ["locomotion", "movement", "amoeboid", "ciliary", "muscular", "type of movement", "voluntary"]),
        C("loco-movement-types", "Types of Movement",
          "Cells show amoeboid movement (pseudopodia, e.g. macrophages), ciliary movement (in respiratory and reproductive tracts) and muscular movement (limbs, tongue) using contractile proteins.",
          1, 12, ["loco-overview"],
          [("Give examples of amoeboid, ciliary and muscular movement", "understand")],
          ["amoeboid", "pseudopodia", "ciliary", "cilia", "flagella", "muscular movement", "macrophage"]),
        C("loco-muscle", "Muscle & Contractile Proteins",
          "Skeletal muscle fibres contain myofibrils of actin (thin) and myosin (thick) filaments arranged in sarcomeres; troponin and tropomyosin regulate their interaction. Muscle is skeletal, smooth or cardiac.",
          3, 30, ["loco-overview"],
          [("Describe the structure of a sarcomere and its proteins", "understand"),
           ("Compare skeletal, smooth and cardiac muscle", "analyze")],
          ["muscle", "myofibril", "actin", "myosin", "sarcomere", "troponin", "tropomyosin", "contractile protein",
           "striated", "smooth muscle", "cardiac muscle", "sarcolemma", "sarcoplasm", "a band", "i band", "z line"]),
        C("loco-contraction", "Mechanism of Muscle Contraction",
          "The sliding-filament theory: a nerve impulse releases Ca2+ from the sarcoplasmic reticulum, exposing actin sites; myosin cross-bridges pull actin inward using ATP, shortening the sarcomere.",
          3, 30, ["loco-muscle"],
          [("Explain the sliding-filament mechanism step by step", "analyze"),
           ("State the roles of Ca2+ and ATP in contraction", "understand")],
          ["sliding filament", "muscle contraction", "cross bridge", "cross-bridge", "calcium", "sarcoplasmic reticulum",
           "atp", "actomyosin", "myosin head", "excitation"]),
        C("loco-skeleton", "Skeletal System",
          "The 206-bone human skeleton is axial (skull, vertebral column, ribs, sternum) and appendicular (limb bones and the pectoral and pelvic girdles).",
          2, 25, ["loco-overview"],
          [("Classify bones as axial or appendicular", "understand")],
          ["skeleton", "axial", "appendicular", "bone", "cartilage", "vertebrae", "vertebral column", "rib",
           "sternum", "skull", "girdle", "pectoral", "pelvic", "femur", "carpal"]),
        C("loco-joints", "Joints",
          "Joints are points of contact between bones. Fibrous (immovable), cartilaginous (slightly movable) and synovial (freely movable, e.g. ball-and-socket, hinge, pivot) joints allow different movements.",
          2, 15, ["loco-skeleton"],
          [("Match joint types to their movements and examples", "understand")],
          ["joint", "ball and socket", "hinge", "pivot", "synovial", "cartilaginous", "fibrous", "gliding",
           "saddle joint"]),
        C("loco-disorders", "Disorders of Muscular & Skeletal System",
          "Disorders include myasthenia gravis (autoimmune, fatigue), muscular dystrophy, tetany (low Ca2+), arthritis, osteoporosis (low bone mass) and gout (urate crystals).",
          2, 15, ["loco-overview"],
          [("Match musculo-skeletal disorders to their causes", "understand")],
          ["myasthenia", "muscular dystrophy", "tetany", "arthritis", "osteoporosis", "gout", "disorder"]),
    ],
}

CH18 = {
    "class": "class_11", "title": "Neural Control and Coordination",
    "slug": "neural-control-and-coordination", "number": 18, "fallback": "neuro-overview",
    "concepts": [
        C("neuro-overview", "Neural Control — Overview",
          "The neural system provides point-to-point, rapid coordination of organ activity through electrical impulses, working alongside the slower endocrine system.",
          1, 12, [], [("State the role of the neural system in coordination", "understand")],
          ["neural", "coordination", "control", "nervous system"]),
        C("neuro-system", "Human Neural System",
          "The neural system is organised into the central nervous system (brain and spinal cord) and the peripheral nervous system (somatic and autonomic — sympathetic and parasympathetic) divisions.",
          2, 25, ["neuro-overview"],
          [("Classify the divisions of the human neural system", "understand")],
          ["neural system", "central nervous", "peripheral", "autonomic", "somatic", "sympathetic", "parasympathetic",
           "cranial nerve", "spinal nerve", "cns", "pns"]),
        C("neuro-neuron", "Neuron as Structural & Functional Unit",
          "A neuron has a cell body (cyton with Nissl granules), dendrites and an axon. Myelinated axons have Schwann-cell sheaths interrupted at nodes of Ranvier; neurons are the units of the neural system.",
          2, 25, ["neuro-overview"],
          [("Label the parts of a neuron", "understand"),
           ("Compare myelinated and non-myelinated axons", "analyze")],
          ["neuron", "dendrite", "axon", "cyton", "cell body", "myelin", "schwann", "node of ranvier", "nissl",
           "synaptic knob", "multipolar", "bipolar"]),
        C("neuro-impulse", "Generation & Conduction of Nerve Impulse",
          "A resting neuron is polarised (negative inside) via the Na+/K+ pump. A stimulus opens Na+ channels causing depolarisation (action potential) that propagates along the axon, followed by repolarisation.",
          3, 30, ["neuro-neuron"],
          [("Explain resting and action potentials", "analyze"),
           ("Describe impulse conduction along an axon", "understand")],
          ["resting potential", "action potential", "depolar", "polarised", "repolar", "sodium potassium",
           "nerve impulse", "membrane potential", "conduction", "ion channel", "sodium pump"]),
        C("neuro-synapse", "Transmission of Impulses (Synapse)",
          "At a chemical synapse, an impulse triggers release of neurotransmitters (e.g. acetylcholine) across the synaptic cleft to the post-synaptic membrane; electrical synapses pass current directly.",
          3, 25, ["neuro-impulse"],
          [("Distinguish electrical from chemical synapses", "analyze"),
           ("Describe synaptic transmission", "understand")],
          ["synapse", "synaptic", "neurotransmitter", "acetylcholine", "transmission of impulse", "synaptic cleft",
           "electrical synapse", "chemical synapse", "post-synaptic", "pre-synaptic"]),
        C("neuro-brain", "Central Neural System — The Brain",
          "The brain has forebrain (cerebrum, thalamus, hypothalamus), midbrain and hindbrain (cerebellum, pons, medulla). It is protected by the cranium and meninges and controls sensation, movement and homeostasis.",
          3, 30, ["neuro-system"],
          [("Identify the regions of the brain and their functions", "understand"),
           ("Relate brain regions to the functions they control", "analyze")],
          ["brain", "forebrain", "cerebrum", "cerebellum", "medulla", "pons", "hypothalamus", "thalamus",
           "midbrain", "hindbrain", "meninges", "central neural", "corpus callosum", "limbic"]),
    ],
}

CH19 = {
    "class": "class_11", "title": "Chemical Coordination and Integration",
    "slug": "chemical-coordination-and-integration", "number": 19, "fallback": "endo-overview",
    "concepts": [
        C("endo-overview", "Chemical Coordination — Overview",
          "The endocrine system coordinates body functions through hormones — chemical messengers secreted by ductless glands into the blood — complementing the neural system.",
          1, 12, [], [("Define hormones and the endocrine system", "understand")],
          ["chemical coordination", "endocrine", "hormone", "integration"]),
        C("endo-intro", "Endocrine Glands & Hormones",
          "Endocrine (ductless) glands secrete hormones directly into blood, unlike exocrine glands. The human endocrine system includes the hypothalamus, pituitary, pineal, thyroid, parathyroid, thymus, adrenal, pancreas and gonads.",
          2, 20, ["endo-overview"],
          [("Distinguish endocrine from exocrine glands", "understand"),
           ("List the major endocrine glands", "understand")],
          ["endocrine gland", "hormone", "exocrine", "ductless", "gland", "endocrine system", "target"]),
        C("endo-hypothalamus-pituitary", "Hypothalamus & Pituitary Gland",
          "The hypothalamus secretes releasing/inhibiting hormones controlling the pituitary. The pituitary's anterior lobe makes GH, TSH, ACTH, LH, FSH and prolactin; the posterior lobe releases oxytocin and vasopressin (ADH).",
          3, 30, ["endo-intro"],
          [("Relate hypothalamic control to pituitary secretion", "analyze"),
           ("Match pituitary hormones to their targets and disorders", "apply")],
          ["hypothalamus", "pituitary", "hypophysis", "growth hormone", "gh", "prolactin", "acth", "tsh", "fsh",
           "lh", "oxytocin", "vasopressin", "adenohypophysis", "neurohypophysis", "acromegaly", "dwarfism", "gigantism"]),
        C("endo-pineal-thymus", "Pineal Gland & Thymus",
          "The pineal gland secretes melatonin, regulating the sleep-wake cycle and circadian rhythm; the thymus secretes thymosins, important for T-lymphocyte differentiation and immunity.",
          2, 15, ["endo-intro"],
          [("State the hormones and roles of the pineal and thymus", "understand")],
          ["pineal", "melatonin", "circadian", "thymus", "thymosin", "sleep-wake"]),
        C("endo-thyroid-parathyroid", "Thyroid & Parathyroid Glands",
          "The thyroid secretes thyroxine (T3/T4, needing iodine) controlling metabolism, and calcitonin (lowers blood Ca2+). The parathyroid secretes PTH (raises blood Ca2+). Iodine deficiency causes goitre.",
          3, 25, ["endo-intro"],
          [("Explain thyroid hormone regulation of metabolism and calcium", "analyze"),
           ("Relate iodine deficiency to goitre and hypothyroidism", "understand")],
          ["thyroid", "thyroxine", "t3", "t4", "calcitonin", "goitre", "goiter", "parathyroid", "pth", "parathormone",
           "iodine", "cretinism", "hypothyroid", "hyperthyroid", "calcium"]),
        C("endo-adrenal", "Adrenal Gland",
          "The adrenal medulla secretes adrenaline and noradrenaline (the 'emergency' catecholamines); the cortex secretes glucocorticoids (cortisol), mineralocorticoids (aldosterone) and small amounts of sex steroids.",
          3, 25, ["endo-intro"],
          [("Distinguish adrenal medulla from cortex hormones and effects", "analyze")],
          ["adrenal", "adrenaline", "noradrenaline", "epinephrine", "cortisol", "aldosterone", "glucocorticoid",
           "mineralocorticoid", "catecholamine", "cortex", "medulla", "corticoid"]),
        C("endo-pancreas", "Pancreas as an Endocrine Gland",
          "The islets of Langerhans have alpha cells (glucagon, raises blood glucose) and beta cells (insulin, lowers blood glucose). Insulin deficiency causes diabetes mellitus.",
          3, 20, ["endo-intro"],
          [("Contrast insulin and glucagon in glucose homeostasis", "analyze"),
           ("Relate insulin deficiency to diabetes mellitus", "understand")],
          ["pancreas", "insulin", "glucagon", "islets of langerhans", "alpha cell", "beta cell", "diabetes",
           "blood glucose", "glycogen"]),
        C("endo-gonads", "Gonadal Hormones (Testis & Ovary)",
          "The testis secretes androgens (testosterone) driving male secondary sexual characters and spermatogenesis; the ovary secretes estrogen and progesterone regulating the female cycle and pregnancy.",
          2, 20, ["endo-intro"],
          [("Match gonadal hormones to their functions", "understand")],
          ["testis", "testosterone", "androgen", "ovary", "estrogen", "oestrogen", "progesterone", "gonad",
           "secondary sexual"]),
        C("endo-other", "Hormones of Heart, Kidney & Gut",
          "Non-endocrine organs also make hormones: the heart's atrial natriuretic factor (ANF, lowers blood pressure), the kidney's erythropoietin (stimulates RBC formation) and renin, and gut hormones (gastrin, secretin, CCK).",
          2, 15, ["endo-intro"],
          [("List hormones from the heart, kidney and gastrointestinal tract", "understand")],
          ["atrial natriuretic", "anf", "erythropoietin", "gastrin", "secretin", "cck", "kidney hormone",
           "heart hormone", "gut hormone"]),
        C("endo-hormone-action", "Mechanism of Hormone Action",
          "Protein/peptide hormones bind membrane receptors and act via second messengers (e.g. cAMP); steroid and thyroid hormones enter cells and bind intracellular receptors that regulate gene expression.",
          3, 20, ["endo-intro"],
          [("Contrast membrane-receptor and intracellular-receptor hormone action", "analyze")],
          ["mechanism of hormone action", "receptor", "membrane receptor", "intracellular receptor", "second messenger",
           "camp", "hormone action", "gene expression", "steroid hormone"]),
    ],
}

CHAPTERS = [CH14, CH15, CH16, CH17, CH18, CH19]


# --------------------------------------------------------------------------
# helpers (kept local — build_biotechnology.py reads argv at import time)
# --------------------------------------------------------------------------
def infer_difficulty(stem: str, opts: list[str]) -> str:
    s = stem.lower()
    joined = " ".join(opts)
    has_roman = any(re.search(r"\b(I{1,3}|IV|V)\b", o) for o in opts)
    is_tf = any(o.strip().lower() in ("true", "false") for o in opts)
    is_assertion = "assertion" in s or ("reason" in s and "reason (r)" in s) or (" (a)" in s and " (r)" in s)
    is_statement = "statement" in s or "following is correct" in s or "consider the following" in s
    has_number = bool(re.search(r"\d", stem)) and bool(re.search(r"\d", joined))
    stem_len = len(stem)
    avg_opt_words = sum(len(o.split()) for o in opts) / max(1, len(opts))
    if is_assertion or has_roman or is_statement:
        return "neet_level"
    if is_tf or stem_len > 140 or avg_opt_words > 7 or (has_number and stem_len > 90):
        return "hard"
    if stem_len < 62 and avg_opt_words <= 3:
        return "easy"
    return "medium"


def tag_concept(concepts: list[dict], text: str, fallback: str) -> tuple[str, bool]:
    scores = {c["slug"]: sum(text.count(k) for k in c["keywords"]) for c in concepts}
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return fallback, True
    return best, False


def derive_grounding(number: int, concepts: list[dict]) -> dict[str, str]:
    """Pull each concept's grounding passage straight from the reader blocks."""
    blocks_path = BLOCKS_DIR / f"ch{number:02d}_blocks.json"
    blocks = json.load(open(blocks_path)) if blocks_path.exists() else []
    sec_map = SECTION_CONCEPT.get(number, {})
    # concept -> ordered paragraph texts drawn from its mapped sections
    para_by_concept: dict[str, list[str]] = {c["slug"]: [] for c in concepts}
    for b in blocks:
        if b["type"] != "paragraph":
            continue
        slug = sec_map.get(b.get("section_ref") or "")
        if slug and slug in para_by_concept:
            para_by_concept[slug].append(b["text"])
    grounding = {}
    for c in concepts:
        paras = para_by_concept.get(c["slug"], [])
        body = " ".join(paras)
        words = body.split()
        snippet = " ".join(words[:140]) if words else c["summary"]
        grounding[c["slug"]] = f"{c['title']}\n\n{snippet}"
    return grounding


def main():
    dist, diff_dist = Counter(), Counter()
    fallback_count = enrich_used = 0
    for ch in CHAPTERS:
        recs = json.load(open(f"{QB_DIR}/ch{ch['number']:02d}_questions.json"))
        efile = Path(f"{QB_DIR}/ch{ch['number']:02d}_enriched.json")
        enrich = json.loads(efile.read_text()) if efile.exists() else {}
        valid_slugs = {c["slug"] for c in ch["concepts"]}
        grounding = derive_grounding(ch["number"], ch["concepts"])
        for c in ch["concepts"]:
            c["grounding"] = grounding[c["slug"]]
        usable = [r for r in recs if r["usable"]]
        by_slug: dict[str, list] = {c["slug"]: [] for c in ch["concepts"]}
        for r in usable:
            opts = [r["options"][k] for k in "abcd"]
            text = (r["stem"] + " " + " ".join(opts) + " " + (r["explanation"] or "")).lower()
            slug, was_fallback = tag_concept(ch["concepts"], text, ch["fallback"])
            enr = enrich.get(str(r["number"]))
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
            option_tuples = []
            for k in "abcd":
                is_correct = (k == ans)
                rationale = None
                if not is_correct:
                    meta = enr_wrong.get(k.upper()) or enr_wrong.get(k)
                    if meta:
                        rationale = meta.get("rationale") or None
                option_tuples.append([r["options"][k], is_correct, rationale, None])
            by_slug[slug].append({
                "difficulty": diff, "stem": r["stem"], "options": option_tuples,
                "explanation": expl, "common_mistakes": None,
                "source": f"NEET QB {ch['slug']} Q{r['number']}",
            })
            dist[slug] += 1
            diff_dist[diff] += 1
        for c in ch["concepts"]:
            c["questions"] = by_slug[c["slug"]]

    canon = []
    for ch in CHAPTERS:
        cc = {k: v for k, v in ch.items() if k != "concepts"}
        cc["concepts"] = [dict(c) for c in ch["concepts"]]
        canon.append(cc)
    json.dump(canon, open(OUT_CANON, "w"), ensure_ascii=False, indent=2)

    ncert, seed_chapters = {}, []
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

    print("QUESTION DISTRIBUTION BY CONCEPT")
    for ch in CHAPTERS:
        print(f"\n  {ch['title']}")
        for c in ch["concepts"]:
            print(f"    {len(c['questions']):3d}  {c['slug']}")
    total = sum(dist.values())
    print("\nDIFFICULTY SPREAD:", dict(diff_dist))
    print(f"TOTAL usable questions seeded: {total}")
    print(f"keyword-matched: {total - fallback_count}  |  fallback-bucketed: {fallback_count} "
          f"({round(100 * fallback_count / max(1, total))}%)")


if __name__ == "__main__":
    main()
