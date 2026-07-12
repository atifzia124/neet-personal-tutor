"""Seed content: NEET syllabus slice (subjects, chapters, concepts, prerequisite
relations) + a grounded question bank and mock tests.

Deliberately a curated, NCERT-aligned *slice* (not the full 97-chapter syllabus)
so the whole product is demonstrably functional end-to-end. Structured so more
chapters/questions drop in without code changes. Ships as an idempotent seed
script, not a migration (Phase 3 §11).
"""

from __future__ import annotations

# Each concept: (slug, title, summary, difficulty_baseline, learn_minutes, objectives)
# Each question: (difficulty, stem, [(text, is_correct, rationale, misconception?)], explanation, common_mistakes)

SUBJECTS = [
    {"name": "physics", "branch": "not_applicable", "weightage": 180, "order": 1},
    {"name": "chemistry", "branch": "not_applicable", "weightage": 180, "order": 2},
    {"name": "biology", "branch": "botany", "weightage": 180, "order": 3},
    {"name": "biology", "branch": "zoology", "weightage": 180, "order": 4},
]


# NCERT-style grounding text per concept slug, ingested into content_chunk so the
# tutor cites actual passages (not just concept summaries). Keep these as clean,
# verified paragraphs; the ingestion pipeline chunks + versions them.
NCERT_TEXT: dict[str, str] = {
    "cell-theory": (
        "Cell Theory\n\n"
        "As more and more organisms were studied, common features in cells were "
        "observed. In 1838, Matthias Schleiden, a German botanist, examined a large "
        "number of plants and concluded that all plants are composed of different "
        "kinds of cells which form the tissues of the plant. Around the same time, "
        "Theodore Schwann, a British zoologist, studied different types of animal "
        "cells and reported that cells had a thin outer layer today known as the "
        "plasma membrane. He also concluded, based on his studies on plant tissues, "
        "that the bodies of animals and plants are composed of cells and products of "
        "cells.\n\n"
        "Schleiden and Schwann together formulated the cell theory. This theory, "
        "however, did not explain how new cells were formed. Rudolf Virchow (1855) "
        "first explained that cells divided and new cells are formed from "
        "pre-existing cells (Omnis cellula-e-cellula). He modified the hypothesis of "
        "Schleiden and Schwann to give the cell theory a final shape. Cell theory as "
        "understood today states that all living organisms are composed of cells and "
        "products of cells, and all cells arise from pre-existing cells."
    ),
    "prokaryotic-cell": (
        "Prokaryotic Cells\n\n"
        "The prokaryotic cells are represented by bacteria, blue-green algae, "
        "mycoplasma and PPLO (Pleuro Pneumonia Like Organisms). They are generally "
        "smaller and multiply more rapidly than the eukaryotic cells. Prokaryotic "
        "cells lack a well-defined, membrane-bound nucleus; the genetic material is "
        "therefore naked and lies in a region called the nucleoid.\n\n"
        "In prokaryotes, other than the nucleoid, there are also genetic material in "
        "the form of small circular DNA called plasmids. A special membranous "
        "structure is the mesosome which is formed by the extensions of the plasma "
        "membrane into the cell. The ribosomes of prokaryotes are 70S, unlike the 80S "
        "ribosomes of the eukaryotic cytoplasm. No membrane-bound organelles such as "
        "mitochondria or endoplasmic reticulum are present."
    ),
    "human-digestive-enzymes": (
        "Digestion by Enzymes\n\n"
        "The saliva secreted into the buccal cavity contains the enzyme salivary "
        "amylase which hydrolyses starch into maltose. About 30 per cent of starch is "
        "hydrolysed here by this enzyme at a pH of 6.8. In the stomach, the "
        "proenzyme pepsinogen, on exposure to hydrochloric acid, gets converted into "
        "the active enzyme pepsin, which converts proteins into proteoses and "
        "peptones. Pepsin functions optimally in the highly acidic medium of the "
        "stomach.\n\n"
        "The enzymes in the pancreatic juice and intestine act in the alkaline medium "
        "of the small intestine. Trypsinogen is activated by enterokinase to trypsin, "
        "which then activates other pancreatic enzymes. Pancreatic lipase breaks down "
        "fats into diglycerides and monoglycerides. Thus different enzymes act at "
        "their own optimum pH along the alimentary canal."
    ),
}


