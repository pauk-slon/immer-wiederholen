import asyncio
import hashlib
import hmac
import logging
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from litestar import Litestar, Request, get, post
from litestar.datastructures import State
from litestar.exceptions import PermissionDeniedException
from litestar.params import QueryParameter

from wiederholen.school import Course, RedisStudentIdentityStore, RedisStudentRecordBook
from wiederholen.whatsapp.chat import Frontend
from wiederholen.whatsapp.chat_store import WhatsAppChatStore
from wiederholen.whatsapp.cloud_api import CloudAPI

logger = logging.getLogger(__name__)


class MessageDispatcher:
    """Handles each message in a task of its own, so the webhook answers
    Meta at once, and the messages of one chat one after another, in the
    order they came."""

    def __init__(self, frontend: Frontend) -> None:
        self._frontend = frontend
        self._tasks: set[asyncio.Task] = set()
        self._locks: dict[str, asyncio.Lock] = {}
        self._users: dict[str, int] = {}

    def dispatch(self, message: dict) -> None:
        task = asyncio.create_task(self._handle(message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, message: dict) -> None:
        wa_id = message.get("from", "")
        lock = self._locks.setdefault(wa_id, asyncio.Lock())
        self._users[wa_id] = self._users.get(wa_id, 0) + 1
        try:
            async with lock:
                await self._frontend.handle_message(message)
        except Exception:
            logger.exception("Failed to handle a WhatsApp message")
        finally:
            self._users[wa_id] -= 1
            if not self._users[wa_id]:
                del self._users[wa_id]
                del self._locks[wa_id]

    async def wait(self) -> None:
        while self._tasks:
            await asyncio.gather(*self._tasks)


def _verify_signature(body: bytes, signature: str | None, app_secret: str) -> None:
    expected = (
        "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    if signature is None or not hmac.compare_digest(signature, expected):
        raise PermissionDeniedException("bad signature")


@get("/webhook", media_type="text/plain")
async def verify_webhook(
    state: State,
    mode: Annotated[str, QueryParameter(name="hub.mode")],
    verify_token: Annotated[str, QueryParameter(name="hub.verify_token")],
    challenge: Annotated[str, QueryParameter(name="hub.challenge")],
) -> str:
    if mode != "subscribe" or not hmac.compare_digest(
        verify_token, state["verify_token"]
    ):
        raise PermissionDeniedException("bad verify token")
    return challenge


@post("/webhook", status_code=200)
async def receive_webhook(request: Request, state: State) -> None:
    body = await request.body()
    _verify_signature(
        body, request.headers.get("x-hub-signature-256"), state["app_secret"]
    )
    dispatcher: MessageDispatcher = state["dispatcher"]
    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                dispatcher.dispatch(message)


def build_app(
    frontend: Frontend,
    *,
    verify_token: str,
    app_secret: str,
    close: Callable[[], Awaitable[None]] | None = None,
) -> Litestar:
    dispatcher = MessageDispatcher(frontend)

    @asynccontextmanager
    async def lifespan(_: Litestar) -> AsyncGenerator[None]:
        yield
        await dispatcher.wait()
        if close is not None:
            await close()

    return Litestar(
        route_handlers=[verify_webhook, receive_webhook],
        state=State(
            {
                "dispatcher": dispatcher,
                "verify_token": verify_token,
                "app_secret": app_secret,
            }
        ),
        lifespan=[lifespan],
    )


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set")
    return value


def create_app() -> Litestar:
    course = Course.load(Path(os.environ.get("COURSE_PATH", "data")))
    chats = WhatsAppChatStore.from_url(_required("WHATSAPP_CHAT_STORAGE_URL"))
    cloud_api = CloudAPI(
        _required("WHATSAPP_TOKEN"), _required("WHATSAPP_PHONE_NUMBER_ID")
    )
    frontend = Frontend(
        course,
        RedisStudentRecordBook.from_url(_required("STUDENT_RECORD_STORAGE_URL")),
        RedisStudentIdentityStore.from_url(_required("STUDENT_IDENTITY_STORAGE_URL")),
        chats,
        cloud_api,
    )

    async def close() -> None:
        await cloud_api.aclose()
        await chats.aclose()

    return build_app(
        frontend,
        verify_token=_required("WHATSAPP_VERIFY_TOKEN"),
        app_secret=_required("WHATSAPP_APP_SECRET"),
        close=close,
    )
