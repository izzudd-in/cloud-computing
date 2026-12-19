"""Database connections and schema migrations."""

import logging
import threading
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger("notes.db")

MIGRATIONS = Path(__file__).parent / "migrations"
MIGRATION_LOCK = 7_203_114  # Any constant works, as long as every version uses the same one.


class DatabaseUnavailable(Exception):
    pass


class Database:
    def __init__(self, url: str, pool_max: int):
        self.migrated = threading.Event()
        self.pool = ConnectionPool(
            url,
            min_size=1,
            max_size=pool_max,
            open=False,
            timeout=4,
            # Test each connection before use, so one that died while idle is replaced.
            check=ConnectionPool.check_connection,
            # Give up on a reconnect attempt quickly. The default backs off for minutes;
            # this way the next request after an outage starts a fresh attempt.
            reconnect_timeout=5,
            kwargs={
                "row_factory": dict_row,
                "application_name": "notes",
                "connect_timeout": 3,
                # Notice a database host that vanished without closing its connections.
                "keepalives_idle": 10,
                "keepalives_interval": 5,
                "keepalives_count": 3,
                "tcp_user_timeout": 5000,
                "options": "-c statement_timeout=10000",
            },
        )

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close(timeout=3)

    @contextmanager
    def connection(self):
        """A connection holding one transaction: committed on success, else rolled back."""
        if not self.migrated.is_set():
            raise DatabaseUnavailable("migrations have not finished")
        with self._connect() as conn:
            yield conn

    @contextmanager
    def _connect(self):
        try:
            with self.pool.connection() as conn:
                yield conn
        except psycopg.OperationalError as error:
            raise DatabaseUnavailable(str(error)) from error

    def migrate(self) -> None:
        with self._connect() as conn:
            apply_migrations(conn)
        self.migrated.set()

    def ping(self) -> None:
        with self.connection() as conn:
            conn.execute("SELECT 1")


def apply_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS) -> None:
    """Apply missing migrations. Replicas starting together take turns on the lock."""
    conn.execute("SET LOCAL statement_timeout = '60s'")
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
    # A schema change queues behind running queries and blocks the ones after it.
    # Fail and retry instead of holding up the version that is still serving.
    conn.execute("SET LOCAL lock_timeout = '3s'")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    applied = {row["name"] for row in conn.execute("SELECT name FROM schema_migrations")}
    for path in sorted(directory.glob("*.sql")):
        if path.name not in applied:
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            log.info("applied migration %s", path.name)
