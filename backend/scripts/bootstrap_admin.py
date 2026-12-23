"""Secure CLI command to provision or update an administrator account.

Reads credentials from environment variables (`ADMIN_EMAIL`, `ADMIN_PASSWORD`,
`ADMIN_NAME`) or prompts interactively via stdin/getpass when run in a TTY.
Never accepts plaintext passwords as CLI arguments and never prints secrets.

Usage:
    ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD=... uv run python scripts/bootstrap_admin.py
    uv run python scripts/bootstrap_admin.py --update-existing
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from pathlib import Path

from sqlalchemy import select

# Ensure `app` package is importable when executed directly as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth.models import User  # noqa: E402
from app.auth.schemas import normalize_email, validate_display_name  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import DatabaseManager  # noqa: E402
from app.core.security import PasswordService  # noqa: E402


def _read_inputs() -> tuple[str, str, str]:
    raw_email = os.getenv("ADMIN_EMAIL", "").strip()
    raw_password = os.getenv("ADMIN_PASSWORD", "")
    raw_name = os.getenv("ADMIN_NAME", "").strip() or "Match Admin"

    if not raw_email and sys.stdin.isatty():
        raw_email = input("Admin email: ").strip()
    if not raw_password and sys.stdin.isatty():
        raw_password = getpass.getpass("Admin password (min 12 chars recommended): ")

    if not raw_email or not raw_password:
        raise ValueError(
            "ADMIN_EMAIL and ADMIN_PASSWORD must be provided via environment variables "
            "or interactive terminal prompts."
        )

    email = normalize_email(raw_email)
    name = validate_display_name(raw_name)

    if len(raw_password) < 8 or len(raw_password) > 128 or not raw_password.strip():
        raise ValueError("Admin password must be 8-128 non-blank characters.")
    if raw_password.strip().lower() == email:
        raise ValueError("Admin password must not match the admin email address.")

    return email, raw_password, name


async def bootstrap_admin(*, update_existing: bool) -> int:
    email, password, name = _read_inputs()
    settings = get_settings()
    db = DatabaseManager(settings)
    password_service = PasswordService(
        memory_cost_kib=settings.argon2_memory_cost_kib,
        max_concurrency=settings.argon2_max_concurrency,
    )

    try:
        async with db.session_factory() as session:
            existing = await session.scalar(select(User).where(User.email == email))
            if existing is not None:
                if not update_existing:
                    print(
                        f"User '{email}' already exists (role={existing.role}). "
                        "Pass --update-existing to promote/rotate credentials."
                    )
                    return 0
                existing.name = name
                existing.password_hash = await password_service.hash_password(password)
                existing.role = "admin"
                existing.is_active = True
                await session.commit()
                print(f"Updated administrator account '{email}' (id={existing.id}).")
                return 0

            admin_user = User(
                email=email,
                name=name,
                password_hash=await password_service.hash_password(password),
                role="admin",
                is_active=True,
            )
            session.add(admin_user)
            await session.commit()
            await session.refresh(admin_user)
            print(f"Created administrator account '{email}' (id={admin_user.id}).")
            return 0
    finally:
        await db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision a Krikbuzz Live administrator account.")
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Promote an existing account with matching email to admin and rotate its password.",
    )
    args = parser.parse_args()
    try:
        return asyncio.run(bootstrap_admin(update_existing=args.update_existing))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
