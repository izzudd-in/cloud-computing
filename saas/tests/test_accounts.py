import pytest
from conftest import PASSWORD, Browser, settings

from app.main import create_app


def test_sign_up_goes_straight_to_the_notes(browser):
    client = browser()
    response = client.sign_up("Alpha Bakery", "alice@example.com")
    assert (response.status_code, response.headers["location"]) == (303, "/notes")
    page = client.get("/notes").text
    assert "Alpha Bakery" in page
    assert "Version 0123456<" in page


def test_log_out_ends_the_session_on_the_server(alice, browser):
    stolen = dict(alice.cookies)
    assert alice.submit("/logout").headers["location"] == "/login"
    assert alice.get("/notes").headers["location"] == "/login"
    other = browser()
    other.cookies.update(stolen)
    assert other.get("/notes").headers["location"] == "/login"


def test_log_in_again_after_logging_out(alice):
    alice.submit("/logout")
    assert alice.log_in(" Alice@Example.com ").headers["location"] == "/notes"
    assert "Alpha Bakery" in alice.get("/notes").text


def test_session_works_on_another_replica(alice, browser, other_replica):
    note = alice.write("Written on the first replica")
    moved = browser(other_replica)
    moved.cookies.update(dict(alice.cookies))
    assert "Written on the first replica" in moved.get(f"/notes/{note}").text


def test_expired_session_is_refused(alice, db):
    db.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert alice.get("/notes").headers["location"] == "/login"


def test_wrong_password_and_unknown_email_look_the_same(alice, browser):
    wrong = browser().log_in("alice@example.com", "wrong password")
    unknown = browser().log_in("nobody@example.com", "wrong password")
    assert wrong.status_code == unknown.status_code == 401
    assert "Wrong email or password" in wrong.text
    assert "Wrong email or password" in unknown.text


def test_email_can_only_be_used_once(alice, browser):
    response = browser().sign_up("Copycat", "ALICE@example.com")
    assert response.status_code == 409
    assert "Log in instead" in response.text


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"workspace": "  "}, "Enter a workspace name"),
        ({"email": "not-an-email"}, "Enter an email address"),
        ({"password": "short"}, "Use 8 to 200 characters"),
    ],
)
def test_sign_up_explains_what_to_fix(browser, fields, message):
    valid = {"workspace": "Alpha", "email": "alice@example.com", "password": PASSWORD}
    response = browser().submit("/signup", "/signup", **(valid | fields))
    assert response.status_code == 422
    assert message in response.text


def test_passwords_and_session_tokens_are_not_stored_readably(alice, db):
    stored = db.execute("SELECT password_hash FROM customers").fetchone()[0]
    assert stored.startswith("$argon2id$")
    tokens = {row[0] for row in db.execute("SELECT token_hash FROM sessions")}
    assert tokens.isdisjoint(alice.cookies.values())


def test_login_limit_is_shared_between_replicas(alice, browser, app, other_replica):
    for attempt in range(10):
        replica = (app, other_replica)[attempt % 2]
        assert browser(replica).log_in("alice@example.com", "wrong").status_code == 401
    for replica in (app, other_replica):
        blocked = browser(replica).log_in("alice@example.com")
        assert blocked.status_code == 429
        assert "Wait 10 minutes" in blocked.text
    assert browser().log_in("bob@example.com").status_code == 401  # Others are unaffected.


def test_login_limit_ends_and_success_resets_it(alice, browser, db):
    for _ in range(11):
        browser().log_in("alice@example.com", "wrong")
    db.execute("UPDATE login_attempts SET window_start = now() - interval '11 minutes'")
    assert browser().log_in("alice@example.com").status_code == 303
    assert db.execute("SELECT count(*) FROM login_attempts").fetchone()[0] == 0


def test_made_up_forwarded_addresses_do_not_avoid_the_limit(alice, browser):
    for number in range(10):
        client = browser()
        client.headers["x-forwarded-for"] = f"made-up-{number}, real-address"
        client.log_in("alice@example.com", "wrong")
    client = browser()
    client.headers["x-forwarded-for"] = "another, real-address"
    assert client.log_in("alice@example.com").status_code == 429


@pytest.mark.parametrize("secure", [True, False])
def test_secure_cookie_flag_is_configurable(secure):
    app = create_app(settings(cookie_secure=secure))
    with Browser(app) as client:
        cookie = client.get("/login").headers["set-cookie"].lower()
    assert ("; secure" in cookie) is secure
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_cookie_names_differ_between_environments():
    """Staging and production share a host name, so browsers would mix up equal names."""
    names = set()
    for key in ("s" * 32, "p" * 32):
        with Browser(create_app(settings(secret_key=key))) as client:
            client.get("/login")
            names |= set(client.cookies.keys())
    assert len(names) == 2
