"""The only module that reads or writes notes.

Every operation is a method of CustomerNotes, which cannot be built without a customer ID.
A route therefore has no way to reach a note without saying whose it is.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

TITLE_MAX = 200
BODY_MAX = 50_000


class EditConflict(Exception):
    """The note changed since the caller last read it."""


@dataclass(frozen=True)
class Note:
    id: UUID
    title: str
    body: str
    revision: int
    updated_at: datetime


@dataclass(frozen=True)
class NoteSummary:
    id: UUID
    title: str
    preview: str
    updated_at: datetime

    @property
    def heading(self) -> str:
        return self.title or next(iter(self.preview.split("\n")), "") or "Untitled"

    @property
    def excerpt(self) -> str:
        text = self.preview if self.title else self.preview.partition("\n")[2]
        return " ".join(text.split())


def summarize(note: Note) -> NoteSummary:
    return NoteSummary(note.id, note.title, note.body.strip()[:160], note.updated_at)


class CustomerNotes:
    def __init__(self, conn, customer_id: UUID):
        if not isinstance(customer_id, UUID):
            raise TypeError("CustomerNotes needs the ID of a customer")
        self._conn = conn
        self._customer_id = customer_id

    def recent(self, search: str = "", limit: int = 100) -> tuple[list[NoteSummary], bool]:
        """The newest notes, and whether there are more than `limit`."""
        pattern = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = self._conn.execute(
            r"SELECT id, title, left(btrim(body, E' \n\t'), 160) AS preview, updated_at FROM notes"
            " WHERE customer_id = %(customer)s"
            " AND (%(search)s = '' OR title ILIKE %(pattern)s OR body ILIKE %(pattern)s)"
            " ORDER BY updated_at DESC, id LIMIT %(limit)s",
            {
                "customer": self._customer_id,
                "search": search,
                "pattern": f"%{pattern}%",
                "limit": limit + 1,
            },
        ).fetchall()
        return [NoteSummary(**row) for row in rows[:limit]], len(rows) > limit

    def get(self, note_id: UUID) -> Note | None:
        row = self._conn.execute(
            "SELECT id, title, body, revision, updated_at FROM notes"
            " WHERE customer_id = %s AND id = %s",
            (self._customer_id, note_id),
        ).fetchone()
        return Note(**row) if row else None

    def create(self, note_id: UUID, title: str, body: str) -> Note:
        """Create a note. Repeating the same call after a lost reply is harmless."""
        row = self._conn.execute(
            "INSERT INTO notes (customer_id, id, title, body) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (customer_id, id) DO NOTHING"
            " RETURNING id, title, body, revision, updated_at",
            (self._customer_id, note_id, title, body),
        ).fetchone()
        if row:
            return Note(**row)
        return self._already_saved(self.get(note_id), title, body)

    def update(self, note_id: UUID, revision: int, title: str, body: str) -> Note | None:
        """Save a new text over `revision`. Returns None if there is no such note."""
        row = self._conn.execute(
            "UPDATE notes SET title = %s, body = %s, revision = revision + 1, updated_at = now()"
            " WHERE customer_id = %s AND id = %s AND revision = %s"
            " RETURNING id, title, body, revision, updated_at",
            (title, body, self._customer_id, note_id, revision),
        ).fetchone()
        if row:
            return Note(**row)
        current = self.get(note_id)
        return self._already_saved(current, title, body) if current else None

    def delete(self, note_id: UUID) -> bool:
        cursor = self._conn.execute(
            "DELETE FROM notes WHERE customer_id = %s AND id = %s", (self._customer_id, note_id)
        )
        return cursor.rowcount == 1

    @staticmethod
    def _already_saved(current: Note | None, title: str, body: str) -> Note:
        if current and (current.title, current.body) == (title, body):
            return current
        raise EditConflict