SYLLABUS: dict = {
    ("physics", "not_applicable"): [
        {
            "class": "class_11",
            "title": "Laws of Motion",
            "slug": "laws-of-motion",
            "number": 5,
            "concepts": [
                {
                    "slug": "newtons-first-law",
                    "title": "Newton's First Law of Motion",
                    "summary": "An object remains at rest or in uniform motion in a straight line unless acted upon by a net external force. This property is called inertia; mass is its quantitative measure.",
                    "difficulty": 1,
                    "minutes": 20,
                    "objectives": [
                        ("Define inertia and relate it to mass", "understand"),
                        ("Identify when net force on a body is zero", "apply"),
                    ],
                    "prereqs": [],
                    "questions": [
                        {
                            "difficulty": "easy",
                            "stem": "A body of larger mass has:",
                            "options": [
                                ("Greater inertia", True, None, None),
                                ("Smaller inertia", False, "Inertia increases with mass, not decreases.", "inertia_inverse_mass"),
                                ("No inertia", False, "All massive bodies have inertia.", None),
                                ("Inertia independent of mass", False, "Inertia is directly proportional to mass.", "inertia_inverse_mass"),
                            ],
                            "explanation": "Inertia is the tendency to resist change in state of motion, and it is directly proportional to mass. A heavier body has greater inertia.",
                            "common_mistakes": "Confusing inertia with momentum or thinking inertia is inversely related to mass.",
                        },
                        {
                            "difficulty": "medium",
                            "stem": "A ball lying on the floor of a train moving with uniform velocity will:",
                            "options": [
                                ("Remain at rest relative to the train", True, None, None),
                                ("Move backward", False, "There is no net horizontal force in uniform motion.", "pseudo_force_uniform"),
                                ("Move forward", False, "Only acceleration of the train would cause relative motion.", "pseudo_force_uniform"),
                                ("Start rolling randomly", False, "No unbalanced force acts on it.", None),
                            ],
                            "explanation": "In uniform velocity there is no acceleration, hence no pseudo force; by the first law the ball stays at rest relative to the train.",
                            "common_mistakes": "Assuming a pseudo force acts even during uniform (non-accelerated) motion.",
                        },
                    ],
                },
                {
                    "slug": "newtons-second-law",
                    "title": "Newton's Second Law of Motion",
                    "summary": "The rate of change of momentum of a body is directly proportional to the applied force and occurs in the direction of the force: F = ma. It quantifies how force changes motion.",
                    "difficulty": 2,
                    "minutes": 30,
                    "objectives": [
                        ("State and apply F = ma", "apply"),
                        ("Relate force to rate of change of momentum", "analyze"),
                    ],
                    "prereqs": ["newtons-first-law"],
                    "questions": [
                        {
                            "difficulty": "medium",
                            "stem": "A force of 10 N acts on a body of mass 2 kg. The acceleration produced is:",
                            "options": [
                                ("5 m/s²", True, None, None),
                                ("20 m/s²", False, "You multiplied instead of dividing; a = F/m.", "force_times_mass"),
                                ("0.2 m/s²", False, "You divided mass by force; a = F/m, not m/F.", "mass_over_force"),
                                ("12 m/s²", False, "Acceleration is not force plus mass.", None),
                            ],
                            "explanation": "By Newton's second law a = F/m = 10/2 = 5 m/s².",
                            "common_mistakes": "Multiplying force by mass, or inverting the ratio.",
                        },
                        {
                            "difficulty": "neet_level",
                            "stem": "A body of mass 5 kg changes its velocity from 2 m/s to 12 m/s in 5 s. The force acting on it is:",
                            "options": [
                                ("10 N", True, None, None),
                                ("50 N", False, "You used velocity change without dividing by time.", "forgot_time"),
                                ("2 N", False, "Recheck: F = m(v−u)/t.", None),
                                ("60 N", False, "Do not add initial and final velocities.", None),
                            ],
                            "explanation": "F = m(v−u)/t = 5×(12−2)/5 = 5×10/5 = 10 N.",
                            "common_mistakes": "Forgetting to divide by the time interval when computing acceleration.",
                        },
                    ],
                },
                {
                    "slug": "newtons-third-law",
                    "title": "Newton's Third Law of Motion",
                    "summary": "To every action there is an equal and opposite reaction. Action-reaction forces act on two different bodies and hence never cancel each other.",
                    "difficulty": 2,
                    "minutes": 25,
                    "objectives": [
                        ("Identify action-reaction pairs", "apply"),
                        ("Explain why action-reaction forces do not cancel", "understand"),
                    ],
                    "prereqs": ["newtons-second-law"],
                    "questions": [
                        {
                            "difficulty": "medium",
                            "stem": "Action and reaction forces:",
                            "options": [
                                ("Act on two different bodies", True, None, None),
                                ("Act on the same body and cancel", False, "If they acted on the same body nothing could accelerate.", "action_reaction_same_body"),
                                ("Are unequal in magnitude", False, "They are always equal in magnitude.", None),
                                ("Act in the same direction", False, "They are opposite in direction.", None),
                            ],
                            "explanation": "Action and reaction are equal, opposite, and crucially act on different bodies, so they never cancel on a single body.",
                            "common_mistakes": "Believing action-reaction pairs cancel because they are equal and opposite.",
                        },
                    ],
                },
            ],
        },
    ],
    ("chemistry", "not_applicable"): [
        {
            "class": "class_11",
            "title": "Structure of Atom",
            "slug": "structure-of-atom",
            "number": 2,
            "concepts": [
                {
                    "slug": "bohr-model",
                    "title": "Bohr's Model of the Atom",
                    "summary": "Electrons revolve around the nucleus in fixed circular orbits of definite energy without radiating. Energy is absorbed or emitted only when an electron jumps between orbits.",
                    "difficulty": 2,
                    "minutes": 30,
                    "objectives": [
                        ("State the postulates of Bohr's model", "understand"),
                        ("Calculate energy of electron transitions", "apply"),
                    ],
                    "prereqs": [],
                    "questions": [
                        {
                            "difficulty": "easy",
                            "stem": "In Bohr's model, an electron does not radiate energy while:",
                            "options": [
                                ("Revolving in a stationary orbit", True, None, None),
                                ("Jumping to a higher orbit", False, "That absorbs energy.", None),
                                ("Jumping to a lower orbit", False, "That emits energy.", None),
                                ("Leaving the atom", False, "That is ionization, requiring energy.", None),
                            ],
                            "explanation": "A key postulate: electrons in stationary (allowed) orbits do not radiate energy; radiation happens only on transition.",
                            "common_mistakes": "Assuming a revolving electron always radiates (classical prediction, which Bohr's postulate overrides).",
                        },
                        {
                            "difficulty": "neet_level",
                            "stem": "The energy of an electron in the ground state of hydrogen is −13.6 eV. Its energy in the second orbit (n=2) is:",
                            "options": [
                                ("−3.4 eV", True, None, None),
                                ("−6.8 eV", False, "Energy scales as 1/n², not 1/n.", "energy_inverse_n"),
                                ("−27.2 eV", False, "Energy becomes less negative for higher n.", "energy_times_n2"),
                                ("−13.6 eV", False, "That is the n=1 value.", None),
                            ],
                            "explanation": "Eₙ = −13.6/n² eV. For n=2: −13.6/4 = −3.4 eV.",
                            "common_mistakes": "Using 1/n instead of 1/n², or ignoring the sign.",
                        },
                    ],
                },
                {
                    "slug": "quantum-numbers",
                    "title": "Quantum Numbers",
                    "summary": "Four quantum numbers (n, l, m, s) specify the state of an electron: principal (size/energy), azimuthal (shape), magnetic (orientation), and spin.",
                    "difficulty": 3,
                    "minutes": 35,
                    "objectives": [
                        ("Identify the four quantum numbers", "understand"),
                        ("Determine allowed values of l and m for a given n", "apply"),
                    ],
                    "prereqs": ["bohr-model"],
                    "questions": [
                        {
                            "difficulty": "medium",
                            "stem": "For n = 3, the possible values of the azimuthal quantum number l are:",
                            "options": [
                                ("0, 1, 2", True, None, None),
                                ("0, 1, 2, 3", False, "l ranges from 0 to n−1, so max is 2 here.", "l_up_to_n"),
                                ("1, 2, 3", False, "l starts at 0.", None),
                                ("0, 1", False, "For n=3, l can also be 2.", None),
                            ],
                            "explanation": "l takes integer values from 0 to n−1. For n=3: l = 0, 1, 2.",
                            "common_mistakes": "Letting l go up to n instead of n−1.",
                        },
                    ],
                },
            ],
        },
    ],
    ("biology", "botany"): [
        {
            "class": "class_11",
            "title": "Cell: The Unit of Life",
            "slug": "cell-unit-of-life",
            "number": 8,
            "concepts": [
                {
                    "slug": "cell-theory",
                    "title": "Cell Theory",
                    "summary": "All living organisms are composed of cells, the cell is the basic structural and functional unit of life, and all cells arise from pre-existing cells (Schleiden, Schwann, Virchow).",
                    "difficulty": 1,
                    "minutes": 15,
                    "objectives": [
                        ("State the postulates of cell theory", "remember"),
                        ("Attribute contributions to the right scientists", "understand"),
                    ],
                    "prereqs": [],
                    "questions": [
                        {
                            "difficulty": "easy",
                            "stem": "The idea 'Omnis cellula-e-cellula' (all cells arise from pre-existing cells) was proposed by:",
                            "options": [
                                ("Rudolf Virchow", True, None, None),
                                ("Robert Hooke", False, "Hooke coined the term 'cell' from cork.", "hooke_cell_origin"),
                                ("Schleiden", False, "Schleiden studied plant cells.", None),
                                ("Schwann", False, "Schwann studied animal cells.", None),
                            ],
                            "explanation": "Virchow extended cell theory by stating that cells arise only from pre-existing cells.",
                            "common_mistakes": "Attributing the phrase to Hooke, who only named the cell.",
                        },
                    ],
                },
                {
                    "slug": "prokaryotic-cell",
                    "title": "Prokaryotic Cells",
                    "summary": "Prokaryotic cells (bacteria, cyanobacteria) lack a membrane-bound nucleus and organelles; genetic material lies in a nucleoid, and ribosomes are 70S.",
                    "difficulty": 2,
                    "minutes": 25,
                    "objectives": [
                        ("Distinguish prokaryotic from eukaryotic cells", "analyze"),
                        ("Describe the nucleoid and 70S ribosome", "understand"),
                    ],
                    "prereqs": ["cell-theory"],
                    "questions": [
                        {
                            "difficulty": "medium",
                            "stem": "Which of the following is absent in a prokaryotic cell?",
                            "options": [
                                ("Membrane-bound nucleus", True, None, None),
                                ("Ribosomes", False, "Prokaryotes have 70S ribosomes.", "prokaryote_no_ribosome"),
                                ("Cell membrane", False, "All cells have a cell membrane.", None),
                                ("Genetic material", False, "DNA is present in the nucleoid.", None),
                            ],
                            "explanation": "Prokaryotes lack a true membrane-bound nucleus; DNA lies free in the nucleoid region. They do possess ribosomes (70S).",
                            "common_mistakes": "Thinking prokaryotes lack ribosomes or DNA entirely.",
                        },
                    ],
                },
            ],
        },
    ],
    ("biology", "zoology"): [
        {
            "class": "class_11",
            "title": "Digestion and Absorption",
            "slug": "digestion-and-absorption",
            "number": 16,
            "concepts": [
                {
                    "slug": "human-digestive-enzymes",
                    "title": "Human Digestive Enzymes",
                    "summary": "Digestion is catalysed by enzymes: salivary amylase (starch), pepsin (proteins in stomach), trypsin and lipase (from pancreas), acting at specific pH along the alimentary canal.",
                    "difficulty": 2,
                    "minutes": 30,
                    "objectives": [
                        ("Match enzymes to their substrates and sites", "apply"),
                        ("Relate enzyme activity to pH", "analyze"),
                    ],
                    "prereqs": [],
                    "questions": [
                        {
                            "difficulty": "medium",
                            "stem": "Pepsin, a protein-digesting enzyme in the stomach, works best in a medium that is:",
                            "options": [
                                ("Acidic", True, None, None),
                                ("Alkaline", False, "Alkaline pH suits pancreatic/intestinal enzymes, not pepsin.", "pepsin_alkaline"),
                                ("Neutral", False, "Pepsin needs the acidic gastric pH (~1.8).", "pepsin_neutral"),
                                ("Strongly basic", False, "Basic conditions inactivate pepsin.", None),
                            ],
                            "explanation": "Pepsin is activated by and functions optimally in the acidic environment of the stomach (HCl lowers pH to ~1.8).",
                            "common_mistakes": "Confusing pepsin's acidic optimum with the alkaline optimum of intestinal enzymes.",
                        },
                    ],
                },
            ],
        },
    ],
}


