"""PostgreSQL session-level advisory lock for single-leader demo simulation."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import struct

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import DatabaseManager

logger = logging.getLogger(__name__)


def compute_advisory_lock_id(match_id: str) -> int:
    """Compute a stable signed 64-bit PostgreSQL advisory lock key for `match_id`."""
    digest = hashlib.sha256(f"krikbuzz:sim:{match_id}".encode()).digest()
    return int(struct.unpack(">q", digest[:8])[0])


class SimulatorLeaderLock:
    """Holds a dedicated AUTOCOMMIT connection owning `pg_try_advisory_lock`.

    PostgreSQL advisory locks are session-scoped: we hold one dedicated
    connection outside any open transaction so the server never stays
    `idle in transaction`, and release + close it unconditionally on exit,
    cancellation, or failure.
    """

    def __init__(self, db: DatabaseManager, match_id: str) -> None:
        self._db = db
        self.match_id = match_id
        self.lock_id = compute_advisory_lock_id(match_id)
        self._conn: AsyncConnection | None = None

    @property
    def is_held(self) -> bool:
        return self._conn is not None

    async def try_acquire(self) -> bool:
        if self._conn is not None:
            return True
        raw_conn = await self._db.engine.connect()
        try:
            conn = await raw_conn.execution_options(isolation_level="AUTOCOMMIT")
            acquired = bool(
                await conn.scalar(
                    text("SELECT pg_try_advisory_lock(:lock_id)"),
                    {"lock_id": self.lock_id},
                )
            )
            if not acquired:
                await conn.close()
                return False
            self._conn = conn
            logger.info(
                "Acquired simulator leader lock for match_id=%s (lock_id=%d)",
                self.match_id,
                self.lock_id,
            )
            return True
        except Exception:
            with contextlib.suppress(Exception):
                await raw_conn.close()
            raise

    async def verify_alive(self) -> bool:
        """Ensure the lock-owning session is still connected to PostgreSQL."""
        if self._conn is None:
            return False
        try:
            await self._conn.execute(text("SELECT 1"))
            return True
        except Exception:
            logger.warning(
                "Simulator leader lock connection lost for match_id=%s",
                self.match_id,
            )
            await self.release()
            return False

    async def release(self) -> None:
        conn = self._conn
        self._conn = None
        if conn is None:
            return
        try:
            await conn.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": self.lock_id},
            )
            logger.info(
                "Released simulator leader lock for match_id=%s (lock_id=%d)",
                self.match_id,
                self.lock_id,
            )
        except Exception:
            logger.warning(
                "Failed to explicitly unlock advisory lock for match_id=%s; closing connection",
                self.match_id,
            )
        finally:
            with contextlib.suppress(Exception):
                await conn.close()
