"""Small idempotent schema upgrades used by the local development boot path."""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection


def upgrade_existing_schema(connection: Connection) -> None:
    """Add columns introduced after the initial MVP without dropping user data."""
    inspector = inspect(connection)
    additions = {
        "orders": {
            "stop_loss": "NUMERIC(24, 8) NULL",
            "take_profit": "NUMERIC(24, 8) NULL",
        },
        "positions": {
            "stop_loss": "NUMERIC(24, 8) NULL",
            "take_profit": "NUMERIC(24, 8) NULL",
        },
    }
    # MySQL accepts backtick quoting; PostgreSQL/SQLite use double quotes.
    quote = "`" if connection.dialect.name == "mysql" else '"'
    for table, columns in additions.items():
        existing = (
            {column["name"] for column in inspector.get_columns(table)}
            if inspector.has_table(table)
            else set()
        )
        for column, definition in columns.items():
            if column not in existing:
                connection.execute(
                    text(
                        f"ALTER TABLE {quote}{table}{quote} "
                        f"ADD COLUMN {quote}{column}{quote} {definition}"
                    )
                )
