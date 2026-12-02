from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import blake2b
from uuid import UUID

from sqlalchemy import text

from sawakli.db.session import engine


def _lock_key(job_id: UUID) -> int:
    digest = blake2b(job_id.bytes, digest_size=8, person=b"wk-ai-run").digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


@contextmanager
def job_execution_guard(job_id: UUID) -> Iterator[bool]:
    """Hold a PostgreSQL session lock while one Worker executes a job attempt."""
    key = _lock_key(job_id)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"),
                {"key": key},
            ).scalar_one()
        )
        try:
            yield acquired
        finally:
            if acquired:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": key},
                )
