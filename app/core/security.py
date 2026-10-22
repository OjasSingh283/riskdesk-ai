"""Authentication helpers and development-safe login throttling."""
from __future__ import annotations
import base64, hashlib, hmac, secrets, time
from collections import defaultdict, deque
from itsdangerous import URLSafeTimedSerializer
from app.core.config import settings

_SESSION_SALT = "riskdesk-session-v1"
_login_attempts: dict[str, deque[float]] = defaultdict(deque)

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240_000)
    return f"pbkdf2_sha256$240000${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"
def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_text, digest_text = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256": return False
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(digest_text.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def login_allowed(key: str, limit: int = 10, window_seconds: int = 300) -> bool:
    now = time.monotonic()
    attempts = _login_attempts[key]
    while attempts and now - attempts[0] > window_seconds:
        attempts.popleft()
    if len(attempts) >= limit:
        return False
    attempts.append(now)
    return True

def session_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret.get_secret_value(), salt=_SESSION_SALT)
def create_session(user_id: int) -> str:
    return session_serializer().dumps({"user_id": user_id})
def read_session(value: str | None) -> int | None:
    if not value: return None
    try: return int(session_serializer().loads(value, max_age=60 * 60 * 24 * 14)["user_id"])
    except Exception: return None
