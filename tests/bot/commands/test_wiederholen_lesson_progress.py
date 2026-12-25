from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.methods import SendMessage
from aiogram.types import InlineKeyboardMarkup

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage, button_styles
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import IntroducePairs, SeedStudentRecord
from wiederholen.bot.commands.wiederholen import (
    NEXT_EXERCISE,
    RECALL,
    STUDY_MORE,
    UserState,
)
from wiederholen.bot.l10n import RU
from wiederholen.bot.lesson_settings import DEFAULT_LESSON_SIZE, FIRST_LESSON_SIZE
from wiederholen.school import Course, Exercise, StudentID


def _course(*words: str, recalls: bool = False) -> Course:
    return Course([make_exercise(word=word, recalls=recalls) for word in words])


def _course_longer_than_a_lesson() -> Course:
    return _course(*(f"wort{i}" for i in range(DEFAULT_LESSON_SIZE + 1)))


def _button_texts(request: Any) -> list[str]:
    assert isinstance(request.reply_markup, InlineKeyboardMarkup)
    return [btn.text for row in request.reply_markup.inline_keyboard for btn in row]


def _sent(requests: list[Any]) -> list[SendMessage]:
    return [r for r in requests if isinstance(r, SendMessage)]


def _last_text(requests: list[Any]) -> str:
    text = _sent(requests)[-1].text
    assert isinstance(text, str)
    return text


async def _shown_exercise(state: FSMContext) -> Exercise:
    return Exercise.from_dict((await state.get_data())["shown_exercise"])


async def _lesson_counters(
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    state: FSMContext,
    course: Course,
    size: int,
) -> list[str]:
    counters = []
    for position in range(1, size + 1):
        if position == 1:
            requests = await feed_message("/wiederholen", course=course)
        else:
            requests = await feed_callback_query(NEXT_EXERCISE, course=course)
        counters.append(_last_text(requests).split(" ")[0])
        exercise = await _shown_exercise(state)
        await feed_message(exercise.answer[0], course=course)
    return counters


