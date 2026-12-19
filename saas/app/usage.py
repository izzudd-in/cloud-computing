"""Usage per customer: requests served and notes stored."""

import random
from datetime import datetime

from .accounts import Customer

SHARDS = 16
_shard = random.randrange(SHARDS)  # noqa: S311 - spreads load, not a secret


def authenticate_and_count(conn, token_hash: str) -> Customer | None:
    """Find the session's customer and count this request, in one round trip.

    The count is committed before the request is handled, so no answered request is missed
    and a replica that dies takes no counts with it. The commit does not wait for the disk:
    only a crash of PostgreSQL itself could lose the last fraction of a second of counts.
    """
    row = conn.execute(
        """
        WITH customer AS (
            SELECT c.id, c.workspace, c.email
            FROM sessions s JOIN customers c ON c.id = s.customer_id
            WHERE s.token_hash = %s AND s.expires_at > now()
        ), counted AS (
            INSERT INTO usage_requests AS u (customer_id, hour, shard, requests)
            SELECT id, date_trunc('hour', now(), 'UTC'), %s, 1 FROM customer
            ON CONFLICT (customer_id, hour, shard) DO UPDATE SET requests = u.requests + 1
        )
        SELECT id, workspace, email, set_config('synchronous_commit', 'off', true) FROM customer
        """,
        (token_hash, _shard),
    ).fetchone()
    return Customer(row["id"], row["workspace"], row["email"]) if row else None


def report(conn, since: datetime | None = None, until: datetime | None = None) -> list[dict]:
    """Requests in [since, until), by whole UTC hours, and notes stored right now."""
    return conn.execute(
        """
        SELECT c.id::text AS customer_id, c.workspace,
               coalesce(r.requests, 0)::bigint AS requests, coalesce(n.notes, 0) AS notes
        FROM customers c
        LEFT JOIN (
            SELECT customer_id, sum(requests) AS requests FROM usage_requests
            WHERE (%(since)s::timestamptz IS NULL OR hour >= %(since)s)
              AND (%(until)s::timestamptz IS NULL OR hour < %(until)s)
            GROUP BY customer_id
        ) r ON r.customer_id = c.id
        LEFT JOIN (
            SELECT customer_id, count(*) AS notes FROM notes GROUP BY customer_id
        ) n ON n.customer_id = c.id
        ORDER BY c.created_at, c.id
        """,
        {"since": since, "until": until},
    ).fetchall()
