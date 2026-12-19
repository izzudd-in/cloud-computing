from concurrent.futures import ThreadPoolExecutor

from conftest import USAGE_TOKEN, Browser, settings

from app.main import create_app

AUTH = {"authorization": f"Bearer {USAGE_TOKEN}"}


def usage(client, **params):
    report = client.get("/usage", headers=AUTH, params=params).json()
    return {row["workspace"]: row for row in report["customers"]} | {"total": report["total"]}


def test_requests_add_up_across_replicas(alice, bob, browser, app, other_replica):
    cookies = dict(alice.cookies)

    def visit(number):
        client = browser((app, other_replica)[number % 2])
        client.cookies.update(cookies)
        return client.get("/notes").status_code

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(visit, range(60))) == {200}
    bob.get("/notes")

    report = usage(browser())
    assert report["Alpha Bakery"]["requests"] == 60
    assert report["Beta Cycles"]["requests"] == 1
    assert report["total"]["requests"] == 61


def test_only_authenticated_requests_count(alice, browser):
    visitor = browser()
    for path in ("/login", "/health", "/ready", "/static/app.css", "/notes"):
        visitor.get(path)
        if path != "/notes":
            alice.get(path)
    assert usage(visitor)["total"]["requests"] == 0


def test_stored_notes_follow_deletions(alice, bob, browser):
    alice.write("One")
    note = alice.write("Two")
    bob.write("Three")
    assert usage(browser())["total"]["notes"] == 3
    alice.submit(f"/notes/{note}/delete")
    report = usage(browser())
    assert (report["Alpha Bakery"]["notes"], report["Beta Cycles"]["notes"]) == (1, 1)


def test_period_selects_whole_hours(alice, browser):
    alice.get("/notes")
    assert usage(browser(), since="2000-01-01T00:00Z")["total"]["requests"] == 1
    assert usage(browser(), until="2000-01-01T00:00Z")["total"]["requests"] == 0


def test_usage_needs_the_token(alice):
    assert alice.get("/usage").status_code == 401
    assert alice.get("/usage", headers={"authorization": "Bearer wrong"}).status_code == 401
    with Browser(create_app(settings(usage_token=""))) as client:
        assert client.get("/usage", headers={"authorization": "Bearer "}).status_code == 404
