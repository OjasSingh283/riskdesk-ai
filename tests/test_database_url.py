import pytest

from app.core.database_url import database_backend, normalize_database_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
        ("postgres://u:p@host/db", "postgresql+asyncpg://u:p@host/db"),
        ("mysql://u:p@host:3306/db", "mysql+aiomysql://u:p@host:3306/db"),
        ("sqlite:///./riskdesk.db", "sqlite+aiosqlite:///./riskdesk.db"),
        (
            "postgresql+asyncpg://u:p@host/db",
            "postgresql+asyncpg://u:p@host/db",
        ),
    ],
)
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_normalize_rejects_unknown_scheme():
    with pytest.raises(ValueError):
        normalize_database_url("oracle://u:p@host/db")


def test_normalize_rejects_empty():
    with pytest.raises(ValueError):
        normalize_database_url("  ")


def test_database_backend():
    assert database_backend("postgresql+asyncpg://h/db") == "postgresql"
    assert database_backend("mysql+aiomysql://h/db") == "mysql"
