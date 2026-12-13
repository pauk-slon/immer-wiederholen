from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
)
from aiogram.types import Chat, InlineKeyboardMarkup, Message

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import ReadStudentRecord, SeedStudentRecord
from wiederholen.bot.commands.reminders import SET_REMIND_AFTER_PREFIX
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.l10n import EN, RU
from wiederholen.bot.reminder import tick
from wiederholen.bot.reminder_settings import SNOOZE_INTERVAL, SNOOZE_REMINDER
from wiederholen.school import (
    Course,
    StudentID,
    StudentIdentityStore,
    StudentRecordBook,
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
    assert edits[0].text == RU.reminders_set.format(hours=8)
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
    assert replies[0].reply_markup is None
    assert [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert (await state.get_data())["last_buttoned_message_id"] is None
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

    assert [type(r) for r in requests] == [AnswerCallbackQuery]


async def test_a_snoozed_reminder_comes_after_the_snooze(
    bot: Bot,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    course = Course([make_exercise()])
    await seed_student_record(student_id, _reminded_record(answered_ago_hours=25))
    await feed_callback_query(SNOOZE_REMINDER, course=course)

    async def tick_and_get_sent() -> list[SendMessage]:
        mock_request = AsyncMock(
            side_effect=lambda bot, method, timeout=None: Message(
                message_id=1000,
                date=datetime.now(UTC),
                chat=Chat(id=1, type="private"),
            )
        )
        with patch.object(bot.session, "make_request", mock_request):
            await tick(
                bot, redis_storage, student_record_book, student_identity_store, course
            )
        return [
            call.args[1]
            for call in mock_request.call_args_list
            if isinstance(call.args[1], SendMessage)
        ]

    assert await tick_and_get_sent() == []
    # The end of the snooze
    student_record = await read_student_record(student_id)
    student_record["snoozed_until"] = (
        datetime.now(UTC) - timedelta(minutes=1)
    ).isoformat()
    await seed_student_record(student_id, student_record)

    [sent] = await tick_and_get_sent()
    assert sent.text == RU.reminder_text
    assert await tick_and_get_sent() == []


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
