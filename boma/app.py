"""The web server: sign-in, the page, and the API the page uses."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import anthropic
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from yarl import URL

from .brain import Brain, make_client
from .catalog import Action, next_step
from .config import Settings
from .home_assistant import HomeAssistantHouse
from .house import Device, HouseError, NeedsMore
from .practice import PRETEND, PracticeHouse
from .rules import state_words
from .steward import Steward
from .store import Store

WEB = Path(__file__).parent / "web"
COOKIE = "boma_session"
SESSION_SECONDS = 90 * 24 * 3600
TRIES, LOCKOUT_SECONDS = 5, 60
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Password(_Body):
    password: str = Field(max_length=500)


class Message(_Body):
    text: str = Field(min_length=1, max_length=4000)


class Switch(_Body):
    enabled: bool


class Answer(_Body):
    approve: bool


class RuleButton(_Body):
    do: Literal["pause", "resume", "run", "delete"]


class ConnectionButton(_Body):
    do: Literal["retry", "disconnect"]


class Answers(_Body):
    answers: dict[str, Any] = Field(default_factory=dict, repr=False)  # may hold passwords
    again: bool = False


class Pretend(_Body):
    device_id: str
    state: str


class Sessions:
    """Who is signed in. Tokens are stored only as keyed hashes, so changing the password ends every session."""

    def __init__(self, store: Store, password: str) -> None:
        self._store, self._password = store, password
        self._misses: dict[str, list[float]] = defaultdict(list)

    def _hash(self, token: str) -> str:
        return hmac.new(self._password.encode(), token.encode(), hashlib.sha256).hexdigest()

    def _live(self) -> dict[str, float]:
        return {k: until for k, until in self._store.get("sessions", {}).items() if until > time.time()}

    def sign_in(self, password: str, who: str) -> str:
        recent = [t for t in self._misses[who] if t > time.monotonic() - LOCKOUT_SECONDS]
        self._misses[who] = recent
        if len(recent) >= TRIES:
            raise HTTPException(429, "Too many tries. Wait a minute, then try again.")
        if not hmac.compare_digest(password.encode(), self._password.encode()):
            recent.append(time.monotonic())
            raise HTTPException(401, "That isn't the right password.")
        self._misses.pop(who, None)
        token = secrets.token_urlsafe(32)
        self._store.set("sessions", self._live() | {self._hash(token): time.time() + SESSION_SECONDS})
        return token

    def valid(self, token: str | None) -> bool:
        return bool(token) and self._hash(token or "") in self._live()

    def sign_out(self, token: str | None) -> None:
        live = self._live()
        live.pop(self._hash(token or ""), None)
        self._store.set("sessions", live)


def _for_page(device: Device, practice: bool) -> dict[str, Any]:
    pretend = None
    if practice and device.kind in PRETEND:
        state = next(s for s in PRETEND[device.kind] if s != device.state)
        pretend = {"state": state, "words": state_words(device, state)}
    return device.as_dict() | {"words": state_words(device, device.state), "button": next_step(device),
                               "pretend": pretend}


def reachable(address: str, page: str) -> str:
    """Home Assistant's address for the person's own phone. Boma may know it by a name only this computer uses."""
    url = URL(address)
    if url.host and "." in url.host and not url.host.startswith("127."):
        return str(url.origin())
    return str(url.with_host(page).origin()) if page else ""


def create_app(settings: Settings, client: anthropic.AsyncAnthropic | None | Literal["find"] = "find") -> FastAPI:
    store = Store(settings.data / "boma.db")
    store.recover()
    house = PracticeHouse() if settings.use_practice_house else HomeAssistantHouse(settings.ha_url, settings.ha_token)
    steward = Steward(house, store)
    brain = Brain(steward, make_client() if client == "find" else client, settings.model, settings.effort)
    sessions = Sessions(store, settings.resolve_password())
    turns: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if isinstance(house, PracticeHouse):
            house.start()
        yield
        for turn in turns:
            turn.cancel()
        await house.close()
        store.close()

    app = FastAPI(title="Boma", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.steward = steward

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        # A page on another site can't add this header, so it can't press Boma's buttons.
        if request.method not in ("GET", "HEAD") and request.headers.get("x-boma") != "1":
            return JSONResponse({"error": "That request didn't come from Boma's page."}, 403)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(HouseError)
    async def house_error(_: Request, error: HouseError) -> JSONResponse:
        return JSONResponse({"error": str(error)}, 409)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return JSONResponse({"error": error.detail}, error.status_code)

    async def signed_in(request: Request) -> None:  # async, so it stays on the thread that owns the database
        if not sessions.valid(request.cookies.get(COOKIE)):
            raise HTTPException(401, "Please sign in.")

    # --- open to anyone on the home network ---------------------------

    @app.get("/api/session")
    async def session(request: Request) -> dict[str, bool]:
        return {"signed_in": sessions.valid(request.cookies.get(COOKIE))}

    @app.post("/api/sign-in")
    async def sign_in(body: Password, request: Request, response: Response) -> dict[str, bool]:
        token = sessions.sign_in(body.password, request.client.host if request.client else "")
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
        return {"signed_in": True}

    # --- only for people who signed in --------------------------------

    api = APIRouter(prefix="/api", dependencies=[Depends(signed_in)])

    @api.post("/sign-out")
    async def sign_out(request: Request, response: Response) -> dict[str, bool]:
        sessions.sign_out(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)
        return {"signed_in": False}

    @api.get("/overview")
    async def overview() -> dict[str, Any]:
        return {
            "house": {"name": house.name, "practice": house.practice},
            "ai": {"enabled": steward.ai_enabled, "ready": brain.ready},
            "busy": bool(turns),
            "approvals": [a.as_dict() for a in steward.approvals()],
            "chat": store.transcript(80),
        }

    @api.post("/chat")
    async def chat(message: Message) -> StreamingResponse:
        events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def turn() -> None:
            # A task of its own: if the phone locks or loses Wi-Fi, the work still finishes.
            try:
                async for event in brain.ask(message.text.strip()):
                    events.put_nowait(event)
            except Exception:
                store.say("problem", "Something went wrong inside Boma. Please try again.")
                events.put_nowait({"type": "problem", "text": "Something went wrong inside Boma. Please try again."})
                raise
            finally:
                events.put_nowait(None)

        task = asyncio.create_task(turn())
        turns.add(task)
        task.add_done_callback(turns.discard)

        async def lines() -> AsyncIterator[str]:
            while (event := await events.get()) is not None:
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @api.post("/approvals/{approval_id}")
    async def answer(approval_id: str, body: Answer) -> dict[str, Any]:
        return (await steward.answer(approval_id, body.approve)).as_dict()

    @api.post("/ai")
    async def switch_ai(body: Switch) -> dict[str, bool]:
        steward.set_ai(body.enabled)
        return {"enabled": steward.ai_enabled}

    @api.get("/devices")
    async def devices() -> dict[str, Any]:
        return {"devices": [_for_page(d, house.practice) for d in await house.devices()]}

    @api.post("/devices/{device_id}")
    async def command(device_id: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            action = Action.model_validate(body | {"device_id": device_id})
        except ValueError:
            raise HTTPException(422, "Boma didn't understand that command.") from None
        [report] = await steward.act([action], "You")
        return vars(report)

    @api.post("/pretend")
    async def pretend(body: Pretend) -> dict[str, bool]:
        if not isinstance(house, PracticeHouse) or body.state not in PRETEND.get(body.device_id.partition(".")[0], ()):
            raise HouseError("That can only be pretended in the practice house.")
        house.pretend(body.device_id, body.state)
        return {"ok": True}

    @api.get("/rules")
    async def rules() -> dict[str, Any]:
        return {"rules": [vars(r) for r in await house.rules()]}

    @api.post("/rules/{rule_id}")
    async def rule_button(rule_id: str, body: RuleButton) -> dict[str, Any]:
        rule = next((r for r in await house.rules() if r.id == rule_id), None)
        if rule is None:
            raise HouseError("That rule no longer exists.")
        if body.do in ("pause", "resume"):
            return vars(await steward.switch_rule(rule_id, body.do == "resume", "You"))
        words, doing = {"run": ("Run the rule", house.run_rule), "delete": ("Delete the rule", house.delete_rule)}[body.do]
        return vars(await steward.by_hand(f"{words} “{rule.name}”", doing(rule_id)))

    @api.get("/new-devices")
    async def new_devices() -> dict[str, Any]:
        return {"devices": [vars(n) for n in await house.new_devices()]}

    @api.post("/new-devices/{new_id}")
    async def add_device(new_id: str) -> dict[str, Any]:
        new = next((n for n in await house.new_devices() if n.id == new_id), None)
        if new is None:
            raise HouseError("That device is no longer nearby.")
        try:
            return vars(await steward.by_hand(f"Add {new.name}", house.add_device(new_id)))
        except NeedsMore:
            return {"status": "more", "key": new_id}  # the page goes on from here, under /connecting

    # --- connecting systems. What people type here goes to Home Assistant and nowhere else. ---

    def drawn(page: dict[str, Any]) -> dict[str, Any]:
        if page["type"] == "done":
            steward.connected(page["system"] or page["title"])
        return page

    @api.get("/systems")
    async def systems(q: str = "") -> dict[str, Any]:
        return await house.connector.search(q[:100])

    @api.post("/systems/{system_id}")
    async def connect(system_id: str, request: Request) -> dict[str, Any]:
        house.connector.address = "" if house.practice else reachable(settings.ha_url, request.url.hostname or "")
        return drawn(await house.connector.connect(system_id))

    @api.get("/connecting/{key}")
    async def connecting(key: str) -> dict[str, Any]:
        return drawn(await house.connector.step(key))

    @api.post("/connecting/{key}")
    async def answer_step(key: str, body: Answers) -> dict[str, Any]:
        if body.again:
            return drawn(await house.connector.step(key, again=True))
        return drawn(await house.connector.answer(key, body.answers))

    @api.post("/connecting/{key}/close")
    async def close_step(key: str) -> dict[str, bool]:
        await house.connector.cancel(key)
        return {"ok": True}

    @api.get("/connections")
    async def connections() -> dict[str, Any]:
        return {"connections": await house.connector.connections()}

    @api.post("/connections/{connection_id}")
    async def connection_button(connection_id: str, body: ConnectionButton) -> dict[str, Any]:
        row = next((c for c in await house.connector.connections() if c["id"] == connection_id), None)
        if row is None:
            raise HouseError("That system is no longer connected.")
        words, doing = {"retry": ("Try {} again", house.connector.retry),
                        "disconnect": ("Disconnect {}", house.connector.disconnect)}[body.do]
        return vars(await steward.by_hand(words.format(row["name"]), doing(connection_id)))

    @api.get("/log")
    async def activity() -> dict[str, Any]:
        return {"entries": store.entries(200)}

    app.include_router(api)

    @app.get("/", include_in_schema=False)
    async def home() -> FileResponse:
        return FileResponse(WEB / "index.html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    async def manifest() -> FileResponse:
        return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")

    app.mount("/", StaticFiles(directory=WEB))
    return app
