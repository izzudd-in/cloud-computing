"""Tests run against a real PostgreSQL, given as TEST_DATABASE_URL."""

import os
import re
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DATABASE_URL = os.environ["TEST_DATABASE_URL"]
SECRET_KEY = "a-test-secret-that-is-long-enough-to-use"
USAGE_TOKEN = "test-usage-token"
PASSWORD = "correct horse battery"


def settings(**changes) -> Settings:
    values = {
        "database_url": DATABASE_URL,
        "secret_key": SECRET_KEY,
        "usage_token": USAGE_TOKEN,
        "version": "0123456789abcdef",
    }
    return Settings(**(values | changes))


@pytest.fixture(scope="session")
def app():
    """One replica."""
    app = create_app(settings())
    with TestClient(app):
        yield app


@pytest.fixture(scope="session")
def other_replica():
    """A second replica on the same database, sharing nothing else."""
    app = create_app(settings())
    with TestClient(app):
        yield app


@pytest.fixture
def db():
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        yield conn


@pytest.fixture(autouse=True)
def empty_database(app, db):
    db.execute("TRUNCATE customers, sessions, notes, login_attempts, usage_requests")


class Browser(TestClient):
    """A client that keeps cookies and fills in CSRF tokens, like a browser does."""

    def __init__(self, app):
        super().__init__(app, follow_redirects=False, raise_server_exceptions=False)

    def csrf(self, path: str) -> str:
        return re.search(r'name="csrf" value="(\w+)"', self.get(path).text)[1]

    def submit(self, path: str, form_page: str = "/notes/new", json: bool = False, **fields):
        headers = {"accept": "application/json"} if json else {}
        data = {"csrf": self.csrf(form_page)} | fields
        return self.post(path, data=data, headers=headers)

    def sign_up(self, workspace: str, email: str, password: str = PASSWORD):
        return self.submit(
            "/signup", "/signup", workspace=workspace, email=email, password=password
        )

    def log_in(self, email: str, password: str = PASSWORD):
        return self.submit("/login", "/login", email=email, password=password)

    def write(self, title: str, body: str = "") -> str:
        """Create a note and return its ID."""
        note_id = str(uuid.uuid4())
        assert self.submit("/notes", id=note_id, title=title, body=body).status_code == 303
        return note_id


@pytest.fixture
def browser(app):
    return lambda replica=app: Browser(replica)


@pytest.fixture
def alice(browser):
    client = browser()
    assert client.sign_up("Alpha Bakery", "alice@example.com").status_code == 303
    return client


@pytest.fixture
def bob(browser):
    client = browser()
    assert client.sign_up("Beta Cycles", "bob@example.com").status_code == 303
    return client
