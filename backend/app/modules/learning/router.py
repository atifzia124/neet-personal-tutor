"""Tutor conversations: grounded, cited, mastery-adaptive doubt resolution."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.container import Container
from app.core.errors import NotFoundError, RateLimitError
from app.core.logging import get_logger
from app.db.models import (
    ConceptMastery,
    MessageRole,
    PlanTier,
    TutorConversation,
    TutorMessage,
)
from app.modules.ai.provider import StudentContext
from app.modules.ai.retrieval import retrieve_concepts
from app.shared.deps import (
    CurrentUser,
    get_container,
    get_current_student,
    get_session,
    get_settings_dep,
)
from app.shared.learning_model import LearningModelService

router = APIRouter(prefix="/tutor", tags=["tutor"])
_log = get_logger(__name__)


class ConversationOut(BaseModel):
    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    citations: list | None
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    # Teaching stance. "auto" (default) infers from the message; the student can
    # force "direct" (just explain) or "socratic" (keep guiding me). (panel A1)
    mode: str = Field(default="auto", pattern="^(auto|socratic|direct)$")


# Phrases that signal the student wants the answer handed to them, not a guiding
# question. Kept explicit and cheap so the default Socratic stance only yields
# when the student actually asks.
_DIRECT_REQUEST_MARKERS = (
    "just tell me",
    "just give me the answer",
    "tell me the answer",
    "give me the answer",
    "explain fully",
    "explain it fully",
    "full explanation",
    "stop asking",
    "don't ask",
    "dont ask",
    "no questions",
)


def _resolve_tutor_mode(requested_mode: str, message: str) -> str:
    """Map the request + message text to a concrete tutor stance."""
    if requested_mode in ("socratic", "direct"):
        return requested_mode
    lowered = message.lower()
    if any(marker in lowered for marker in _DIRECT_REQUEST_MARKERS):
        return "direct"
    return "socratic"


class CreateConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


def _msg_out(m: TutorMessage) -> MessageOut:
    return MessageOut(
        id=m.id, role=m.role.value, content=m.content,
        citations=m.citations, created_at=m.created_at,
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[ConversationOut]:
    assert principal.student_profile is not None
    rows = (
        await session.execute(
            select(TutorConversation)
            .where(TutorConversation.student_id == principal.student_profile.id)
            .order_by(TutorConversation.updated_at.desc())
        )
    ).scalars().all()
    return [
        ConversationOut(id=c.id, title=c.title, created_at=c.created_at, updated_at=c.updated_at)
        for c in rows
    ]


@router.post("/conversations", response_model=ConversationOut, status_code=201)
async def create_conversation(
    body: CreateConversationIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ConversationOut:
    assert principal.student_profile is not None
    convo = TutorConversation(student_id=principal.student_profile.id, title=body.title)
    session.add(convo)
    await session.flush()
    return ConversationOut(
        id=convo.id, title=convo.title, created_at=convo.created_at, updated_at=convo.updated_at
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ConversationDetailOut:
    convo = await _owned_conversation(conversation_id, principal, session)
    messages = (
        await session.execute(
            select(TutorMessage)
            .where(TutorMessage.conversation_id == convo.id)
            .order_by(TutorMessage.created_at)
        )
    ).scalars().all()
    return ConversationDetailOut(
        id=convo.id, title=convo.title, created_at=convo.created_at,
        updated_at=convo.updated_at, messages=[_msg_out(m) for m in messages],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def send_message(
    conversation_id: UUID,
    body: SendMessageIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    container: Container = Depends(get_container),
    settings: Settings = Depends(get_settings_dep),
) -> list[MessageOut]:
    assert principal.student_profile is not None
    student = principal.student_profile
    convo = await _owned_conversation(conversation_id, principal, session)

    await _enforce_tutor_cap(principal, session, settings)

    student_msg = TutorMessage(
        conversation_id=convo.id, role=MessageRole.student, content=body.content
    )
    session.add(student_msg)
    await session.flush()

    # Student context: mastery + recurring misconception on the best-matching
    # concept + history window.
    retrieved = await retrieve_concepts(session, body.content, limit=1)
    mastery_on_topic = None
    top_misconception = None
    if retrieved:
        m = (
            await session.execute(
                select(ConceptMastery).where(
                    ConceptMastery.student_id == student.id,
                    ConceptMastery.concept_id == retrieved[0].concept.id,
                )
            )
        ).scalar_one_or_none()
        if m is not None:
            mastery_on_topic = float(m.mastery_score)
            top_misconception = m.top_misconception
        if convo.concept_id is None:
            convo.concept_id = retrieved[0].concept.id

    history_rows = (
        await session.execute(
            select(TutorMessage)
            .where(TutorMessage.conversation_id == convo.id)
            .order_by(TutorMessage.created_at.desc())
            .limit(10)
        )
    ).scalars().all()
    history = [
        {"role": "assistant" if m.role == MessageRole.tutor else "user", "content": m.content}
        for m in reversed(history_rows[1:])  # exclude the just-added message
    ]

    reply = await container.ai.tutor_reply(
        session,
        question=body.content,
        context=StudentContext(
            student_id=str(student.id),
            full_name=student.full_name,
            mastery_on_topic=mastery_on_topic,
            conversation_summary=convo.summary,
            top_misconception=top_misconception,
            mode=_resolve_tutor_mode(body.mode, body.content),
        ),
        history=history,
    )

    tutor_msg = TutorMessage(
        conversation_id=convo.id,
        role=MessageRole.tutor,
        content=reply.content,
        citations=[asdict(c) for c in reply.citations] or None,
        token_usage=reply.token_usage,
    )
    session.add(tutor_msg)

    # Structured AI-call log for observability (cost/latency/prompt-version).
    tel = reply.token_usage or {}
    _log.info(
        "ai_tutor_reply",
        prompt_ref=tel.get("prompt_ref"),
        model=tel.get("model"),
        provider=tel.get("provider"),
        total_tokens=tel.get("total_tokens"),
        latency_ms=tel.get("latency_ms"),
        estimated_cost_usd=tel.get("estimated_cost_usd"),
        grounded=tel.get("grounded"),
        n_citations=len(reply.citations),
    )
    if convo.title is None:
        convo.title = body.content[:80]
    await session.flush()

    await LearningModelService(session).touch_streak(student.id)
    return [_msg_out(student_msg), _msg_out(tutor_msg)]


async def _owned_conversation(
    conversation_id: UUID, principal: CurrentUser, session: AsyncSession
) -> TutorConversation:
    assert principal.student_profile is not None
    convo = await session.get(TutorConversation, conversation_id)
    if convo is None or convo.student_id != principal.student_profile.id:
        raise NotFoundError("Conversation not found", code="conversation_not_found")
    return convo


async def _enforce_tutor_cap(
    principal: CurrentUser, session: AsyncSession, settings: Settings
) -> None:
    """Freemium metering (PRD §8): free tier gets a daily doubt cap."""
    if principal.user.tier != PlanTier.free:
        return
    assert principal.student_profile is not None
    day_start = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    count = (
        await session.execute(
            select(func.count(TutorMessage.id))
            .join(TutorConversation, TutorConversation.id == TutorMessage.conversation_id)
            .where(
                TutorConversation.student_id == principal.student_profile.id,
                TutorMessage.role == MessageRole.student,
                TutorMessage.created_at >= day_start,
            )
        )
    ).scalar_one()
    if count >= settings.free_tutor_messages_per_day:
        raise RateLimitError(
            f"Free plan allows {settings.free_tutor_messages_per_day} tutor doubts per day. "
            "Upgrade to Plus for unlimited doubts.",
            code="tutor_cap_reached",
        )
