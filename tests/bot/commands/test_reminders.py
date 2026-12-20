from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
)
from aiogram.types import InlineKeyboardMarkup, Message

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage, FeedRawUpdate
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import ReadStudentRecord, SeedStudentRecord
from tests.plugins.telegram import CallbackQueryFactory
from wiederholen.bot.commands.reminders import SET_REMIND_AFTER_PREFIX
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.l10n import EN, RU
from wiederholen.bot.reminder_settings import SNOOZE_INTERVAL, SNOOZE_REMINDER
from wiederholen.school import (
    Course,
    StudentID,
)


def _button_texts(markup: InlineKeyboardMarkup) -> list[str]:
    return [button.text for row in markup.inline_keyboard for button in row]


async def test_marks_the_default_interval_when_never_chosen(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/reminders")

    assert len(requests) == 1
    assert requests[0].text == RU.reminders_prompt
    assert _button_texts(requests[0].reply_markup) == [
        "○ 4 ч",
        "○ 8 ч",
        "○ 12 ч",
        "● 24 ч",
        f"○ {RU.btn_reminders_off}",
    ]


async def test_marks_the_chosen_option(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(remind_after_hours=0, language="en")

    requests = await feed_message("/reminders")

    assert requests[0].text == EN.reminders_prompt
    assert _button_texts(requests[0].reply_markup) == [
        "○ 4 h",
        "○ 8 h",
        "○ 12 h",
        "○ 24 h",
        f"● {EN.btn_reminders_off}",
    ]


async def test_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/reminders")

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77


async def test_choosing_an_interval_saves_it_and_confirms(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(f"{SET_REMIND_AFTER_PREFIX}8")

    assert (await state.get_data())["remind_after_hours"] == 8
    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert len(edits) == 1
    assert edits[0].text == RU.reminders_set.format(hours="8 ч")
    [[button]] = edits[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data) == (RU.btn_continue, NEXT_EXERCISE)


async def test_turning_reminders_off_confirms_it(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(f"{SET_REMIND_AFTER_PREFIX}0")

    assert (await state.get_data())["remind_after_hours"] == 0
    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert edits[0].text == RU.reminders_off


async def test_choice_survives_answering_an_exercise(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    exercise = make_exercise(recalls=False)
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict(), remind_after_hours=4)

    await feed_message(exercise.answer[0], course=Course([exercise]))

    assert (await state.get_data())["remind_after_hours"] == 4


async def test_snooze_removes_the_buttons_and_promises_a_reminder(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await state.update_data(last_buttoned_message_id=1)
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))

    requests = await feed_callback_query(
        SNOOZE_REMINDER, course=Course([make_exercise()])
    )

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].reply_markup is None
    replies = [r for r in requests if isinstance(r, SendMessage)]
    assert [reply.text for reply in replies] == [RU.reminder_snoozed]
    [[button]] = replies[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data, button.style) == (
        RU.btn_start_now,
        NEXT_EXERCISE,
        None,
    )
    assert [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    # The fake Telegram numbers sent messages from 1000
    assert (await state.get_data())["last_buttoned_message_id"] == 1000
    assert "snoozed_until" in await read_student_record(student_id)


async def test_snooze_after_practice_promises_nothing(
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=0))

    requests = await feed_callback_query(
        SNOOZE_REMINDER, course=Course([make_exercise()])
    )

    assert [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    replies = [r for r in requests if isinstance(r, SendMessage)]
    assert [reply.text for reply in replies] == [RU.reminder_snooze_not_started]
    [[button]] = replies[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data, button.style) == (
        RU.btn_continue,
        NEXT_EXERCISE,
        None,
    )
    assert "snoozed_until" not in await read_student_record(student_id)


async def test_a_second_snooze_tap_only_answers_the_callback(
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))
    course = Course([make_exercise()])
    await feed_callback_query(SNOOZE_REMINDER, course=course)

    requests = await feed_callback_query(SNOOZE_REMINDER, course=course)

    # No reply, but the buttons go, in case the first tap failed before them
    assert [type(r) for r in requests] == [EditMessageReplyMarkup, AnswerCallbackQuery]


async def test_a_second_snooze_tap_survives_buttons_already_removed(
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))
    course = Course([make_exercise()])
    await feed_callback_query(SNOOZE_REMINDER, course=course)
    # The first tap removed the buttons, so Telegram refuses the same edit
    monkeypatch.setattr(
        Message, "edit_reply_markup", _failing_edit("message is not modified")
    )

    requests = await feed_callback_query(SNOOZE_REMINDER, course=course)

    assert [type(r) for r in requests] == [AnswerCallbackQuery]


async def test_a_snooze_tap_raises_an_unexpected_edit_error(
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))
    monkeypatch.setattr(
        Message, "edit_reply_markup", _failing_edit("message can't be edited")
    )

    with pytest.raises(TelegramBadRequest):
        await feed_callback_query(SNOOZE_REMINDER, course=Course([make_exercise()]))

    # check_out() saves in a finally, so a second tap finds the snooze
    assert "snoozed_until" in await read_student_record(student_id)


async def test_a_snooze_tap_on_an_inaccessible_message_replies_with_a_toast(
    feed_raw_update: FeedRawUpdate,
    callback_query_factory: CallbackQueryFactory,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
    chat_id: int,
) -> None:
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))
    raw_update = callback_query_factory(SNOOZE_REMINDER)
    # Telegram sends a message with date 0 when it no longer gives the message,
    # and aiogram parses it as an InaccessibleMessage
    raw_update["callback_query"]["message"] = {
        "message_id": 1,
        "date": 0,
        "chat": {"id": chat_id, "type": "private"},
    }

    requests = await feed_raw_update(raw_update, course=Course([make_exercise()]))

    [answer] = requests
    assert isinstance(answer, AnswerCallbackQuery)
    assert answer.text == RU.reminder_snoozed


def _failing_edit(message: str) -> AsyncMock:
    return AsyncMock(
        side_effect=TelegramBadRequest(
            method=EditMessageReplyMarkup(chat_id=1, message_id=1), message=message
        )
    )


def test_the_snooze_texts_name_the_snooze_interval() -> None:
    # The replies say "in an hour". Change them together with the interval
    assert SNOOZE_INTERVAL == timedelta(hours=1)
    assert "час" in RU.reminder_snoozed
    assert "hour" in EN.reminder_snoozed


def _reminded_record(*, answered_ago_hours: float) -> dict:
    now = datetime.now(UTC)
    return {
        "last_exercise": {
            "answered_at": (now - timedelta(hours=answered_ago_hours)).isoformat()
        },
        "last_reminded_at": (now - timedelta(minutes=10)).isoformat(),
    }
