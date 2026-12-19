"""Configuration, health checks, migrations and database outages."""

import re
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import DATABASE_URL, SECRET_KEY, Browser, settings
from psycopg.rows import dict_row

from app import config
from app.db import MIGRATIONS, apply_migrations
from app.main import create_app

REQUIRED = {"DATABASE_URL": "postgresql://db/notes", "SECRET_KEY": SECRET_KEY}


def test_health_reports_the_version(browser):
    assert browser().get("/health").json() == {"status": "ok", "version": "0123456789abcdef"}
    assert browser().head("/health").status_code == 200
    assert browser().get("/ready").status_code == 200


def test_without_a_database_the_app_is_alive_but_not_ready(monkeypatch):
    monkeypatch.setattr("app.main.asyncio.wait", lambda tasks, timeout: _no_wait())
    url = "postgresql://nobody@127.0.0.1:1/none"
    with Browser(create_app(settings(database_url=url))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        client.cookies.set(next(iter(_session_cookie())), "anything")
        page = client.get("/notes")
        assert page.status_code == 503
        assert "The database is not answering" in page.text
        assert page.headers["retry-after"] == "3"


async def _no_wait():
    return set(), set()


def _session_cookie():
    from app import security

    return {"notes_" + security.sign(SECRET_KEY, "cookie", "")[:8]}


def test_recovers_when_the_server_drops_every_connection(alice, db):
    db.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'notes'"
    )
    assert alice.get("/notes").status_code == 200


@pytest.mark.parametrize("missing", REQUIRED)
def test_missing_configuration_is_named(missing):
    with pytest.raises(config.ConfigError, match=missing):
        config.load({key: value for key, value in REQUIRED.items() if key != missing})


@pytest.mark.parametrize(
    "bad", [{"SECRET_KEY": "short"}, {"COOKIE_SECURE": "maybe"}, {"DB_POOL_MAX": "0"}]
)
def test_bad_configuration_is_refused(bad):
    with pytest.raises(config.ConfigError, match=next(iter(bad))):
        config.load(REQUIRED | bad)


@pytest.fixture
def empty_schema(db):
    """A second, empty database for migration tests."""
    db.execute("DROP DATABASE IF EXISTS migrations")
    db.execute("CREATE DATABASE migrations")
    yield psycopg.conninfo.make_conninfo(DATABASE_URL, dbname="migrations")
    db.execute("DROP DATABASE migrations WITH (FORCE)")


def test_replicas_starting_together_migrate_once(empty_schema):
    def start(_):
        with psycopg.connect(empty_schema, row_factory=dict_row) as conn:
            apply_migrations(conn)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(start, range(6)))
    with psycopg.connect(empty_schema) as conn:
        names = [row[0] for row in conn.execute("SELECT name FROM schema_migrations")]
    assert sorted(names) == sorted(path.name for path in MIGRATIONS.glob("*.sql"))


def test_failed_migration_leaves_nothing_behind(empty_schema, tmp_path):
    (tmp_path / "0001_half.sql").write_text("CREATE TABLE half (id int); SELECT broken;")
    with (
        pytest.raises(psycopg.errors.UndefinedColumn),
        psycopg.connect(empty_schema, row_factory=dict_row) as conn,
    ):
        apply_migrations(conn, tmp_path)
    with psycopg.connect(empty_schema) as conn:
        assert conn.execute("SELECT to_regclass('half')").fetchone()[0] is None


def test_migrations_only_add():
    """The previous version must keep working, so nothing is removed, renamed or tightened."""
    forbidden = re.compile(
        r"\b(DROP|RENAME|TRUNCATE|DELETE|ALTER\s+COLUMN|SET\s+NOT\s+NULL)\b", re.IGNORECASE
    )
    for path in MIGRATIONS.glob("*.sql"):
        sql = re.sub(r"--.*", "", path.read_text())
        assert not forbidden.search(sql), path.name
        for column in re.findall(r"ADD\s+COLUMN[^,;]*", sql, re.IGNORECASE):
            assert "NOT NULL" not in column.upper() or "DEFAULT" in column.upper(), path.name
