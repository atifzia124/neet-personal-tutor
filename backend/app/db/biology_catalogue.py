"""Canonical catalogue of the NEET Biology syllabus — all 32 NCERT chapters.

One source of truth for chapter identity (class, number, title, slug, branch),
shared by the extraction pipeline, the seed and the reader. Everything else in
the Biology content chain derives from this list, so adding or correcting a
chapter is a single-line edit rather than a hunt through four files.

Two details that matter:

**Chapter numbers repeat across classes.** Class 11 chapter 9 is Biomolecules;
Class 12 chapter 9 is Biotechnology. The old pipeline named its output
`ch09_blocks.json`, which collides. Files are keyed by `file_key`
(`c11_ch09`, `c12_ch09`) instead — the eight chapters extracted before this
change keep their original filenames so nothing is re-extracted needlessly.

**Botany vs Zoology.** NEET splits Biology into two 45-question sections, and
the product models them as separate subjects. The split below follows the
standard NEET convention: plant-side and general biology chapters to Botany,
animal/human-side chapters to Zoology.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BiologyChapter:
    ncert_class: str          # "class_11" | "class_12"
    number: int               # NCERT chapter number *within its class*
    title: str
    slug: str
    branch: str               # "botany" | "zoology"
    pdf: str                  # filename inside the Data/Biology textbook folder
    header: str               # running-header text to strip during extraction
    file_key: str             # unique key for generated artefacts

    @property
    def blocks_file(self) -> str:
        return f"{self.file_key}_blocks.json"

    @property
    def figure_prefix(self) -> str:
        return self.file_key


def _c(
    ncert_class: str,
    number: int,
    title: str,
    slug: str,
    branch: str,
    pdf: str,
    header: str,
    file_key: str | None = None,
) -> BiologyChapter:
    cls_tag = "c11" if ncert_class == "class_11" else "c12"
    return BiologyChapter(
        ncert_class=ncert_class,
        number=number,
        title=title,
        slug=slug,
        branch=branch,
        pdf=pdf,
        header=header,
        file_key=file_key or f"{cls_tag}_ch{number:02d}",
    )


# ---------------------------------------------------------------- Class 11
CLASS_11: list[BiologyChapter] = [
    _c("class_11", 1, "The Living World", "the-living-world", "botany",
       "01 - The Living World.pdf", "THE LIVING WORLD"),
    _c("class_11", 2, "Biological Classification", "biological-classification", "botany",
       "02 - Biological Classification.pdf", "BIOLOGICAL CLASSIFICATION"),
    _c("class_11", 3, "Plant Kingdom", "plant-kingdom", "botany",
       "03 - Plant Kingdom.pdf", "PLANT KINGDOM"),
    _c("class_11", 4, "Animal Kingdom", "animal-kingdom", "zoology",
       "04 - Animal Kingdom.pdf", "ANIMAL KINGDOM"),
    _c("class_11", 5, "Morphology of Flowering Plants", "morphology-of-flowering-plants", "botany",
       "05 - Morphology of Flowering Plants.pdf", "MORPHOLOGY OF FLOWERING PLANTS"),
    _c("class_11", 6, "Anatomy of Flowering Plants", "anatomy-of-flowering-plants", "botany",
       "06 - Anatomy of Flowering Plants.pdf", "ANATOMY OF FLOWERING PLANTS"),
    _c("class_11", 7, "Structural Organisation in Animals", "structural-organisation-in-animals",
       "zoology", "07 - Structural Organisation in Animals.pdf",
       "STRUCTURAL ORGANISATION IN ANIMALS"),
    # Slug matches the chapter already present in the original hand-written seed
    # slice, so the reader text and derived concepts attach to *that* chapter
    # instead of creating a near-duplicate beside it. Its two reviewed concepts
    # (cell theory, prokaryotic cell) keep their questions and sit alongside the
    # derived ones.
    _c("class_11", 8, "Cell: The Unit of Life", "cell-unit-of-life", "botany",
       "08 - Cell - The Unit of Life.pdf", "CELL: THE UNIT OF LIFE"),
    _c("class_11", 9, "Biomolecules", "biomolecules", "botany",
       "09 - Biomolecules.pdf", "BIOMOLECULES"),
    _c("class_11", 10, "Cell Cycle and Cell Division", "cell-cycle-and-cell-division", "botany",
       "10 - Cell Cycle and Cell Division.pdf", "CELL CYCLE AND CELL DIVISION"),
    _c("class_11", 11, "Photosynthesis in Higher Plants", "photosynthesis-in-higher-plants",
       "botany", "11 - Photosynthesis in Higher Plants.pdf", "PHOTOSYNTHESIS IN HIGHER PLANTS"),
    _c("class_11", 12, "Respiration in Plants", "respiration-in-plants", "botany",
       "12 - Respiration in Plants.pdf", "RESPIRATION IN PLANTS"),
    _c("class_11", 13, "Plant Growth and Development", "plant-growth-and-development", "botany",
       "13 - Plant Growth and Development.pdf", "PLANT GROWTH AND DEVELOPMENT"),
    # Ch 14-19 were extracted before the catalogue existed; keep their filenames.
    _c("class_11", 14, "Breathing and Exchange of Gases", "breathing-and-exchange-of-gases",
       "zoology", "14 - Breathing and Exchange of Gases.pdf",
       "BREATHING AND EXCHANGE OF GASES", file_key="ch14"),
    _c("class_11", 15, "Body Fluids and Circulation", "body-fluids-and-circulation", "zoology",
       "15 - Body Fluids and Circulation.pdf", "BODY FLUIDS AND CIRCULATION", file_key="ch15"),
    _c("class_11", 16, "Excretory Products and their Elimination",
       "excretory-products-and-their-elimination", "zoology",
       "16 - Excretory Products and their Elimination.pdf",
       "EXCRETORY PRODUCTS AND THEIR ELIMINATION", file_key="ch16"),
    _c("class_11", 17, "Locomotion and Movement", "locomotion-and-movement", "zoology",
       "17 - Locomotion and Movement.pdf", "LOCOMOTION AND MOVEMENT", file_key="ch17"),
    _c("class_11", 18, "Neural Control and Coordination", "neural-control-and-coordination",
       "zoology", "18 - Neural Control and Coordination.pdf",
       "NEURAL CONTROL AND COORDINATION", file_key="ch18"),
    _c("class_11", 19, "Chemical Coordination and Integration",
       "chemical-coordination-and-integration", "zoology",
       "19 - Chemical Coordination and Integration.pdf",
       "CHEMICAL COORDINATION AND INTEGRATION", file_key="ch19"),
]

# ---------------------------------------------------------------- Class 12
CLASS_12: list[BiologyChapter] = [
    _c("class_12", 1, "Sexual Reproduction in Flowering Plants",
       "sexual-reproduction-in-flowering-plants", "botany",
       "01 - Sexual Reproduction in Flowering Plants.pdf",
       "SEXUAL REPRODUCTION IN FLOWERING PLANTS"),
    _c("class_12", 2, "Human Reproduction", "human-reproduction", "zoology",
       "02 - Human Reproduction.pdf", "HUMAN REPRODUCTION"),
    _c("class_12", 3, "Reproductive Health", "reproductive-health", "zoology",
       "03 - Reproductive Health.pdf", "REPRODUCTIVE HEALTH"),
    _c("class_12", 4, "Principles of Inheritance and Variation",
       "principles-of-inheritance-and-variation", "botany",
       "04 - Principles of Inheritance and Variation.pdf",
       "PRINCIPLES OF INHERITANCE AND VARIATION"),
    _c("class_12", 5, "Molecular Basis of Inheritance", "molecular-basis-of-inheritance", "botany",
       "05 - Molecular Basis of Inheritance.pdf", "MOLECULAR BASIS OF INHERITANCE"),
    _c("class_12", 6, "Evolution", "evolution", "zoology",
       "06 - Evolution.pdf", "EVOLUTION"),
    _c("class_12", 7, "Human Health and Disease", "human-health-and-disease", "zoology",
       "07 - Human Health and Disease.pdf", "HUMAN HEALTH AND DISEASE"),
    _c("class_12", 8, "Microbes in Human Welfare", "microbes-in-human-welfare", "botany",
       "08 - Microbes in Human Welfare.pdf", "MICROBES IN HUMAN WELFARE"),
    _c("class_12", 9, "Biotechnology: Principles and Processes",
       "biotechnology-principles-and-processes", "botany",
       "09 - Biotechnology - Principles and Processes.pdf",
       "BIOTECHNOLOGY : PRINCIPLES AND PROCESSES", file_key="ch09"),
    _c("class_12", 10, "Biotechnology and its Applications",
       "biotechnology-and-its-applications", "botany",
       "10 - Biotechnology and its Applications.pdf",
       "BIOTECHNOLOGY AND ITS APPLICATIONS", file_key="ch10"),
    _c("class_12", 11, "Organisms and Populations", "organisms-and-populations", "zoology",
       "11 - Organisms and Populations.pdf", "ORGANISMS AND POPULATIONS"),
    _c("class_12", 12, "Ecosystem", "ecosystem", "botany",
       "12 - Ecosystem.pdf", "ECOSYSTEM"),
    _c("class_12", 13, "Biodiversity and Conservation", "biodiversity-and-conservation", "zoology",
       "13 - Biodiversity and Conservation.pdf", "BIODIVERSITY AND CONSERVATION"),
]

ALL_CHAPTERS: list[BiologyChapter] = CLASS_11 + CLASS_12

# Chapters whose concepts and questions were hand-curated by the earlier pipeline
# runs. The generic generator must not overwrite them — auto-derived concepts are
# structurally correct but the curated ones carry reviewed questions and
# prerequisite edges.
CURATED_SLUGS: frozenset[str] = frozenset(
    {
        "biotechnology-principles-and-processes",
        "biotechnology-and-its-applications",
        "breathing-and-exchange-of-gases",
        "body-fluids-and-circulation",
        "excretory-products-and-their-elimination",
        "locomotion-and-movement",
        "neural-control-and-coordination",
        "chemical-coordination-and-integration",
        # NOTE: "cell-unit-of-life" is deliberately absent. It carries two
        # reviewed concepts from the original seed slice, but two concepts do not
        # cover a chapter this large — so it still gets derived concepts for the
        # sections those two don't reach, and both sets live under one chapter.
    }
)

BY_SLUG: dict[str, BiologyChapter] = {c.slug: c for c in ALL_CHAPTERS}
BY_FILE_KEY: dict[str, BiologyChapter] = {c.file_key: c for c in ALL_CHAPTERS}


def textbook_dir(data_root: str, ncert_class: str) -> str:
    """Folder name inside Data/Biology. Note the typo in 'CLass 11' is the real
    directory name on disk — do not 'fix' it here."""
    return (
        f"{data_root}/CLass 11 TextBook"
        if ncert_class == "class_11"
        else f"{data_root}/Class 12 TextBook"
    )


def concept_prefix(chapter: BiologyChapter) -> str:
    """Short, stable prefix for auto-derived concept slugs of this chapter.

    Keeps concept slugs globally unique and readable, e.g.
    `c11ch03-algae`. Curated chapters keep their bespoke prefixes (`bt-`,
    `resp-`, …) and never pass through here.
    """
    cls_tag = "c11" if chapter.ncert_class == "class_11" else "c12"
    return f"{cls_tag}ch{chapter.number:02d}"
