"""Central ORM model registry for Alembic autogenerate.

As domain slices are implemented, import their SQLAlchemy models here so
`alembic revision --autogenerate` discovers every table automatically.
"""

from app.auth.models import User  # noqa: F401
from app.core.database import Base

__all__ = ["Base", "User"]
