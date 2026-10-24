"""Add office attachments without changing existing conversations or personnel."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.database import engine
from db.models.internal_chat import InternalAttachment
import db.models  # noqa: F401


def upgrade():
    with engine.begin() as connection:
        InternalAttachment.__table__.create(connection, checkfirst=True)


if __name__ == "__main__":
    upgrade()
