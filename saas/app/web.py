"""Pages and forms."""

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from . import accounts, security, usage
from .accounts import SESSION_DAYS, Customer
from .notes import BODY_MAX, TITLE_MAX, CustomerNotes, EditConflict, Note, summarize

router = APIRouter()
templates = Jinja2Templates(Path(__file__).parent / "templates")

PAGE_SIZE = 100
LIST_MAX = 2000
PASSWORD_MIN = 8
PASSWORD_MAX = 200
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

# One address gets few tries per account. The wider limit stops many addresses together.
TRIES_PER_ADDRESS = 10
TRIES_PER_ACCOUNT = 50

NOT_FOUND = "There is nothing here. The note may have been deleted, or the address is wrong."
OUTDATED_PAGE = "This page is out of date. Copy any unsaved text, then reload the page."

Text = Annotated[str, Form()]


# --- Responses ---------------------------------------------------------------------------


def wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def page(request: Request, template: str, status: int = 200, **context) -> Response:
    context["version"] = request.app.state.settings.version[:7]
    return templates.TemplateResponse(request, template, context, status_code=status)


def problem(request: Request, status: int, message: str, headers=None) -> Response:
    if wants_json(request):
        response = JSONResponse({"error": message}, status_code=status)
    else:
        response = page(request, "problem.html", status, message=message)
    response.headers.update(headers or {})
    return response


# --- Cookies, sessions and CSRF ----------------------------------------------------------


def cookie_name(request: Request) -> str:
    # Browsers share cookies between ports of one host, and staging and production are two
    # ports on <lab-pc>. Deriving the name from SECRET_KEY keeps their sessions apart.
    return "notes_" + security.sign(request.app.state.settings.secret_key, "cookie", "")[:8]


def set_cookie(request: Request, response: Response, name: str, value: str) -> None:
    response.set_cookie(
        name,
        value,
        max_age=SESSION_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.cookie_secure,
    )


def signed(request: Request, purpose: str, value: str) -> str:
    return security.sign(request.app.state.settings.secret_key, purpose, value)


def check_csrf(request: Request, cookie: str, given: str) -> bool:
    return bool(cookie) and security.same(signed(request, "csrf", cookie), given)


class LoggedIn:
    """The customer behind a request. Using it as a dependency also counts the request."""

    def __init__(self, request: Request):
        self.request = request
        self.token = request.cookies.get(cookie_name(request), "")
        customer = None
        if self.token:
            with request.app.state.db.connection() as conn:
                customer = usage.authenticate_and_count(conn, self.token_hash)
        if customer is None:
            if wants_json(request):
                raise HTTPException(401, "You have been logged out. Copy your text, then log in.")
            raise HTTPException(303, headers={"Location": "/login"})
        self.customer: Customer = customer

    @property
    def token_hash(self) -> str:
        return signed(self.request, "session", self.token)

    @property
    def csrf(self) -> str:
        return signed(self.request, "csrf", self.token)


def logged_in_form(request: Request, csrf: Text = "") -> LoggedIn:
    """For every form a logged-in customer submits."""
    user = LoggedIn(request)
    if not check_csrf(request, user.token, csrf):
        raise HTTPException(403, OUTDATED_PAGE)
    return user


User = Annotated[LoggedIn, Depends(LoggedIn)]
FormUser = Annotated[LoggedIn, Depends(logged_in_form)]


# --- Sign up, log in, log out ------------------------------------------------------------


def account_form(request: Request, template: str, status: int = 200, **context) -> Response:
    """A form for someone without a session. Its CSRF token is tied to a separate cookie."""
    name = cookie_name(request) + "_form"
    cookie = request.cookies.get(name) or security.new_token()
    context["csrf"] = signed(request, "csrf", cookie)
    response = page(request, template, status, **context)
    set_cookie(request, response, name, cookie)
    return response


def account_form_is_valid(request: Request, csrf: str) -> bool:
    return check_csrf(request, request.cookies.get(cookie_name(request) + "_form", ""), csrf)


def log_in(request: Request, conn, customer_id: UUID) -> Response:
    token = security.new_token()
    accounts.start_session(conn, customer_id, signed(request, "session", token))
    response = RedirectResponse("/notes", 303)
    set_cookie(request, response, cookie_name(request), token)
    return response


def client_address(request: Request) -> str:
    # The PaaS router appends the address it saw as the last entry. Earlier entries come
    # from the client and could be made up.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return forwarded or (request.client.host if request.client else "")


@router.get("/")
def home():
    return RedirectResponse("/notes", 303)


@router.get("/signup")
def signup_page(request: Request):
    return account_form(request, "signup.html")


