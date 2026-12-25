from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.methods import SendMessage
from aiogram.types import Message
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN
from wiederholen.school import Course, Exercise

_COURSE = Course([make_exercise(word=word) for word in ("warten", "hoffen")])
_OFFER = f"\n\n{EN.language_offer}: /language"


def _boarded(days_ago: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()


async def _answer(
    state: FSMContext, feed_message: FeedMessage, language_code: str | None
) -> list[Any]:
    exercise = Exercise.from_dict((await state.get_data())["shown_exercise"])
    return await feed_message(
        exercise.answer[0], course=_COURSE, language_code=language_code
    )


async def _finish_a_lesson(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    language_code: str | None = "en",
) -> str:
    await feed_message("/wiederholen", course=_COURSE)
    await _answer(state, feed_message, language_code)
    await feed_callback_query(NEXT_EXERCISE, course=_COURSE)
    requests = await _answer(state, feed_message, language_code)
    summary = [r for r in requests if isinstance(r, SendMessage)][-1].text
    assert isinstance(summary, str)
    return summary


async def test_offers_the_app_language_after_a_lesson_3_days_in(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(3))

    summary = await _finish_a_lesson(state, feed_message, feed_callback_query)

    assert summary.endswith(_OFFER)
    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("ru", True)


async def test_offers_the_app_language_only_once(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(4))
    await _finish_a_lesson(state, feed_message, feed_callback_query)

    summary = await _finish_a_lesson(state, feed_message, feed_callback_query)

    assert _OFFER not in summary


async def test_a_lesson_without_a_summary_keeps_the_offer_for_later(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(4))
    # The first lesson adds the day of the streak, so the second has no summary
    await _finish_a_lesson(state, feed_message, feed_callback_query, None)
    await feed_callback_query(NEXT_EXERCISE, course=_COURSE)
    await _answer(state, feed_message, "en")
    await feed_callback_query(NEXT_EXERCISE, course=_COURSE)

    requests = await _answer(state, feed_message, "en")

    sent = [r for r in requests if isinstance(r, SendMessage)]
    assert all(EN.language_offer not in (r.text or "") for r in sent)
    assert "language_settled" not in await state.get_data()


@pytest.mark.parametrize(
    "data,language_code",
    [
        ({"language": "ru"}, "en"),
        ({"language": "ru", "boarded_at": _boarded(2.9)}, "en"),
        ({"language": "ru", "boarded_at": _boarded(4), "language_settled": True}, "en"),
        ({"language": "ru", "boarded_at": _boarded(4)}, "ru"),
        ({"language": "ru", "boarded_at": _boarded(4)}, "de"),
    ],
)
async def test_no_offer(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    data: dict[str, Any],
    language_code: str,
) -> None:
    await state.update_data(data)

    summary = await _finish_a_lesson(
        state, feed_message, feed_callback_query, language_code
    )

    assert _OFFER not in summary
    assert (await state.get_data()).get("language_settled") == data.get(
        "language_settled"
    )


async def test_no_offer_before_the_end_of_a_lesson(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(4))
    await feed_message("/wiederholen", course=_COURSE)

    requests = await _answer(state, feed_message, "en")

    sent = [r for r in requests if isinstance(r, SendMessage)]
    assert all(EN.language_offer not in (r.text or "") for r in sent)
    assert "language_settled" not in await state.get_data()


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_the_offer_in_the_span(
    state: FSMContext,
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(4))

    await _finish_a_lesson(state, feed_message, feed_callback_query)

    attributes = dict(exporter.get_finished_spans()[-1].attributes or {})
    assert attributes["telegram.language_offer"] == "en"


async def test_an_offer_that_was_not_delivered_comes_again(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await state.update_data(language="ru", boarded_at=_boarded(4))
    await feed_message("/wiederholen", course=_COURSE)
    await _answer(state, feed_message, "en")
    await feed_callback_query(NEXT_EXERCISE, course=_COURSE)
    monkeypatch.setattr(
        Message,
        "answer",
        AsyncMock(
            side_effect=TelegramForbiddenError(
                method=SendMessage(chat_id=1, text=""),
                message="Forbidden: bot was blocked by the user",
            )
        ),
    )

    with pytest.raises(TelegramForbiddenError):
        await _answer(state, feed_message, "en")

    assert "language_settled" not in await state.get_data()
