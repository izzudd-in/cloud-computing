"""One customer can never see, change or detect another customer's notes."""

import re
import uuid
from pathlib import Path

import pytest

from app.notes import CustomerNotes

APP = Path(__file__).parent.parent / "app"


def comparable(response):
    """A response without what differs on every page."""
    return response.status_code, re.sub(r'name="csrf" value="\w+"', "", response.text)


def test_list_shows_only_own_notes(alice, bob):
    alice.write("Alice secret recipe")
    bob.write("Bob repair log")
    assert "Alice secret recipe" in alice.get("/notes").text
    assert "Bob repair log" not in alice.get("/notes").text
    assert "Alice secret recipe" not in bob.get("/notes").text


def test_reading_anothers_note_is_the_same_as_a_missing_note(alice, bob):
    note = alice.write("Alice secret recipe")
    theirs = bob.get(f"/notes/{note}")
    missing = bob.get(f"/notes/{uuid.uuid4()}")
    assert theirs.status_code == 404
    assert comparable(theirs) == comparable(missing)


@pytest.mark.parametrize("json", [False, True])
def test_editing_anothers_note_is_the_same_as_a_missing_note(alice, bob, json):
    note = alice.write("Alice secret recipe", "flour")
    change = {"revision": "1", "title": "Taken over", "body": "", "json": json}
    theirs = bob.submit(f"/notes/{note}", **change)
    missing = bob.submit(f"/notes/{uuid.uuid4()}", **change)
    assert theirs.status_code == 404
    assert comparable(theirs) == comparable(missing)
    assert "Alice secret recipe" in alice.get(f"/notes/{note}").text


def test_too_long_edit_of_anothers_note_is_also_404(alice, bob):
    note = alice.write("Alice secret recipe")
    response = bob.submit(f"/notes/{note}", revision="1", title="x" * 500)
    assert response.status_code == 404


def test_deleting_anothers_note_is_the_same_as_a_missing_note(alice, bob):
    note = alice.write("Alice secret recipe")
    theirs = bob.submit(f"/notes/{note}/delete")
    missing = bob.submit(f"/notes/{uuid.uuid4()}/delete")
    assert theirs.status_code == 404
    assert comparable(theirs) == comparable(missing)
    assert alice.get(f"/notes/{note}").status_code == 200


def test_search_stays_inside_the_workspace(alice, bob):
    alice.write("Shared word: pineapple", "from alice")
    bob.write("Shared word: pineapple", "from bob")
    page = bob.get("/notes", params={"q": "pineapple"}).text
    assert "from bob" in page
    assert "from alice" not in page


@pytest.mark.parametrize("search", ["%", "_", "' OR '1'='1", "\\"])
def test_search_wildcards_do_not_reach_other_notes(alice, bob, search):
    alice.write("Alice secret recipe")
    assert "Alice secret recipe" not in bob.get("/notes", params={"q": search}).text


def test_reusing_anothers_note_id_creates_a_separate_note(alice, bob):
    note = alice.write("Alice secret recipe")
    response = bob.submit("/notes", id=note, title="Bob's own")
    assert response.status_code == 303  # No hint that the ID is in use elsewhere.
    assert "Alice secret recipe" in alice.get(f"/notes/{note}").text
    assert "Alice secret recipe" not in bob.get(f"/notes/{note}").text


def test_data_layer_needs_a_customer(db):
    with pytest.raises(TypeError):
        CustomerNotes(db)
    with pytest.raises(TypeError):
        CustomerNotes(db, None)


def test_only_the_data_layer_touches_the_notes_table():
    """usage.py may count notes, but nothing else may query the table."""
    query = re.compile(r"\b(FROM|JOIN|INTO|UPDATE)\s+notes\b")
    users = {path.name for path in APP.rglob("*.py") if query.search(path.read_text())}
    assert users == {"notes.py", "usage.py"}
    assert len(query.findall((APP / "usage.py").read_text())) == 1
