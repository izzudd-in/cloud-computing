"""Customers, their sessions, and the login rate limit."""

import uuid
from dataclasses import dataclass
from uuid import UUID

import psycopg

SESSION_DAYS = 7
LOGIN_WINDOW_MINUTES = 10


class EmailTaken(Exception):
    pass


@dataclass(frozen=True)
class Customer:
    id: UUID
    workspace: str
    email: str


def create_customer(conn, workspace: str, email: str, password_hash: str) -> UUID:
    customer_id = uuid.uuid4()
    try:
        conn.execute(
            "INSERT INTO customers (id, workspace, email, password_hash) VALUES (%s, %s, %s, %s)",
            (customer_id, workspace, email, password_hash),
        )
    except psycopg.errors.UniqueViolation as error:
        raise EmailTaken from error
    return customer_id


def find_login(conn, email: str) -> tuple[UUID | None, str | None]:
    row = conn.execute(
        "SELECT id, password_hash FROM customers WHERE email = %s", (email,)
    ).fetchone()
    return (row["id"], row["password_hash"]) if row else (None, None)


def start_session(conn, customer_id: UUID, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE expires_at < now()")
    conn.execute(
        "INSERT INTO sessions (token_hash, customer_id, expires_at)"
        " VALUES (%s, %s, now() + make_interval(days => %s))",
        (token_hash, customer_id, SESSION_DAYS),
    )


def end_session(conn, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


def find_session(conn, token_hash: str) -> Customer | None:
    row = conn.execute(
        "SELECT c.id, c.workspace, c.email FROM sessions s JOIN customers c ON c.id = s.customer_id"
        " WHERE s.token_hash = %s AND s.expires_at > now()",
        (token_hash,),
    ).fetchone()
    return Customer(**row) if row else None


def count_login_attempt(conn, key: str) -> int:
    """Count an attempt in the shared database and return the total in this window."""
    row = conn.execute(
        """
        INSERT INTO login_attempts AS a (key, window_start, attempts) VALUES (%(key)s, now(), 1)
        ON CONFLICT (key) DO UPDATE SET
            attempts = CASE WHEN a.window_start < now() - make_interval(mins => %(window)s)
                            THEN 1 ELSE a.attempts + 1 END,
            window_start = CASE WHEN a.window_start < now() - make_interval(mins => %(window)s)
                                THEN now() ELSE a.window_start END
        RETURNING attempts
        """,
        {"key": key, "window": LOGIN_WINDOW_MINUTES},
    ).fetchone()
    return row["attempts"]


def clear_login_attempts(conn, keys: list[str]) -> None:
    conn.execute(
        "DELETE FROM login_attempts WHERE key = ANY(%s) OR window_start < now() - interval '1 day'",
        (keys,),
    )
