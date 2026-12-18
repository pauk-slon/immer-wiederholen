from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberBanned,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    PollAnswer,
    Update,
    User,
    WidgetQuery,
    WidgetQueryTypeData,
)
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer
from redis.exceptions import ConnectionError as RedisConnectionError

from wiederholen.bot.tracing import TracingMiddleware
from wiederholen.school import Course


def _attributes(span: ReadableSpan) -> dict[str, Any]:
    assert span.attributes is not None
    return dict(span.attributes)


@pytest.fixture
def middleware(tracer: Tracer) -> TracingMiddleware:
    return TracingMiddleware(tracer=tracer)


def _make_message(text: str) -> Message:
    return Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=42, type="private"),
        text=text,
    )


def _make_callback_query(data: str | None, *, message: Message | None) -> CallbackQuery:
    return CallbackQuery(
        id="1",
        from_user=User(id=1, is_bot=False, first_name="Test"),
        chat_instance="x",
        data=data,
        message=message,
    )


async def test_message_span_carries_chat_id_and_command(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("/wiederholen"))

    async def handler(event, data):
        return "result"

    result = await middleware(handler, event, {})

    assert result == "result"
    span = exporter.get_finished_spans()[0]
    assert span.name == "telegram.message"
    attributes = _attributes(span)
    assert attributes["telegram.chat_id"] == 42
    assert attributes["telegram.command"] == "/wiederholen"


def _make_state() -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=42, user_id=42)
    )


@pytest.mark.parametrize(
    ("data", "language"),
    [({"language": "en"}, "en"), ({}, "ru")],
    ids=["stored", "default"],
)
async def test_span_carries_the_chat_language_after_the_handler(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
    data: dict[str, Any],
    language: str,
) -> None:
    event = Update(update_id=1, message=_make_message("/language"))
    state = _make_state()

    async def handler(event, handler_data):
        await handler_data["state"].set_data(data)

    await middleware(handler, event, {"state": state, "course": Course([])})

    span = exporter.get_finished_spans()[0]
    assert _attributes(span)["telegram.language"] == language


async def test_span_carries_the_language_the_course_shows(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("/language"))
    state = _make_state()
    await state.set_data({"language": "ru"})

    async def handler(event, handler_data):
        return None

    await middleware(
        handler,
        event,
        {
            "state": state,
            "course": Course([], languages=("en",), default_language="en"),
        },
    )

    span = exporter.get_finished_spans()[0]
    assert _attributes(span)["telegram.language"] == "en"


async def test_a_failed_language_read_leaves_the_update_handled(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("/language"))
    state = Mock(spec=FSMContext)
    state.get_data = AsyncMock(side_effect=RedisConnectionError("down"))

    async def handler(event, data):
        return "result"

    result = await middleware(handler, event, {"state": state, "course": Course([])})

    assert result == "result"
    attributes = _attributes(exporter.get_finished_spans()[0])
    assert attributes["telegram.handled"] is True
    assert "telegram.language" not in attributes


async def test_span_has_no_language_without_a_chat_state(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("/language"))

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert "telegram.language" not in _attributes(span)


async def test_message_span_omits_command_for_free_text(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("gesprochen"))

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert "telegram.command" not in _attributes(span)


