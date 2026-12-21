"""Builds the application: startup, shutdown, health checks and error pages."""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import config, web
from .db import Database, DatabaseUnavailable

log = logging.getLogger("notes")

MAX_REQUEST_BYTES = 1_000_000  # nginx's default limit, so both layers agree.

SECURITY_HEADERS = [
    (
        b"content-security-policy",
        b"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self';"
        b" img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none';"
        b" frame-ancestors 'none'",
    ),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
]


class RequestTooLarge(Exception):
    pass


class HttpRules:
    """Limits the request size, and adds security and cache headers to every response."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > MAX_REQUEST_BYTES:
            response = web.problem(Request(scope), 413, "That is too much text to save at once.")
            return await response(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_REQUEST_BYTES:
                raise RequestTooLarge
            return message

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                # Static files are revalidated rather than cached by version: during a rolling
                # update the page and its stylesheet may come from different versions.
                static = scope["path"].startswith("/static/")
                cache = (b"cache-control", b"no-cache" if static else b"no-store")
                message["headers"] = [*message["headers"], *SECURITY_HEADERS, cache]
            await send(message)

        await self.app(scope, limited_receive, send_with_headers)


async def _migrate_until_done(db: Database) -> None:
    while not db.migrated.is_set():
        try:
            await asyncio.to_thread(db.migrate)
        except DatabaseUnavailable as error:
            log.warning("database not ready, trying again: %s", error)
            await asyncio.sleep(2)


def create_app(settings: config.Settings) -> FastAPI:
    db = Database(settings.database_url, settings.db_pool_max)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.open()
        migration = asyncio.create_task(_migrate_until_done(db))
        # Normally this takes milliseconds and the first request finds a ready app. If the
        # database is down, start anyway: /health answers and the migration keeps trying.
        await asyncio.wait({migration}, timeout=10)
        if migration.done():
            migration.result()  # A broken migration must stop this version from starting.
        log.info("started version %s", settings.version)
        yield
        migration.cancel()
        await asyncio.to_thread(db.close)
        log.info("stopped")

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.db = db
    app.add_middleware(HttpRules)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(web.router)

    # async, so it never waits for a thread that is itself waiting for the database.
    @app.api_route("/health", methods=["GET", "HEAD"])
    async def health():
        return {"status": "ok", "version": settings.version}

    @app.api_route("/ready", methods=["GET", "HEAD"])
    def ready():
        try:
            db.ping()
        except DatabaseUnavailable:
            return JSONResponse({"status": "database unavailable"}, status_code=503)
        return {"status": "ready", "version": settings.version}

    @app.exception_handler(DatabaseUnavailable)
    def database_unavailable(request: Request, error: DatabaseUnavailable) -> Response:
        log.error("database unavailable: %s", error)
        message = "The database is not answering. Wait a few seconds, then try again."
        response = web.problem(request, 503, message)
        response.headers["Retry-After"] = "3"
        return response

    @app.exception_handler(RequestTooLarge)
    def too_large(request: Request, error: RequestTooLarge) -> Response:
        return web.problem(request, 413, "That is too much text to save at once.")

    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, error: RequestValidationError) -> Response:
        return web.problem(request, 400, "The request was incomplete. Go back and try again.")

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> Response:
        if error.status_code == 404:
            return web.problem(request, 404, web.NOT_FOUND)
        return web.problem(request, error.status_code, str(error.detail), error.headers)

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception) -> Response:
        return web.problem(request, 500, "Something went wrong on our side. Try again.")

    return app


def from_environment() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("psycopg.pool").setLevel(logging.ERROR)
    try:
        return create_app(config.load())
    except config.ConfigError as error:
        sys.exit(f"Configuration error: {error}")


def broken_on_purpose(:
    pass
