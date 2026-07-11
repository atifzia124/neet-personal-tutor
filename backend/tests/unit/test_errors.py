from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCategory,
    NotFoundError,
    ValidationError,
)


def test_status_mapping() -> None:
    assert NotFoundError("x").http_status == 404
    assert ValidationError("x").http_status == 422
    assert ConflictError("x").http_status == 409


def test_to_dict_shape() -> None:
    err = NotFoundError("Subject missing", code="subject_not_found", details={"id": "abc"})
    body = err.to_dict()
    assert body["error"]["code"] == "subject_not_found"
    assert body["error"]["category"] == ErrorCategory.NOT_FOUND.value
    assert body["error"]["details"] == {"id": "abc"}


def test_base_defaults() -> None:
    err = AppError("boom")
    assert err.http_status == 500
    assert err.code == "internal_error"