async def test_the_first_lesson_has_the_first_lesson_size(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    counters = await _lesson_counters(
        feed_message,
        feed_callback_query,
        state,
        _course_longer_than_a_lesson(),
        FIRST_LESSON_SIZE,
    )

    assert counters == [
        f"{position}/{FIRST_LESSON_SIZE}"
        for position in range(1, FIRST_LESSON_SIZE + 1)
    ]


async def test_a_lesson_after_a_finished_lesson_has_the_default_size(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    day_ago = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    await seed_student_record(student_id, {"last_lesson_finished_at": day_ago})

    counters = await _lesson_counters(
        feed_message,
        feed_callback_query,
        state,
        _course_longer_than_a_lesson(),
        DEFAULT_LESSON_SIZE,
    )

    assert counters == [
        f"{position}/{DEFAULT_LESSON_SIZE}"
        for position in range(1, DEFAULT_LESSON_SIZE + 1)
    ]


async def test_a_lesson_of_one_exercise_gets_no_counter(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/wiederholen", course=_course("warten"))

    assert requests[-1].text.startswith("❓")


async def test_the_last_answer_of_a_lesson_shows_the_summary(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = _course("warten", "hoffen")
    await feed_message("/wiederholen", course=course)
    first = await feed_message("auf", course=course)
    await feed_callback_query(NEXT_EXERCISE, course=course)

    last = await feed_message("an", course=course)

    assert RU.streak_text.split("{")[0] not in first[-1].text
    assert _button_texts(first[-1]) == [RU.cmd_wiederholen]
    result, summary = last[-2:]
    assert result.text.startswith(RU.learn_mark)
    assert result.reply_markup is None
    assert summary.text == RU.streak_text.format(days="1 день")
    assert _button_texts(summary) == [RU.btn_next_lesson]


async def test_a_lesson_that_adds_no_streak_day_gets_no_summary(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    # The first lesson gives both new words. Their answers make them due
    # again today, so the second lesson reviews them on the same day
    course = _course("warten", "hoffen")
    await feed_message("/wiederholen", course=course)
    for _ in range(3):
        await feed_message("auf", course=course)
        await feed_callback_query(NEXT_EXERCISE, course=course)

    last = await feed_message("auf", course=course)

    result = _sent(last)[-1]
    assert result.text.startswith(RU.correct_mark)
    assert _button_texts(result) == [RU.btn_next_lesson]


async def test_before_a_required_recall_the_summary_comes_without_buttons(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    introduce_pairs: IntroducePairs,
) -> None:
    course = _course("warten", "hoffen", recalls=True)
    await introduce_pairs(course.exercises)
    await feed_message("/wiederholen", course=course)
    await feed_message("an", course=course)
    await feed_message("Ich warte auf den Bus.", course=course)
    await feed_callback_query(NEXT_EXERCISE, course=course)

    answer = await feed_message("an", course=course)
    assert await state.get_state() == UserState.recalling
    recall_result = await feed_message("nonsense", course=course)

    result, summary, prompt = _sent(answer)[-3:]
    assert result.text.startswith(RU.wrong_mark)
    assert summary.text == RU.streak_text.format(days="1 день")
    assert summary.reply_markup is None
    assert prompt.text.startswith(RU.recall_prompt.split("{")[0])
    [result] = _sent(recall_result)
    assert result.text.startswith(RU.wrong_mark)
    assert isinstance(result.reply_markup, InlineKeyboardMarkup)
    # A row each, so that neither long label is cut off on a narrow phone
    assert [
        [button.text for button in row] for row in result.reply_markup.inline_keyboard
    ] == [[RU.btn_recall_retry], [RU.btn_next_lesson]]


async def test_a_required_recall_after_a_lesson_without_a_summary_comes_at_once(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    introduce_pairs: IntroducePairs,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    course = _course("warten", "hoffen", recalls=True)
    await introduce_pairs(course.exercises)
    # A lesson an hour ago added today's day of the streak
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    await seed_student_record(
        student_id,
        {
            "last_lesson_finished_at": hour_ago,
            "streak": {"days": 1, "counted_at": hour_ago},
        },
    )
    await feed_message("/wiederholen", course=course)
    await feed_message("auf", course=course)
    await feed_callback_query(NEXT_EXERCISE, course=course)

    answer = await feed_message("an", course=course)

    result, prompt = _sent(answer)[-2:]
    assert result.text.startswith(RU.wrong_mark)
    assert result.reply_markup is None
    assert prompt.text.startswith(RU.recall_prompt.split("{")[0])
    assert await state.get_state() == UserState.recalling


async def test_after_an_optional_recall_the_summary_isnt_repeated(
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = _course("warten", "hoffen", recalls=True)
    await feed_message("/wiederholen", course=course)
    await feed_message("auf", course=course)
    await feed_callback_query(NEXT_EXERCISE, course=course)

    last = await feed_message("auf", course=course)
    await feed_callback_query(RECALL, course=course)
    recall_result = await feed_message("Ich warte auf den Bus.", course=course)

    assert last[-1].text == RU.streak_text.format(days="1 день")
    assert _button_texts(last[-1]) == [RU.btn_recall, RU.btn_next_lesson]
    assert button_styles(last[-1]) == [None, None]
    [result] = _sent(recall_result)
    assert result.text == f"{RU.correct_mark} {RU.correct}"
    assert _button_texts(result) == [RU.btn_next_lesson]


@pytest.mark.parametrize("button", [NEXT_EXERCISE, STUDY_MORE])
async def test_a_next_button_shows_the_exercise_that_waits_for_an_answer(
    button: str,
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = _course_longer_than_a_lesson()
    first = await feed_message("/wiederholen", course=course)
    data = await state.get_data()

    again = await feed_callback_query(button, course=course)

    assert again[-2].text == first[-1].text
    assert first[-1].text.startswith(f"1/{FIRST_LESSON_SIZE}")
    assert await state.get_data() == data | {"last_buttoned_message_id": None}


async def test_the_next_lesson_button_is_in_the_chat_language(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = _course("warten", "hoffen")
    await state.update_data(language="en")
    await feed_message("/wiederholen", course=course)
    await feed_message("auf", course=course)
    await feed_callback_query(NEXT_EXERCISE, course=course)

    last = await feed_message("auf", course=course)

    assert _button_texts(last[-1]) == ["Next lesson"]
