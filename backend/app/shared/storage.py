"""File storage for institute-uploaded content.

An interface with one implementation, which is more ceremony than a single
`open()` call would need — and worth it for exactly one reason: **the migration
to object storage should be an adapter, not a rewrite.** The moment a second
institute uploads a term's worth of PDFs, local disk stops being the right
answer, and by then the call sites will be everywhere.

Three properties the local implementation has to get right, because they are
security rather than convenience:

**Keys are derived, never accepted.** A caller supplies an organisation id and a
filename; the key comes back. Nothing outside this module composes a path, so a
filename of `../../../etc/passwd` cannot become one — the name is sanitised and
the uniqueness comes from a generated id, not from what the browser sent.

**Every path is verified to be inside the root** after resolution, not before.
Symlinks and `..` survive naive string checks; `Path.resolve()` then
`is_relative_to()` does not.

**Nothing is ever served from the filesystem directly.** There is no static
mount. Files are streamed through an authenticated route that checks the
caller's organisation first, because a guessable URL to another institute's
question bank is the whole product's credibility.
"""

from __future__ import annotations

import re
import shutil
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.core.errors import DomainRuleError

# Formats an institute plausibly shares. Deliberately a short allow-list rather
# than a block-list: the interesting question is not "is this dangerous" but
# "did they mean to upload this", and a .exe in a study-material library is
# always a mistake or an attack.
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
    ".txt", ".md", ".csv", ".png", ".jpg", ".jpeg", ".webp", ".zip",
}

MAX_FILE_BYTES = 50 * 1024 * 1024

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sanitise_filename(name: str) -> str:
    """A display name that is safe to echo back and safe to write.

    Only the *stem* is kept from what the browser sent; the stored key is built
    from a fresh uuid, so this never has to be unique — it only has to be
    harmless.
    """
    cleaned = _SAFE_NAME.sub("-", Path(name).name).strip("-.")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:120] or "file"


def check_extension(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise DomainRuleError(
            f"{suffix or 'That file type'} is not accepted. "
            f"Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            code="file_type_not_allowed",
        )
    return suffix


@dataclass(frozen=True)
class StoredFile:
    key: str
    filename: str
    size_bytes: int
    content_type: str | None


class Storage(ABC):
    @abstractmethod
    def put(
        self,
        organisation_id: uuid.UUID,
        filename: str,
        data: bytes,
        content_type: str | None = None,
    ) -> StoredFile: ...

    @abstractmethod
    def open(self, key: str) -> BinaryIO: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...


class LocalDiskStorage(Storage):
    """Files under `root/<organisation-id>/<uuid><ext>`.

    The organisation directory is part of the key so that an institute's data
    can be handed over or deleted wholesale on exit — a promise that is much
    easier to keep when it is one `rm -rf` of one directory rather than a query.
    """

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        """Turn a stored key into a real path, refusing anything that escapes.

        Resolved *first* and checked after: `..` and symlinks both survive a
        string comparison against the root, and neither survives this.
        """
        candidate = (self._root / key).resolve()
        if not candidate.is_relative_to(self._root):
            raise DomainRuleError("Invalid file reference.", code="invalid_file_key")
        return candidate

    def put(
        self,
        organisation_id: uuid.UUID,
        filename: str,
        data: bytes,
        content_type: str | None = None,
    ) -> StoredFile:
        suffix = check_extension(filename)
        if len(data) > MAX_FILE_BYTES:
            raise DomainRuleError(
                f"That file is {len(data) // (1024 * 1024)} MB; the limit is "
                f"{MAX_FILE_BYTES // (1024 * 1024)} MB.",
                code="file_too_large",
            )
        if not data:
            raise DomainRuleError("That file is empty.", code="file_empty")

        key = f"{organisation_id}/{uuid.uuid4().hex}{suffix}"
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return StoredFile(
            key=key,
            filename=sanitise_filename(filename),
            size_bytes=len(data),
            content_type=content_type,
        )

    def open(self, key: str) -> BinaryIO:
        path = self._resolve(key)
        if not path.is_file():
            raise DomainRuleError("That file is no longer available.", code="file_missing")
        return path.open("rb")

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        # Missing is success: delete is called on cleanup paths where a partial
        # earlier failure is the normal case, not an error.
        path.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        try:
            return self._resolve(key).is_file()
        except DomainRuleError:
            return False

    def purge_organisation(self, organisation_id: uuid.UUID) -> None:
        """Everything for one institute, gone. The exit clause, executable."""
        target = self._resolve(str(organisation_id))
        if target.is_dir():
            shutil.rmtree(target)


_storage: Storage | None = None


def get_storage() -> Storage:
    """The process-wide storage, built from settings on first use."""
    global _storage
    if _storage is None:
        from app.core.config import get_settings

        _storage = LocalDiskStorage(Path(get_settings().content_storage_dir))
    return _storage


def set_storage(storage: Storage | None) -> None:
    """Swap the implementation — used by tests, and by whatever replaces disk."""
    global _storage
    _storage = storage
