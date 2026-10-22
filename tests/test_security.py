from app.core.security import create_session, hash_password, read_session, verify_password


def test_password_hash_round_trip() -> None:
    encoded = hash_password("correct-horse-battery-staple")
    assert encoded != "correct-horse-battery-staple"
    assert verify_password("correct-horse-battery-staple", encoded)
    assert not verify_password("wrong-password", encoded)


def test_session_round_trip() -> None:
    token = create_session(42)
    assert read_session(token) == 42
    assert read_session("not-a-session") is None
