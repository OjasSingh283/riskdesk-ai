"""Create the initial RiskDesk AI schema.

Revision ID: 0001_initial
Revises:
"""
from collections.abc import Sequence
from typing import Union

from alembic import op

from app.db.models import Base

revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
