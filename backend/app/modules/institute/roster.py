"""Bulk student onboarding from a CSV.

An institute will not register 800 students by hand, so this is the first thing
they touch — and the first thing that can lose a deal. Three properties matter
more than the parsing:

**Re-running must be safe.** A teacher will upload the same file twice: once to
try it, once "properly". The second run must not create 800 duplicate accounts
or reset 800 passwords, so an existing account is *joined to the batch*, never
recreated, and its password is left alone. The import is keyed on email.

**A student who already uses the app keeps their account.** This is the tenancy
model made concrete: if `priya@gmail.com` has been practising for six months and
her institute uploads her in a roster, she joins the batch and keeps everything.
The institute does not get a new, empty student — and it does not get her
history from before either.

**Partial success is reported, not hidden.** A 200-row file with three bad rows
imports 197 students and names the three. Failing the whole upload over a
missing surname is how a teacher decides the software is not worth the trouble.

Passwords are generated, shown **once**, and stored only as a hash. The teacher
downloads the credential sheet and distributes it; we cannot re-show it later,
which is the honest trade for not storing plaintext.
"""

from __future__ import annotations

import csv
import io
import secrets
import string
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError
from app.core.security import hash_password
from app.db.models import (
    AccountStatus,
    AppUser,
    Batch,
    BatchMembership,
    MembershipStatus,
    StudentProfile,
    UserRole,
)

MAX_ROWS = 2000

# Ambiguous characters are excluded: these get read off a printed sheet and
# typed by a fifteen-year-old, and "I l 1 O 0" cost more support time than the
# entropy is worth.
_ALPHABET = "".join(
    c for c in (string.ascii_letters + string.digits) if c not in "Il1O0o"
)


def generate_password(length: int = 10) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


@dataclass
class ImportedStudent:
    email: str
    full_name: str
    roll_number: str | None
    # Set only for accounts created by this import. An existing account keeps
    # its own password and we have no way to show it.
    password: str | None
    created: bool


@dataclass
class RosterImportResult:
    created: list[ImportedStudent] = field(default_factory=list)
    joined: list[ImportedStudent] = field(default_factory=list)
    already_in_batch: list[str] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)

    @property
    def total_ok(self) -> int:
        return len(self.created) + len(self.joined)


def parse_roster_csv(raw: str) -> tuple[list[dict], list[dict]]:
    """Return (rows, errors). Accepts a few common header spellings.

    Teachers export from Excel, Tally, or whatever their previous system was.
    Rejecting a file because the column says "Name" rather than "full_name" is
    a support ticket, not a data-quality win.
    """
    text = raw.lstrip("﻿")  # Excel writes a BOM
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DomainRuleError("That file has no header row.", code="csv_no_header")

    def norm(name: str) -> str:
        return name.strip().lower().replace(" ", "_")

    aliases = {
        "email": {"email", "email_id", "e_mail", "student_email", "mail"},
        "full_name": {"full_name", "name", "student_name", "student"},
        "roll_number": {"roll_number", "roll_no", "roll", "admission_no",
                        "admission_number", "enrollment_no", "id"},
    }
    mapping: dict[str, str] = {}
    for column in reader.fieldnames:
        key = norm(column)
        for field_name, names in aliases.items():
            if key in names and field_name not in mapping:
                mapping[field_name] = column

    missing = [f for f in ("email", "full_name") if f not in mapping]
    if missing:
        raise DomainRuleError(
            f"The file needs {' and '.join(missing)} column(s). "
            f"Found: {', '.join(reader.fieldnames)}",
            code="csv_missing_columns",
        )

    rows: list[dict] = []
    errors: list[dict] = []
    seen: set[str] = set()
    for line_number, row in enumerate(reader, start=2):
        email = (row.get(mapping["email"]) or "").strip().lower()
        name = (row.get(mapping["full_name"]) or "").strip()
        roll = (row.get(mapping.get("roll_number", "")) or "").strip() or None

        if not email and not name:
            continue  # trailing blank line from Excel
        if not email or "@" not in email:
            errors.append({"line": line_number, "reason": "missing or invalid email",
                           "value": email or name})
            continue
        if not name:
            errors.append({"line": line_number, "reason": "missing name", "value": email})
            continue
        if email in seen:
            # Duplicated inside the file itself — take the first, report the rest.
            errors.append({"line": line_number, "reason": "duplicate in file", "value": email})
            continue

        seen.add(email)
        rows.append({"email": email, "full_name": name, "roll_number": roll})

    if len(rows) > MAX_ROWS:
        raise DomainRuleError(
            f"That file has {len(rows)} students; the limit is {MAX_ROWS} per upload.",
            code="csv_too_large",
        )
    return rows, errors


