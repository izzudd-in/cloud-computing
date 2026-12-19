import uuid

import pytest


def save(client, note, revision, title="", body=""):
    return client.submit(
        f"/notes/{note}", json=True, revision=str(revision), title=title, body=body
    )


def test_write_edit_and_delete(alice):
    note = alice.write("Groceries", "flour")
    assert "flour" in alice.get(f"/notes/{note}").text
    response = alice.submit(f"/notes/{note}", revision="1", title="Groceries", body="sugar")
    assert response.headers["location"] == f"/notes/{note}"
    page = alice.get(f"/notes/{note}").text
    assert "sugar" in page and "flour" not in page
    assert alice.submit(f"/notes/{note}/delete").headers["location"] == "/notes"
    assert alice.get(f"/notes/{note}").status_code == 404


def test_autosave_returns_the_new_revision_and_list_item(alice):
    note = alice.write("Groceries")
    reply = save(alice, note, 1, "Groceries <b>", "sugar").json()
    assert reply["revision"] == 2
    assert "Groceries &lt;b&gt;" in reply["item"]


def test_search_finds_title_and_body_in_any_case(alice):
    alice.write("Groceries", "flour")
    alice.write("Holiday", "100% sun")
    for search, found, not_found in [
        ("GROCER", "Groceries", "Holiday"),
        ("sun", "Holiday", "Groceries"),
        ("100%", "Holiday", "Groceries"),
    ]:
        page = alice.get("/notes", params={"q": search}).text
        assert found in page and not_found not in page
    assert "No notes with “zebra”" in alice.get("/notes", params={"q": "zebra"}).text


def test_note_content_is_escaped(alice):
    attack = "</textarea><script>alert(1)</script>"
    note = alice.write(attack, attack)
    for path in (f"/notes/{note}", "/notes", "/notes?q=%3Cscript%3E"):
        page = alice.get(path)
        assert "<script>alert" not in page.text
        assert "&lt;script&gt;alert" in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]


def test_leading_newline_and_special_characters_survive(alice, db):
    body = "\n  indented\ttab ☂ 日本語\r\nlast\x00"
    note = alice.write("Odd", body)
    stored = db.execute("SELECT body FROM notes WHERE id = %s", (note,)).fetchone()[0]
    assert stored == "\n  indented\ttab ☂ 日本語\nlast"
    assert f'aria-label="Note">\n{stored}</textarea>' in alice.get(f"/notes/{note}").text


def test_second_window_cannot_overwrite_silently(alice):
    note = alice.write("Plan", "one")
    assert save(alice, note, 1, "Plan", "two").status_code == 200
    conflict = save(alice, note, 1, "Plan", "three")
    assert conflict.status_code == 409
    assert "another window" in conflict.json()["error"]
    page = alice.submit(f"/notes/{note}", revision="1", title="Plan", body="three")
    assert page.status_code == 409 and "three" in page.text  # The text is not lost.


def test_repeating_a_save_after_a_lost_reply_is_harmless(alice, db):
    note = str(uuid.uuid4())
    for _ in range(2):
        reply = alice.submit("/notes", json=True, id=note, title="Once", body="")
        assert (reply.status_code, reply.json()["revision"]) == (200, 1)
    for _ in range(2):
        reply = save(alice, note, 1, "Twice")
        assert (reply.status_code, reply.json()["revision"]) == (200, 2)
    assert db.execute("SELECT count(*) FROM notes").fetchone()[0] == 1


def test_empty_and_oversized_notes_are_explained(alice):
    assert alice.submit("/notes", id=str(uuid.uuid4()), title=" ", body="\n").status_code == 422
    note = alice.write("Plan")
    assert "Shorten it to 200" in save(alice, note, 1, "x" * 201).json()["error"]
    reply = save(alice, note, 1, "Plan", "x" * 50_001)
    assert reply.status_code == 422 and "50,001 characters" in reply.json()["error"]
    assert save(alice, note, 1, "Plan", "é" * 50_000).status_code == 200
    assert save(alice, note, 1, "Plan", "x" * 1_100_000).status_code == 413


def test_chunked_body_cannot_avoid_the_size_limit(alice):
    chunks = (b"x" * 100_000 for _ in range(20))
    response = alice.post(
        "/notes",
        content=chunks,
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code in (400, 413)


@pytest.mark.parametrize("path", ["/notes/1", "/notes/not-a-note", "/nowhere"])
def test_unknown_addresses_are_404(alice, path):
    assert alice.get(path).status_code == 404


def test_long_lists_load_in_steps(alice, db):
    db.execute(
        "INSERT INTO notes (customer_id, id, title, body)"
        " SELECT id, gen_random_uuid(), 'Note', '' FROM customers, generate_series(1, 120)"
    )
    page = alice.get("/notes").text
    assert page.count("data-note=") == 100 and "Show older notes" in page
    page = alice.get("/notes?show=200").text
    assert page.count("data-note=") == 120 and "Show older notes" not in page


@pytest.mark.parametrize(
    "path", ["/notes", "/notes/{note}", "/notes/{note}/delete", "/logout", "/login", "/signup"]
)
@pytest.mark.parametrize("token", ["", "0" * 64, "☂"])
def test_every_form_needs_its_csrf_token(alice, path, token):
    note = alice.write("Plan")
    fields = {"id": str(uuid.uuid4()), "title": "x", "revision": "1", "csrf": token}
    fields |= {"email": "alice@example.com", "password": "correct horse battery"}
    response = alice.post(path.format(note=note), data=fields | {"workspace": "x"})
    assert response.status_code == 403
    assert alice.get(f"/notes/{note}").status_code == 200


def test_csrf_token_of_another_session_is_refused(alice, bob):
    note = alice.write("Plan")
    response = alice.post(f"/notes/{note}/delete", data={"csrf": bob.csrf("/notes")})
    assert response.status_code == 403
