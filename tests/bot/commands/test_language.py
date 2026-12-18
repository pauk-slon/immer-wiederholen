from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText
from aiogram.types import InlineKeyboardMarkup, Message

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from wiederholen.bot.commands.language import SET_LANGUAGE_PREFIX
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.l10n import EN, RU
from wiederholen.school import Course


def _buttons(markup: InlineKeyboardMarkup) -> list[tuple[str, str | None]]:
    return [
        (button.text, button.callback_data)
        for row in markup.inline_keyboard
        for button in row
    ]


async def test_marks_the_current_language(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="en")

    requests = await feed_message("/language")

    assert len(requests) == 1
    assert requests[0].text == EN.language_prompt
    assert _buttons(requests[0].reply_markup) == [
        ("○ Русский", f"{SET_LANGUAGE_PREFIX}ru"),
        ("● English", f"{SET_LANGUAGE_PREFIX}en"),
    ]


async def test_marks_the_default_language_when_never_stored(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/language")

    assert requests[0].text == RU.language_prompt
    assert [text for text, _ in _buttons(requests[0].reply_markup)] == [
        "● Русский",
        "○ English",
    ]


async def test_the_menu_changes_nothing_before_a_choice(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="ru")

    await feed_message("/language")

    data = await state.get_data()
    assert data["language"] == "ru"
    assert "language_settled" not in data


async def test_a_choice_stores_the_language_and_settles_it(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="ru")

    requests = await feed_callback_query(f"{SET_LANGUAGE_PREFIX}en")

    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("en", True)
    [edit] = [r for r in requests if isinstance(r, EditMessageText)]
    assert edit.text == EN.language_set
    assert _buttons(edit.reply_markup) == [(EN.btn_continue, NEXT_EXERCISE)]
    assert data["last_buttoned_message_id"] is not None


async def test_a_choice_of_the_current_language_settles_it_too(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="ru")

    await feed_callback_query(f"{SET_LANGUAGE_PREFIX}ru")

    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("ru", True)


async def test_an_unknown_language_changes_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="ru")

    requests = await feed_callback_query(f"{SET_LANGUAGE_PREFIX}de")

    assert await state.get_data() == {"language": "ru"}
    assert [type(r) for r in requests] == [AnswerCallbackQuery]


async def test_a_settled_language_survives_answering_an_exercise(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    exercise = make_exercise(recalls=False)
    await feed_callback_query(f"{SET_LANGUAGE_PREFIX}en")
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    await feed_message(exercise.answer[0], course=Course([exercise]))

    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("en", True)


async def test_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/language")

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77
    # The menu's own buttons replace the stale one
    assert (await state.get_data())["last_buttoned_message_id"] == 1000


async def test_a_second_tap_on_the_same_menu_is_answered(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Message,
        "edit_text",
        AsyncMock(
            side_effect=TelegramBadRequest(
                method=EditMessageText(text=EN.language_set),
                message="Bad Request: message is not modified",
            )
        ),
    )

    requests = await feed_callback_query(f"{SET_LANGUAGE_PREFIX}en")

    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("en", True)
    assert [type(r) for r in requests] == [AnswerCallbackQuery]


async def test_other_edit_errors_still_raise(
    feed_callback_query: FeedCallbackQuery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Message,
        "edit_text",
        AsyncMock(
            side_effect=TelegramBadRequest(
                method=EditMessageText(text=EN.language_set),
                message="Bad Request: message to edit not found",
            )
        ),
    )

    with pytest.raises(TelegramBadRequest):
        await feed_callback_query(f"{SET_LANGUAGE_PREFIX}en")


async def test_the_menu_has_only_the_languages_of_the_course(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="ru")

    requests = await feed_message(
        "/language", course=Course([], languages=("en",), default_language="en")
    )

    assert requests[0].text == EN.language_prompt
    assert _buttons(requests[0].reply_markup) == [
        ("● English", f"{SET_LANGUAGE_PREFIX}en")
    ]
    assert (await state.get_data())["language"] == "ru"


async def test_a_language_beyond_the_course_changes_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="en")

    requests = await feed_callback_query(
        f"{SET_LANGUAGE_PREFIX}ru",
        course=Course([], languages=("en",), default_language="en"),
    )

    assert await state.get_data() == {"language": "en"}
    assert [type(r) for r in requests] == [AnswerCallbackQuery]
