from datetime import timedelta

import pytest

from app.core.errors import AuthenticationError
from app.core.security import (
    TokenType,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)

SECRET = "unit-test-secret"
ALG = "HS256"


def test_password_hash_roundtrip() -> None:
    h = hash_password("neet2026!")
    assert h != "neet2026!"
    assert verify_password("neet2026!", h) is True
    assert verify_password("wrong", h) is False


def test_token_roundtrip_carries_claims() -> None:
    token = create_token(
        "user-123", token_type=TokenType.ACCESS, secret=SECRET, algorithm=ALG,
        expires_delta=timedelta(minutes=5), extra_claims={"role": "student"},
    )
    payload = decode_token(token, secret=SECRET, algorithm=ALG, expected_type=TokenType.ACCESS)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "student"
    assert "jti" in payload


def test_expired_token_rejected() -> None:
    token = create_token(
        "u", token_type=TokenType.ACCESS, secret=SECRET, algorithm=ALG,
        expires_delta=timedelta(seconds=-1),
    )
    with pytest.raises(AuthenticationError):
        decode_token(token, secret=SECRET, algorithm=ALG)


def test_wrong_token_type_rejected() -> None:
    token = create_token(
        "u", token_type=TokenType.REFRESH, secret=SECRET, algorithm=ALG,
        expires_delta=timedelta(minutes=5),
    )
    with pytest.raises(AuthenticationError):
        decode_token(token, secret=SECRET, algorithm=ALG, expected_type=TokenType.ACCESS)
