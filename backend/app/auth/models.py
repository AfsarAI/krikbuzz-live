"""SQLAlchemy ORM model for application users."""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin

UserRole = Literal["fan", "admin"]


class User(TimestampMixin, Base):
    """Registered fan or administrator account.

    Database constraints enforce:
    - Normalized lowercased, trimmed email (`email = lower(btrim(email))`).
    - Case-insensitive uniqueness (`UNIQUE(email)` plus functional unique index on `lower(email)`).
    - Non-empty display name (`btrim(name) <> ''`).
    - Explicit role domain (`fan` | `admin`) via CHECK constraint instead of rigid PG ENUM.
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "email = lower(btrim(email)) AND char_length(email) BETWEEN 3 AND 254",
            name="email_normalized",
        ),
        CheckConstraint(
            "char_length(btrim(name)) BETWEEN 1 AND 100",
            name="name_non_empty",
        ),
        CheckConstraint(
            "role IN ('fan', 'admin')",
            name="role_valid",
        ),
        Index("uq_users_email_lower", func.lower(text("email")), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email: Mapped[str] = mapped_column(
        String(254),
        nullable=False,
        unique=True,
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="fan",
        server_default=text("'fan'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    def __repr__(self) -> str:
        # Intentionally omit password_hash and email from repr logs.
        return f"<User id={self.id} role={self.role} is_active={self.is_active}>"
