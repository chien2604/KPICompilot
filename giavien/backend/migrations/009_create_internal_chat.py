"""Add direct chat tables without changing existing data; safe to run again."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.database import engine  # noqa: E402
from db.models.internal_chat import InternalConversation, InternalMessage, InternalReadState  # noqa: E402
import db.models  # noqa: E402,F401


def upgrade():
    with engine.begin() as connection:
        for model in (InternalConversation, InternalMessage, InternalReadState):
            model.__table__.create(connection, checkfirst=True)


if __name__ == "__main__":
    upgrade()