# ---- Biotechnology unit (Class 12, Ch 9 & 10) — real question bank, pipeline-built.
# Merged in from the content pipeline so the vertical slice is fully seeded.
from app.db.biotech_seed_data import BIOTECH_CHAPTERS, BIOTECH_NCERT_TEXT  # noqa: E402

SYLLABUS[("biology", "botany")].extend(BIOTECH_CHAPTERS)
NCERT_TEXT.update(BIOTECH_NCERT_TEXT)


# ---- Human Physiology unit (Class 11, Ch 14-19) — real question banks, pipeline-built.
from app.db.human_physiology_seed_data import HP_CHAPTERS, HP_NCERT_TEXT  # noqa: E402

SYLLABUS[("biology", "zoology")].extend(HP_CHAPTERS)
NCERT_TEXT.update(HP_NCERT_TEXT)


# Mock tests reference questions by (concept_slug, index-in-concept) resolved at seed time.
MOCKS = [
    {
        "title": "NEET Mixed Mini-Mock (Foundational)",
        "mock_type": "custom",
        "duration_minutes": 15,
        "negative_marking": 1.0,
        "select": "first_per_concept",  # one question from each seeded concept
    },
    {
        "title": "Physics — Laws of Motion Sectional",
        "mock_type": "subject",
        "duration_minutes": 12,
        "negative_marking": 1.0,
        "select": "subject:physics",
    },
    {
        "title": "Biotechnology — Full Unit Mock (Ch 9 & 10)",
        "mock_type": "chapter",
        "duration_minutes": 45,
        "negative_marking": 1.0,
        "count": 45,
        "select": "concepts_prefix:bt-",  # balanced across all Biotechnology concepts
    },
    {
        "title": "Human Physiology — Full Unit Mock (Ch 14-19)",
        "mock_type": "chapter",
        "duration_minutes": 60,
        "negative_marking": 1.0,
        "count": 60,
        # balanced across all Human Physiology concepts (6 chapter prefixes)
        "select": "concepts_prefix:resp-,circ-,exc-,loco-,neuro-,endo-",
    },
]