@router.post("/signup")
def signup(
    request: Request,
    workspace: Text = "",
    email: Text = "",
    password: Text = "",
    csrf: Text = "",
):
    workspace = " ".join(workspace.replace("\x00", "").split())
    email = email.replace("\x00", "").strip().lower()

    def again(status: int, **errors: str) -> Response:
        return account_form(
            request, "signup.html", status, workspace=workspace, email=email, errors=errors
        )

    if not account_form_is_valid(request, csrf):
        return again(403, form="This form had expired. Enter your password and try again.")
    errors = {}
    if not 1 <= len(workspace) <= 60:
        errors["workspace"] = "Enter a workspace name of up to 60 characters."
    if not EMAIL.fullmatch(email) or len(email) > 254:
        errors["email"] = "Enter an email address, like name@example.com."
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        errors["password"] = f"Use {PASSWORD_MIN} to {PASSWORD_MAX} characters."
    if errors:
        return again(422, **errors)

    password_hash = security.hash_password(password)
    try:
        with request.app.state.db.connection() as conn:
            customer_id = accounts.create_customer(conn, workspace, email, password_hash)
            return log_in(request, conn, customer_id)
    except accounts.EmailTaken:
        return again(409, email="This email already has a workspace. Log in instead.")


@router.get("/login")
def login_page(request: Request):
    return account_form(request, "login.html")


@router.post("/login")
def login(request: Request, email: Text = "", password: Text = "", csrf: Text = ""):
    email = email.replace("\x00", "").strip().lower()

    def again(status: int, message: str) -> Response:
        return account_form(request, "login.html", status, email=email, error=message)

    if not account_form_is_valid(request, csrf):
        return again(403, "This form had expired. Enter your password and try again.")

    db = request.app.state.db
    address_key = signed(request, "login", f"{client_address(request)} {email}")
    account_key = signed(request, "login", email)
    with db.connection() as conn:
        by_address = accounts.count_login_attempt(conn, address_key)
        by_account = accounts.count_login_attempt(conn, account_key)
    if by_address > TRIES_PER_ADDRESS or by_account > TRIES_PER_ACCOUNT:
        minutes = accounts.LOGIN_WINDOW_MINUTES
        return again(429, f"Too many attempts. Wait {minutes} minutes, then try again.")

    with db.connection() as conn:
        customer_id, password_hash = accounts.find_login(conn, email)
    if not security.verify_password(password_hash, password[: PASSWORD_MAX + 1]):
        return again(401, "Wrong email or password. Check both and try again.")
    with db.connection() as conn:
        accounts.clear_login_attempts(conn, [address_key, account_key])
        return log_in(request, conn, customer_id)


@router.post("/logout")
def logout(request: Request, user: FormUser):
    with request.app.state.db.connection() as conn:
        accounts.end_session(conn, user.token_hash)
    response = RedirectResponse("/login", 303)
    response.delete_cookie(cookie_name(request))
    return response


# --- Notes -------------------------------------------------------------------------------


def parse_id(text: str) -> UUID:
    """Anything that is not a note ID is treated like a note that does not exist."""
    try:
        return UUID(text)
    except ValueError:
        raise HTTPException(404) from None


def clean(text: str) -> str:
    return text.replace("\x00", "").replace("\r\n", "\n")


def clean_title(text: str) -> str:
    return clean(text).replace("\n", " ").strip()


def too_long(title: str, body: str) -> str | None:
    if len(title) > TITLE_MAX:
        return f"The title is {len(title)} characters. Shorten it to {TITLE_MAX} to save."
    if len(body) > BODY_MAX:
        return f"The note is {len(body):,} characters. Shorten it to {BODY_MAX:,} to save."
    return None


def notes_page(
    request: Request,
    user: LoggedIn,
    conn,
    note: Note | None,
    *,
    view: str = "note",
    q: str = "",
    show: int = PAGE_SIZE,
    status: int = 200,
    **context,
) -> Response:
    show = min(max(show, PAGE_SIZE), LIST_MAX)
    items, more = CustomerNotes(conn, user.customer.id).recent(q, show)
    query = {"q": q} if q else {}
    return page(
        request,
        "notes.html",
        status,
        customer=user.customer,
        csrf=user.csrf,
        items=items,
        note=note,
        view=view,
        q=q,
        suffix=f"?{urlencode(query)}" if query else "",
        more=f"/notes?{urlencode(query | {'show': show + PAGE_SIZE})}"
        if more and show < LIST_MAX
        else None,
        **context,
    )


