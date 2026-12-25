import hashlib
import hmac
import itertools
import json
import os
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, cast

import httpx
import pytest
from litestar import Litestar
from opentelemetry.trace import Tracer

from wiederholen.school import Course, StudentIdentityStore, StudentRecordBook
from wiederholen.whatsapp.app import MessageDispatcher, build_app
from wiederholen.whatsapp.chat import Frontend
from wiederholen.whatsapp.chat_store import WhatsAppChatStore
from wiederholen.whatsapp.cloud_api import CloudAPI

WHATSAPP_VERIFY_TOKEN = "verify-token"
WHATSAPP_APP_SECRET = "app-secret"
# A German number, whose language no course has, so a new chat gets the
# default language of the course
WA_ID = "4915112345678"


@pytest.fixture
async def whatsapp_chat_store() -> AsyncIterator[WhatsAppChatStore]:
    store = WhatsAppChatStore.from_url(os.environ["WHATSAPP_CHAT_STORAGE_URL"])
    await store.redis.flushdb()
    yield store
    await store.aclose()


@pytest.fixture
def sent_messages() -> list[dict[str, Any]]:
    """The bodies of the requests to the Cloud API, in their order."""
    return []


@pytest.fixture
async def cloud_api(sent_messages: list[dict[str, Any]]) -> AsyncIterator[CloudAPI]:
    def handle(request: httpx.Request) -> httpx.Response:
        sent_messages.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "wamid.sent"}]})

    api = CloudAPI("token", "phone-number-id", transport=httpx.MockTransport(handle))
    yield api
    await api.aclose()


class WhatsAppClient:
    def __init__(self, client: httpx.AsyncClient, app: Litestar) -> None:
        self.client = client
        self._app = app
        self._ids = itertools.count()

    def make_message(self, wa_id: str = WA_ID, **content: Any) -> dict[str, Any]:
        return {"from": wa_id, "id": f"wamid.{next(self._ids)}", **content}

    async def post(self, *messages: dict[str, Any]) -> httpx.Response:
        body = json.dumps(
            {"entry": [{"changes": [{"value": {"messages": list(messages)}}]}]}
        ).encode()
        signature = hmac.new(
            WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256
        ).hexdigest()
        response = await self.client.post(
            "/webhook",
            content=body,
            headers={
                "content-type": "application/json",
                "x-hub-signature-256": f"sha256={signature}",
            },
        )
        dispatcher: MessageDispatcher = self._app.state["dispatcher"]
        await dispatcher.wait()
        return response

    async def text(self, body: str, wa_id: str = WA_ID) -> None:
        await self.post(self.make_message(wa_id, type="text", text={"body": body}))

    async def tap(self, reply_id: str, wa_id: str = WA_ID) -> None:
        await self.post(
            self.make_message(
                wa_id,
                type="interactive",
                interactive={"type": "button_reply", "button_reply": {"id": reply_id}},
            )
        )


type WhatsAppAppFactory = Callable[[Course], Litestar]


@pytest.fixture
def whatsapp_app_factory(
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    whatsapp_chat_store: WhatsAppChatStore,
    cloud_api: CloudAPI,
    tracer: Tracer,
) -> WhatsAppAppFactory:
    def factory(course: Course) -> Litestar:
        frontend = Frontend(
            course,
            student_record_book,
            student_identity_store,
            whatsapp_chat_store,
            cloud_api,
            tracer=tracer,
        )
        return build_app(
            frontend,
            verify_token=WHATSAPP_VERIFY_TOKEN,
            app_secret=WHATSAPP_APP_SECRET,
        )

    return factory


type OpenWhatsApp = Callable[[Course], AbstractAsyncContextManager[WhatsAppClient]]


@pytest.fixture
def open_whatsapp(whatsapp_app_factory: WhatsAppAppFactory) -> OpenWhatsApp:
    @asynccontextmanager
    async def open_(course: Course) -> AsyncGenerator[WhatsAppClient]:
        # In the event loop of the test, unlike AsyncTestClient, so the app
        # shares the stores of the fixtures and the test can wait for its
        # background tasks
        app = whatsapp_app_factory(course)
        # Litestar is an ASGI app, only typed more narrowly than httpx expects
        transport = httpx.ASGITransport(app=cast("Any", app))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://testserver.local"
        ) as client:
            yield WhatsAppClient(client, app)

    return open_


def body_of(message: dict[str, Any]) -> str:
    if message["type"] == "text":
        return message["text"]["body"]
    return message["interactive"]["body"]["text"]


def reply_ids(message: dict[str, Any]) -> list[str]:
    if message["type"] != "interactive":
        return []
    interactive = message["interactive"]
    if interactive["type"] == "button":
        return [b["reply"]["id"] for b in interactive["action"]["buttons"]]
    return [row["id"] for row in interactive["action"]["sections"][0]["rows"]]


def reply_titles(message: dict[str, Any]) -> list[str]:
    interactive = message["interactive"]
    if interactive["type"] == "button":
        return [b["reply"]["title"] for b in interactive["action"]["buttons"]]
    return [row["title"] for row in interactive["action"]["sections"][0]["rows"]]
