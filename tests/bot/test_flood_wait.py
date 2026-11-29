import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import Response, SendMessage
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer

from wiederholen.bot.flood_wait import MAX_RETRIES, MAX_WAIT_SECONDS, FloodWait

_METHOD = SendMessage(chat_id=1, text="Hallo")


def _flood_limit(retry_after: int) -> TelegramRetryAfter:
    return TelegramRetryAfter(
        method=_METHOD, message="Too Many Requests", retry_after=retry_after
    )


@pytest.fixture
def sleep() -> AsyncMock:
    return AsyncMock(spec=asyncio.sleep)


async def test_a_request_after_a_flood_limit_is_sent_again(sleep: AsyncMock) -> None:
    response = Mock(spec=Response)
    make_request = AsyncMock(side_effect=[_flood_limit(3), response])

    result = await FloodWait(sleep)(make_request, Mock(spec=Bot), _METHOD)

    assert result is response
    assert make_request.await_count == 2
    sleep.assert_awaited_once_with(3)


async def test_the_request_is_sent_again_only_a_few_times(sleep: AsyncMock) -> None:
    make_request = AsyncMock(side_effect=_flood_limit(1))

    with pytest.raises(TelegramRetryAfter):
        await FloodWait(sleep)(make_request, Mock(spec=Bot), _METHOD)

    assert make_request.await_count == MAX_RETRIES + 1


async def test_the_waits_of_one_request_stay_within_the_limit(
    sleep: AsyncMock,
) -> None:
    make_request = AsyncMock(
        side_effect=[_flood_limit(MAX_WAIT_SECONDS - 3), _flood_limit(5)]
    )

    with pytest.raises(TelegramRetryAfter):
        await FloodWait(sleep)(make_request, Mock(spec=Bot), _METHOD)

    assert make_request.await_count == 2
    sleep.assert_awaited_once_with(MAX_WAIT_SECONDS - 3)


async def test_a_long_wait_isnt_waited_out(sleep: AsyncMock) -> None:
    make_request = AsyncMock(side_effect=_flood_limit(MAX_WAIT_SECONDS + 1))

    with pytest.raises(TelegramRetryAfter):
        await FloodWait(sleep)(make_request, Mock(spec=Bot), _METHOD)

    assert make_request.await_count == 1
    sleep.assert_not_awaited()


async def test_a_wait_is_an_event_of_the_current_span(
    sleep: AsyncMock, tracer: Tracer, exporter: InMemorySpanExporter
) -> None:
    make_request = AsyncMock(side_effect=[_flood_limit(2), Mock(spec=Response)])

    with tracer.start_as_current_span("telegram.message"):
        await FloodWait(sleep)(make_request, Mock(spec=Bot), _METHOD)

    (span,) = exporter.get_finished_spans()
    (event,) = span.events
    assert event.name == "telegram.flood_wait"
    assert event.attributes == {
        "telegram.method": "sendMessage",
        "telegram.retry_after": 2,
    }
