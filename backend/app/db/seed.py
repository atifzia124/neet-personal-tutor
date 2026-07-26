"""Idempotent seeding: create tables (dev/SQLite), load syllabus + questions +
mocks + a demo admin. Safe to re-run — skips content that already exists.

Run:  python -m app.db.seed
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import Database
from app.core.security import hash_password
from app.db.base import Base
from app.db.biology_catalogue import ALL_CHAPTERS
from app.db.exam_patterns_seed_data import EXAM_PATTERNS
from app.db.models import (
    AccountStatus,
    AppUser,
    BioBranch,
    Chapter,
    Concept,
    ConceptRelation,
    ConceptRelationType,
    Difficulty,
    ExamMode,
    ExamPattern,
    LearningObjective,
    Misconception,
    MockTest,
    MockTestQuestion,
    MockType,
    NcertClass,
    NeetSubject,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    SourceType,
    Subject,
)
from app.db.seed_data import MOCKS, NCERT_TEXT, SUBJECTS, SYLLABUS
from app.modules.ai.ingestion import ingest_chapter_text


async def _create_schema(db: Database) -> None:
    # Alembic migrations own the schema on PostgreSQL (`alembic upgrade head`).
    # `create_all` is a SQLite dev/beta convenience only — on Postgres we assume
    # migrations have already run so seeding never diverges from the versioned schema.
    if db.engine.dialect.name != "sqlite":
        return
    async with db.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _ensure_concept_relation(
    session, source_concept_id: str, target_concept_id: str, relation_type: ConceptRelationType
) -> ConceptRelation:
    existing = (
        await session.execute(
            select(ConceptRelation).where(
                ConceptRelation.source_concept_id == source_concept_id,
                ConceptRelation.target_concept_id == target_concept_id,
                ConceptRelation.relation_type == relation_type,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    relation = ConceptRelation(
        source_concept_id=source_concept_id,
        target_concept_id=target_concept_id,
        relation_type=relation_type,
        weight=0.9,
    )
    session.add(relation)
    await session.flush()
    return relation


async def seed() -> None:
    settings = get_settings()
    db = Database(settings)
    await _create_schema(db)

    enabled = set(settings.enabled_subjects_list)

    async with db.session() as session:
        # ---- demo users ----
        await _ensure_user(session, "admin@aarambh.app", "admin", "Admin1234")
        # ---- subjects (respect the product scope guard) ----
        subjects_by_key: dict[tuple[str, str], Subject] = {}
        for s in SUBJECTS:
            if s["name"] not in enabled:
                continue
            key = (s["name"], s["branch"])
            existing = (
                await session.execute(
                    select(Subject).where(
                        Subject.name == NeetSubject(s["name"]),
                        Subject.branch == BioBranch(s["branch"]),
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                existing = Subject(
                    name=NeetSubject(s["name"]),
                    branch=BioBranch(s["branch"]),
                    neet_weightage_marks=s["weightage"],
                    display_order=s["order"],
                )
                session.add(existing)
                await session.flush()
            subjects_by_key[key] = existing

        # ---- chapters -> concepts -> objectives -> questions ----
        concept_by_slug: dict[str, Concept] = {}
        first_q_by_concept: dict[str, Question] = {}
        questions_by_subject: dict[str, list[Question]] = {}
        questions_by_concept: dict[str, list[Question]] = {}
        misconceptions: dict[str, Misconception] = {}

        for key, chapters in SYLLABUS.items():
            subject = subjects_by_key.get(key)
            if subject is None:  # subject disabled by the scope guard
                continue
            for ch in chapters:
                chapter = (
                    await session.execute(
                        select(Chapter).where(
                            Chapter.subject_id == subject.id,
                            Chapter.slug == ch["slug"],
                            Chapter.ncert_class == NcertClass(ch["class"]),
                        )
                    )
                ).scalar_one_or_none()
                if chapter is None:
                    chapter = Chapter(
                        subject_id=subject.id,
                        ncert_class=NcertClass(ch["class"]),
                        title=ch["title"],
                        slug=ch["slug"],
                        chapter_number=ch.get("number"),
                        display_order=ch.get("number", 0),
                    )
                    session.add(chapter)
                    await session.flush()

                for order, c in enumerate(ch["concepts"]):
                    concept = (
                        await session.execute(
                            select(Concept).where(
                                Concept.chapter_id == chapter.id, Concept.slug == c["slug"]
                            )
                        )
                    ).scalar_one_or_none()
                    if concept is None:
                        concept = Concept(
                            chapter_id=chapter.id,
                            title=c["title"],
                            slug=c["slug"],
                            summary=c["summary"],
                            difficulty_baseline=c["difficulty"],
                            estimated_learn_minutes=c["minutes"],
                            display_order=order,
                        )
                        session.add(concept)
                        await session.flush()
                        for oi, (desc, bloom) in enumerate(c["objectives"]):
                            session.add(
                                LearningObjective(
                                    concept_id=concept.id,
                                    description=desc,
                                    bloom_level=bloom,
                                    display_order=oi,
                                )
                            )
                        for q in c["questions"]:
                            question = Question(
                                concept_id=concept.id,
                                q_type=QuestionType.mcq_single,
                                origin=QuestionOrigin.curated,
                                status=QuestionStatus.approved,
                                difficulty=Difficulty(q["difficulty"]),
                                stem=q["stem"],
                                correct_explanation=q["explanation"],
                                common_mistakes=q.get("common_mistakes"),
                                estimated_seconds=60,
                            )
                            session.add(question)
                            await session.flush()
                            labels = ["A", "B", "C", "D"]
                            for oi, (text, is_correct, rationale, mis) in enumerate(q["options"]):
                                mis_id = None
                                if mis:
                                    m = misconceptions.get(mis)
                                    if m is None:
                                        m = Misconception(
                                            concept_id=concept.id,
                                            name=mis.replace("_", " ").title(),
                                            description=f"Misconception: {mis}",
                                        )
                                        session.add(m)
                                        await session.flush()
                                        misconceptions[mis] = m
                                    mis_id = m.id
                                session.add(
                                    QuestionOption(
                                        question_id=question.id,
                                        label=labels[oi],
                                        text=text,
                                        is_correct=is_correct,
                                        rationale=rationale,
                                        misconception_id=mis_id,
                                        display_order=oi,
                                    )
                                )
                            first_q_by_concept.setdefault(c["slug"], question)
                            questions_by_subject.setdefault(key[0], []).append(question)
                            questions_by_concept.setdefault(c["slug"], []).append(question)
                    concept_by_slug[c["slug"]] = concept

        # ---- prerequisite relations (concept graph mirror) ----
        for chapters in SYLLABUS.values():
            for ch in chapters:
                for c in ch["concepts"]:
                    target = concept_by_slug.get(c["slug"])
                    if target is None:  # concept's subject disabled by scope guard
                        continue
                    for pre_slug in c.get("prereqs", []):
                        source = concept_by_slug.get(pre_slug)
                        if source is None:
                            continue
                        # target REQUIRES source; source PREREQUISITE_FOR target
                        await _ensure_concept_relation(
                            session,
                            target.id,
                            source.id,
                            ConceptRelationType.requires,
                        )
                        await _ensure_concept_relation(
                            session,
                            source.id,
                            target.id,
                            ConceptRelationType.prerequisite_for,
                        )

        # ---- NCERT grounding text (versioned ingestion → content_chunk) ----
        for slug, text in NCERT_TEXT.items():
            concept = concept_by_slug.get(slug)
            if concept is None:
                continue
            await ingest_chapter_text(
                session,
                title=f"NCERT · {concept.title}",
                raw_text=text,
                chapter_id=concept.chapter_id,
                concept_id=concept.id,
                source_type=SourceType.ncert_text,
                publish=True,
            )

        # ---- exam patterns (CBT blueprints as versioned config) ----
        for pattern_def in EXAM_PATTERNS:
            existing_pattern = (
                await session.execute(
                    select(ExamPattern).where(
                        ExamPattern.code == pattern_def["code"],
                        ExamPattern.version == pattern_def["version"],
                    )
                )
            ).scalar_one_or_none()
            if existing_pattern is not None:
                continue
            session.add(
                ExamPattern(
                    code=pattern_def["code"],
                    version=pattern_def["version"],
                    label=pattern_def["label"],
                    mode=ExamMode(pattern_def["mode"]),
                    duration_minutes=pattern_def["duration_minutes"],
                    total_questions=pattern_def["total_questions"],
                    total_marks=pattern_def["total_marks"],
                    marks_correct=pattern_def["marks_correct"],
                    marks_incorrect=pattern_def["marks_incorrect"],
                    sections=pattern_def["sections"],
                    navigation=pattern_def["navigation"],
                    is_provisional=pattern_def["is_provisional"],
                    is_default=pattern_def["is_default"],
                    source_note=pattern_def["source_note"],
                    is_active=True,
                )
            )
        await session.flush()

        # ---- mock tests ----
        for mock_def in MOCKS:
            existing = (
                await session.execute(
                    select(MockTest).where(MockTest.title == mock_def["title"])
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            if mock_def["select"] == "first_per_concept":
                questions = list(first_q_by_concept.values())
            elif mock_def["select"].startswith("subject:"):
                subj = mock_def["select"].split(":", 1)[1]
                questions = questions_by_subject.get(subj, [])
            elif mock_def["select"].startswith("concepts_prefix:"):
                prefix = mock_def["select"].split(":", 1)[1]
                prefixes = [p for p in prefix.split(",") if p]
                # round-robin across matching concepts for a balanced paper
                buckets = [
                    qs
                    for slug, qs in sorted(questions_by_concept.items())
                    if any(slug.startswith(p) for p in prefixes)
                ]
                questions = []
                i = 0
                while buckets and len(questions) < mock_def.get("count", 45):
                    made_progress = False
                    for b in buckets:
                        if i < len(b):
                            questions.append(b[i])
                            made_progress = True
                            if len(questions) >= mock_def.get("count", 45):
                                break
                    if not made_progress:
                        break
                    i += 1
            else:
                questions = []
            if not questions:
                continue
            mock = MockTest(
                title=mock_def["title"],
                mock_type=MockType(mock_def["mock_type"]),
                total_questions=len(questions),
                duration_minutes=mock_def["duration_minutes"],
                total_marks=len(questions) * 4,
                negative_marking=mock_def["negative_marking"],
            )
            session.add(mock)
            await session.flush()
            for order, q in enumerate(questions):
                session.add(
                    MockTestQuestion(
                        mock_test_id=mock.id, question_id=q.id, display_order=order, marks=4
                    )
                )

        # ---- Reader (Books): full-text reading blocks ----
        import json as _json
        from pathlib import Path as _Path

        from app.db.models import ReadingBlock

        reading_dir = _Path(__file__).parent / "reading_data"
        # Every Biology chapter in the catalogue, not a hand-maintained list —
        # adding a chapter is now a catalogue entry plus a pipeline run.
        reading_manifest = [(c.slug, c.blocks_file) for c in ALL_CHAPTERS]
        from sqlalchemy import delete as _delete

        for chap_slug, fname in reading_manifest:
            chapter = (
                await session.execute(select(Chapter).where(Chapter.slug == chap_slug))
            ).scalar_one_or_none()
            if chapter is None or not (reading_dir / fname).exists():
                continue
            blocks_json = _json.loads((reading_dir / fname).read_text(encoding="utf-8"))
            existing = (
                await session.execute(
                    select(ReadingBlock.id).where(ReadingBlock.chapter_id == chapter.id)
                )
            ).scalars().all()
            # Reader content is derived (not user data): reload only when it has
            # changed (block count differs), so redeploys pick up new figures/text
            # without churning unchanged chapters.
            if len(existing) == len(blocks_json):
                continue
            if existing:
                await session.execute(
                    _delete(ReadingBlock).where(ReadingBlock.chapter_id == chapter.id)
                )
            concepts_map = {
                c.slug: c.id
                for c in (
                    await session.execute(select(Concept).where(Concept.chapter_id == chapter.id))
                ).scalars().all()
            }
            for blk in blocks_json:
                session.add(
                    ReadingBlock(
                        chapter_id=chapter.id,
                        order_index=blk["order_index"],
                        block_type=blk["type"],
                        level=blk.get("level"),
                        text=blk["text"],
                        page=blk.get("page"),
                        section_ref=blk.get("section_ref"),
                        concept_id=concepts_map.get(blk.get("concept_slug")),
                    )
                )

        await session.flush()

    await db.dispose()
    print("Seed complete.")


async def _ensure_user(session, email: str, role: str, password: str) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import ParentProfile, StudentProfile, UserRole

    existing = (
        await session.execute(select(AppUser).where(AppUser.email == email))
    ).scalar_one_or_none()
    if existing is not None:
        return
    user = AppUser(
        email=email,
        password_hash=hash_password(password),
        role=UserRole(role),
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    if role == "student":
        session.add(StudentProfile(user_id=user.id, full_name="Demo Student"))
    elif role == "parent":
        session.add(ParentProfile(user_id=user.id, full_name="Demo Parent"))
    await session.flush()


if __name__ == "__main__":
    asyncio.run(seed())
