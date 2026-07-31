"""How much evidence a number needs before it is allowed on a screen.

These live here rather than inside the institute module because **the teacher's
screen and the student's screen must agree**. A rank withheld from a batch of
four on the institute dashboard, but shown to the student in that batch, is
worse than either policy applied consistently: it means the product has two
opinions about whether the number is real.

The principle behind every one of them: withhold rather than caveat. A number
with a footnote saying it might not mean anything is still read as a number.
"""

from __future__ import annotations

from app.db.models import MockAttemptStatus

# Below this, a rank tells a student their position among people they already
# know by name, and tells a teacher nothing about their teaching.
MIN_STUDENTS_FOR_BATCH_STAT = 5

# Below this, an accuracy is noise dressed as a diagnosis. Three answers can be
# 100% or 33% on the same underlying knowledge.
MIN_ATTEMPTS_FOR_STUDENT_STAT = 10

# Submit sets `evaluated`, not `submitted` — an attempt is graded on the way in.
# Filtering on `submitted` alone matches nothing, which reads as an empty batch
# rather than an error. That bug shipped once; this constant is why it cannot
# happen twice.
SAT_STATUSES = (MockAttemptStatus.submitted, MockAttemptStatus.evaluated)