async def import_roster(
    session: AsyncSession, batch: Batch, rows: list[dict], parse_errors: list[dict]
) -> RosterImportResult:
    """Create or join each student, and return what happened to every row."""
    result = RosterImportResult(errors=list(parse_errors))
    if not rows:
        return result

    emails = [r["email"] for r in rows]
    existing_users = {
        u.email.lower(): u
        for u in (
            await session.execute(select(AppUser).where(AppUser.email.in_(emails)))
        ).scalars().all()
    }
    existing_members = {
        m.student_id
        for m in (
            await session.execute(
                select(BatchMembership).where(BatchMembership.batch_id == batch.id)
            )
        ).scalars().all()
    }

    for row in rows:
        email, name, roll = row["email"], row["full_name"], row["roll_number"]
        user = existing_users.get(email)
        password: str | None = None

        if user is None:
            password = generate_password()
            user = AppUser(
                email=email,
                password_hash=hash_password(password),
                role=UserRole.student,
                # Institute-created accounts are active immediately: a teacher
                # handing out a printed sheet cannot also chase 800 email
                # verifications, and the institute has already verified who
                # these students are.
                status=AccountStatus.active,
            )
            session.add(user)
            await session.flush()
            student = StudentProfile(user_id=user.id, full_name=name)
            session.add(student)
            await session.flush()
            created = True
        elif user.role != UserRole.student:
            result.errors.append(
                {"line": None, "reason": "that email is not a student account", "value": email}
            )
            continue
        else:
            student = (
                await session.execute(
                    select(StudentProfile).where(StudentProfile.user_id == user.id)
                )
            ).scalar_one_or_none()
            if student is None:
                student = StudentProfile(user_id=user.id, full_name=name)
                session.add(student)
                await session.flush()
            created = False

        record = ImportedStudent(
            email=email, full_name=name, roll_number=roll, password=password, created=created
        )

        if student.id in existing_members:
            # Already in this batch. Refresh the roll number — a re-upload is
            # often exactly how a teacher corrects one — but change nothing else.
            membership = (
                await session.execute(
                    select(BatchMembership).where(
                        BatchMembership.batch_id == batch.id,
                        BatchMembership.student_id == student.id,
                    )
                )
            ).scalar_one()
            membership.roll_number = roll or membership.roll_number
            membership.status = MembershipStatus.active
            membership.removed_at = None
            result.already_in_batch.append(email)
            continue

        session.add(
            BatchMembership(
                batch_id=batch.id,
                student_id=student.id,
                roll_number=roll,
                status=MembershipStatus.active,
            )
        )
        existing_members.add(student.id)
        (result.created if created else result.joined).append(record)

    await session.flush()
    return result


def credentials_csv(result: RosterImportResult) -> str:
    """The sheet a teacher prints and hands out. Generated once, never re-shown."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Roll number", "Name", "Email", "Password"])
    for student in result.created:
        writer.writerow([
            student.roll_number or "",
            student.full_name,
            student.email,
            student.password or "",
        ])
    for student in result.joined:
        writer.writerow([
            student.roll_number or "",
            student.full_name,
            student.email,
            "(existing account — unchanged)",
        ])
    return buffer.getvalue()


async def batch_roster(session: AsyncSession, batch_id: uuid.UUID) -> list[dict]:
    """The batch's members, for the teacher's roster screen."""
    rows = (
        await session.execute(
            select(BatchMembership, StudentProfile, AppUser)
            .join(StudentProfile, StudentProfile.id == BatchMembership.student_id)
            .join(AppUser, AppUser.id == StudentProfile.user_id)
            .where(BatchMembership.batch_id == batch_id)
            .order_by(BatchMembership.roll_number, StudentProfile.full_name)
        )
    ).all()
    return [
        {
            "student_id": str(student.id),
            "full_name": student.full_name,
            "email": user.email,
            "roll_number": membership.roll_number,
            "status": membership.status.value,
            "joined_at": membership.joined_at,
            "last_active_date": student.last_active_date,
        }
        for membership, student, user in rows
    ]
