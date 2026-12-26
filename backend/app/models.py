"""Central ORM model registry for Alembic autogenerate.

As domain slices are implemented, import their SQLAlchemy models here so
`alembic revision --autogenerate` discovers every table automatically.
"""

from app.ai.models import AICommentaryCache, AIUsageLog, InningsSummary  # noqa: F401
from app.auth.models import User  # noqa: F401
from app.chat.models import ChatMessage  # noqa: F401
from app.core.database import Base
from app.matches.models import Delivery, Innings, Match  # noqa: F401
from app.predictions.models import OverSettlement, Prediction  # noqa: F401

__all__ = [
    "AICommentaryCache",
    "AIUsageLog",
    "Base",
    "ChatMessage",
    "Delivery",
    "Innings",
    "InningsSummary",
    "Match",
    "OverSettlement",
    "Prediction",
    "User",
]