async def test_callback_query_span_carries_chat_id_and_callback_data(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    callback_query = _make_callback_query("__next__", message=_make_message("question"))
    event = Update(update_id=1, callback_query=callback_query)

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert span.name == "telegram.callback_query"
    attributes = _attributes(span)
    assert attributes["telegram.chat_id"] == 42
    assert attributes["telegram.callback_data"] == "__next__"


async def test_callback_query_span_omits_chat_id_when_message_is_inaccessible(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    callback_query = _make_callback_query("__next__", message=None)
    event = Update(update_id=1, callback_query=callback_query)

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    attributes = _attributes(span)
    assert "telegram.chat_id" not in attributes
    assert attributes["telegram.callback_data"] == "__next__"


async def test_my_chat_member_span_carries_chat_id_and_new_status(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    bot_user = User(id=123, is_bot=True, first_name="Bot")
    event = Update(
        update_id=1,
        my_chat_member=ChatMemberUpdated(
            chat=Chat(id=42, type="private"),
            from_user=User(id=42, is_bot=False, first_name="Test"),
            date=datetime.now(UTC),
            old_chat_member=ChatMemberMember(user=bot_user),
            new_chat_member=ChatMemberBanned(
                user=bot_user, until_date=datetime.fromtimestamp(0, UTC)
            ),
        ),
    )

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert span.name == "telegram.my_chat_member"
    assert _attributes(span) == {
        "telegram.chat_id": 42,
        "telegram.chat_member.status": "kicked",
        "telegram.handled": True,
    }


async def test_other_update_types_get_a_generic_span(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    poll_answer = PollAnswer(
        poll_id="1",
        option_ids=[0],
        option_persistent_ids=["a"],
        voter_chat=None,
        user=User(id=1, is_bot=False, first_name="Test"),
    )
    event = Update(update_id=1, poll_answer=poll_answer)

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert span.name == "telegram.update"
    assert _attributes(span) == {"telegram.handled": True}


async def test_update_no_handler_matched_is_marked_unhandled(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("gesprochen"))

    async def handler(event, data):
        return UNHANDLED

    result = await middleware(handler, event, {})

    assert result is UNHANDLED
    span = exporter.get_finished_spans()[0]
    assert _attributes(span)["telegram.handled"] is False


async def test_handler_exception_propagates_and_is_recorded(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(update_id=1, message=_make_message("/wiederholen"))

    async def handler(event, data):
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert span.status.status_code.name == "ERROR"


async def test_widget_query_span_carries_the_chat_but_not_the_data(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(
        update_id=1,
        widget_query=WidgetQuery(
            id="1",
            from_user=User(id=1, is_bot=False, first_name="Test"),
            chat_instance="x",
            type=WidgetQueryTypeData(),
            data="2,0,1",
            chat=Chat(id=42, type="private"),
            message_id=7,
        ),
    )

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    span = exporter.get_finished_spans()[0]
    assert span.name == "telegram.widget_query"
    attributes = _attributes(span)
    assert attributes["telegram.chat_id"] == 42
    assert "2,0,1" not in attributes.values()


@pytest.mark.parametrize(
    "language_code,recorded",
    [
        ("de", "de"),
        ("de-AT", "de-at"),
        ("pt-br", "pt-br"),
        ("<b>", None),
        ("de-" + "x" * 20, None),
        (None, None),
    ],
)
async def test_span_carries_the_language_code_of_the_sender(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
    language_code: str | None,
    recorded: str | None,
) -> None:
    message = _make_message("/start").model_copy(
        update={
            "from_user": User(
                id=1, is_bot=False, first_name="Test", language_code=language_code
            )
        }
    )

    async def handler(event, data):
        return None

    await middleware(handler, Update(update_id=1, message=message), {})

    attributes = _attributes(exporter.get_finished_spans()[0])
    assert attributes.get("telegram.user.language_code") == recorded


async def test_my_chat_member_span_carries_the_language_code(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    # A block is the event that the language code must explain
    bot_user = User(id=123, is_bot=True, first_name="Bot")
    event = Update(
        update_id=1,
        my_chat_member=ChatMemberUpdated(
            chat=Chat(id=42, type="private"),
            from_user=User(id=42, is_bot=False, first_name="Test", language_code="uk"),
            date=datetime.now(UTC),
            old_chat_member=ChatMemberMember(user=bot_user),
            new_chat_member=ChatMemberBanned(
                user=bot_user, until_date=datetime.fromtimestamp(0, UTC)
            ),
        ),
    )

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    attributes = _attributes(exporter.get_finished_spans()[0])
    assert attributes["telegram.user.language_code"] == "uk"


async def test_callback_query_span_carries_the_language_code(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    callback_query = _make_callback_query("__next__", message=None).model_copy(
        update={
            "from_user": User(id=1, is_bot=False, first_name="Test", language_code="en")
        }
    )

    async def handler(event, data):
        return None

    await middleware(handler, Update(update_id=1, callback_query=callback_query), {})

    attributes = _attributes(exporter.get_finished_spans()[0])
    assert attributes["telegram.user.language_code"] == "en"


async def test_widget_query_span_carries_the_language_code(
    middleware: TracingMiddleware,
    exporter: InMemorySpanExporter,
) -> None:
    event = Update(
        update_id=1,
        widget_query=WidgetQuery(
            id="1",
            from_user=User(id=1, is_bot=False, first_name="Test", language_code="de"),
            chat_instance="x",
            type=WidgetQueryTypeData(),
            data="2,0,1",
            chat=Chat(id=42, type="private"),
            message_id=7,
        ),
    )

    async def handler(event, data):
        return None

    await middleware(handler, event, {})

    attributes = _attributes(exporter.get_finished_spans()[0])
    assert attributes["telegram.user.language_code"] == "de"
