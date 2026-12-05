from aiogram.fsm.context import FSMContext
from aiogram.methods import (
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
)
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import ReadStudentRecord, SeedStudentRecord
from wiederholen.bot.button_styles import DESTRUCTIVE
from wiederholen.bot.commands.reset import RESET_CANCEL, RESET_CONFIRM
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.l10n import EN, RU
from wiederholen.bot.lesson_recall_limit import STARTED_AT_KEY
from wiederholen.school import Course, StudentID


async def test_reset_command_asks_for_confirmation(feed_message: FeedMessage) -> None:
    requests = await feed_message("/reset", course=Course([]))

    assert len(requests) == 1
    assert requests[0].text == RU.reset_confirm_prompt
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        (btn.callback_data, btn.style)
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert buttons == [(RESET_CANCEL, None), (RESET_CONFIRM, DESTRUCTIVE)]


async def test_reset_command_responds_in_current_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    requests = await feed_message("/reset", course=Course([]))

    assert len(requests) == 1
    assert requests[0].text == EN.reset_confirm_prompt


async def test_confirming_reset_clears_schedule_only(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await seed_student_record(
        student_id,
        {
            "word_schedule": {"warten": {"government": {}}},
            "last_exercise": {"is_recall_optional": False},
        },
    )

    requests = await feed_callback_query(RESET_CONFIRM, course=Course([]))

    assert len(requests) == 2
    assert requests[0].text == RU.reset_done
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    [[button]] = requests[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data) == (RU.btn_start, NEXT_EXERCISE)
    student_record = await read_student_record(student_id)
    assert student_record["word_schedule"] == {}
    assert student_record["last_exercise"]["is_recall_optional"] is False


async def test_confirming_reset_preserves_language(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await state.update_data(
        language="en", language_settled=True, boarded_at="2026-01-01T00:00:00+00:00"
    )
    await seed_student_record(student_id, {"word_schedule": {"x": {"y": {}}}})

    requests = await feed_callback_query(RESET_CONFIRM, course=Course([]))

    assert len(requests) == 2
    assert requests[0].text == EN.reset_done
    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("en", True)
    assert data["boarded_at"] == "2026-01-01T00:00:00+00:00"
    student_record = await read_student_record(student_id)
    assert student_record["word_schedule"] == {}


async def test_confirming_reset_ends_the_current_lesson(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(
        {
            "lesson": {"size": 5, "exercise_keys": ["a", "b"]},
            "lesson_size": 7,
            "topic_groups": ["prepositions"],
            STARTED_AT_KEY: ["2026-11-29T10:00:00+00:00"],
        }
    )

    await feed_callback_query(RESET_CONFIRM, course=Course([]))

    data = await state.get_data()
    assert "lesson" not in data
    assert data["lesson_size"] == 7
    assert data["topic_groups"] == ["prepositions"]
    assert data[STARTED_AT_KEY] == ["2026-11-29T10:00:00+00:00"]


async def test_confirming_reset_ends_the_shown_exercise(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    exercise = make_exercise(distractors=[])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_callback_query(RESET_CONFIRM, course=Course([exercise]))

    assert await state.get_state() is None
    assert "shown_exercise" not in await state.get_data()
    assert not any(isinstance(r, SendMessage) for r in requests)


async def test_confirming_reset_removes_the_options_of_the_shown_exercise(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    exercise = make_exercise()
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_callback_query(RESET_CONFIRM, course=Course([exercise]))

    removal, deletion, done, _ = requests
    assert isinstance(removal, SendMessage)
    assert isinstance(removal.reply_markup, ReplyKeyboardRemove)
    assert isinstance(deletion, DeleteMessage)
    assert isinstance(done, EditMessageText)
    assert done.text == RU.reset_done


async def test_cancelling_reset_keeps_student_record(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    student_record = {"word_schedule": {"warten": {"government": {}}}}
    await seed_student_record(student_id, student_record)

    requests = await feed_callback_query(RESET_CANCEL, course=Course([]))

    assert len(requests) == 2
    assert requests[0].text == RU.reset_cancelled
    assert await read_student_record(student_id) == student_record


async def test_reset_command_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/reset", course=Course([]))

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77


async def test_reset_command_remembers_its_own_confirm_buttons(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await feed_message("/reset", course=Course([]))

    data = await state.get_data()
    assert data["last_buttoned_message_id"] is not None


async def test_confirming_reset_offers_a_next_exercise_button(
    feed_callback_query: FeedCallbackQuery,
) -> None:
    requests = await feed_callback_query(RESET_CONFIRM, course=Course([]))

    edit_text = next(r for r in requests if hasattr(r, "text"))
    assert isinstance(edit_text.reply_markup, InlineKeyboardMarkup)
    buttons = [
        btn.callback_data
        for row in edit_text.reply_markup.inline_keyboard
        for btn in row
    ]
    assert buttons == [NEXT_EXERCISE]


async def test_confirming_reset_remembers_its_next_exercise_button(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(last_buttoned_message_id=1)

    await feed_callback_query(RESET_CONFIRM, course=Course([]))

    data = await state.get_data()
    assert data["last_buttoned_message_id"] is not None


async def test_cancelling_reset_offers_to_continue(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await state.update_data(last_buttoned_message_id=1)

    requests = await feed_callback_query(RESET_CANCEL, course=Course([]))

    assert isinstance(requests[0], EditMessageText)
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    [[button]] = requests[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data) == (RU.btn_continue, NEXT_EXERCISE)
    # The callback's own message, so that a typed command removes the button
    assert (await state.get_data())["last_buttoned_message_id"] == 1