def blank_note() -> Note:
    """An unsaved note. Its ID is chosen now, so saving it twice creates it once."""
    return Note(uuid.uuid4(), "", "", 0, datetime.now())


def saved(request: Request, note: Note, q: str) -> Response:
    suffix = f"?{urlencode({'q': q})}" if q else ""
    if not wants_json(request):
        return RedirectResponse(f"/notes/{note.id}{suffix}", 303)
    item = templates.get_template("_item.html").render(
        item=summarize(note), current=note.id, suffix=suffix
    )
    return JSONResponse({"revision": note.revision, "item": item})


def not_saved(request, user, conn, status, message, note, q) -> Response:
    if wants_json(request):
        return JSONResponse({"error": message}, status_code=status)
    return notes_page(request, user, conn, note, q=q, status=status, error=message)


CONFLICT = "This note was changed in another window. Copy your text, then reload the page."


@router.get("/notes")
def notes_home(request: Request, user: User, q: str = "", show: int = PAGE_SIZE):
    q = clean(q).strip()[:TITLE_MAX]
    with request.app.state.db.connection() as conn:
        notes = CustomerNotes(conn, user.customer.id)
        newest, _ = notes.recent(q, 1)
        note = notes.get(newest[0].id) if newest else None
        if note is None and not q:
            note = blank_note()
        return notes_page(request, user, conn, note, view="list", q=q, show=show)


@router.get("/notes/new")
def new_note(request: Request, user: User):
    with request.app.state.db.connection() as conn:
        return notes_page(request, user, conn, blank_note())


@router.get("/notes/{note_id}")
def open_note(request: Request, user: User, note_id: str, q: str = ""):
    with request.app.state.db.connection() as conn:
        note = CustomerNotes(conn, user.customer.id).get(parse_id(note_id))
        if note is None:
            raise HTTPException(404)
        return notes_page(request, user, conn, note, q=clean(q).strip()[:TITLE_MAX])


@router.post("/notes")
def create_note(
    request: Request, user: FormUser, id: Text, title: Text = "", body: Text = "", q: Text = ""
):
    title, body = clean_title(title), clean(body)
    draft = Note(parse_id(id), title, body, 0, datetime.now())
    with request.app.state.db.connection() as conn:
        if error := too_long(title, body):
            return not_saved(request, user, conn, 422, error, draft, q)
        if not title and not body.strip():
            error = "The note is empty. Write something, then save."
            return not_saved(request, user, conn, 422, error, draft, q)
        try:
            note = CustomerNotes(conn, user.customer.id).create(draft.id, title, body)
        except EditConflict:
            return not_saved(request, user, conn, 409, CONFLICT, draft, q)
    return saved(request, note, q)


@router.post("/notes/{note_id}")
def edit_note(
    request: Request,
    user: FormUser,
    note_id: str,
    revision: Annotated[int, Form(ge=1, le=2**31 - 2)],
    title: Text = "",
    body: Text = "",
    q: Text = "",
):
    title, body = clean_title(title), clean(body)
    draft = Note(parse_id(note_id), title, body, revision, datetime.now())
    with request.app.state.db.connection() as conn:
        notes = CustomerNotes(conn, user.customer.id)
        if error := too_long(title, body):
            if notes.get(draft.id) is None:
                raise HTTPException(404)
            return not_saved(request, user, conn, 422, error, draft, q)
        try:
            note = notes.update(draft.id, revision, title, body)
        except EditConflict:
            return not_saved(request, user, conn, 409, CONFLICT, draft, q)
    if note is None:
        raise HTTPException(404)
    return saved(request, note, q)


@router.post("/notes/{note_id}/delete")
def delete_note(request: Request, user: FormUser, note_id: str):
    with request.app.state.db.connection() as conn:
        if not CustomerNotes(conn, user.customer.id).delete(parse_id(note_id)):
            raise HTTPException(404)
    return RedirectResponse("/notes", 303)


# --- Usage -------------------------------------------------------------------------------


@router.get("/usage")
def usage_report(request: Request, since: datetime | None = None, until: datetime | None = None):
    """Machine-readable usage. Does not exist unless USAGE_TOKEN is set."""
    token = request.app.state.settings.usage_token
    if not token:
        raise HTTPException(404)
    if not security.same(f"Bearer {token}", request.headers.get("authorization", "")):
        return JSONResponse({"error": "Send the header Authorization: Bearer <USAGE_TOKEN>"}, 401)
    with request.app.state.db.connection() as conn:
        customers = usage.report(conn, since, until)
    return {
        "customers": customers,
        "total": {
            "requests": sum(row["requests"] for row in customers),
            "notes": sum(row["notes"] for row in customers),
        },
    }
