import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, SendMessage
from aiogram.types import InlineKeyboardMarkup
from anthropic import AsyncAnthropic
from opentelemetry import trace as otel_trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer

from tests.plugins.aiogram import (
    FeedCallbackQuery,
    FeedMessage,
    FeedRawUpdate,
    button_styles,
)
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import (
    IntroducePairs,
    ReadStudentRecord,
    SeedStudentRecord,
)
from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.lesson_recall import (
    _WAITING_SINCE_KEY,
    DONT_KNOW,
    NEXT_SENTENCE,
    RESEND,
    LessonRecallState,
)
from wiederholen.bot.commands.wiederholen import (
    LESSON_RECALL,
    NEXT_EXERCISE,
    RECALL,
    SKIP_LESSON_RECALL,
)
from wiederholen.bot.l10n import EN, RU
from wiederholen.bot.lesson_recall_limit import DAILY_LESSON_RECALLS, STARTED_AT_KEY
from wiederholen.school import (
    AIGenerationError,
    Course,
    Exercise,
    LessonRecall,
    LessonRecallSentence,
    Pair,
    StudentID,
    StudentRecordBook,
    TranslationCheck,
)
from wiederholen.school.curriculum import Area, TopicGroup

GUIDE = "Write two sentences."
WARTEN = make_exercise(word="warten", answer="auf")
HOFFEN = make_exercise(word="hoffen", answer="auf")
DENKEN = make_exercise(word="denken", answer="an", distractors=["auf", "für", "um"])
ACHTEN = make_exercise(word="achten", answer="auf")
COURSE = Course([WARTEN, HOFFEN, DENKEN, ACHTEN], lesson_recall_guide=GUIDE)
WORDS = ("warten", "hoffen", "denken", "achten")
NEXT_LESSON = (RU.btn_next_lesson, NEXT_EXERCISE)
PRACTICE = [
    (RU.btn_lesson_recall_start, LESSON_RECALL),
    (RU.btn_recall_skip, SKIP_LESSON_RECALL),
]


def _lesson_recall(*texts: str, language: Any = "ru") -> LessonRecall:
    return LessonRecall(
        exercises=(WARTEN, HOFFEN),
        sentences=tuple(
            LessonRecallSentence(
                text=text, reference=f"Ref {i}", exercise_indexes=(i % 2,)
            )
            for i, text in enumerate(texts)
        ),
        language=language,
    )


@pytest.fixture(autouse=True)
async def lesson_of_every_word(state: FSMContext) -> None:
    # 4, the number of WORDS, isn't an option of /lesson
    await state.update_data(lesson_size=5)


@pytest.fixture
def flags() -> dict[str, frozenset[int]]:
    return {}


@pytest.fixture
def client() -> Mock:
    return Mock(spec=AsyncAnthropic)


@pytest.fixture
def generate() -> Iterator[AsyncMock]:
    mock = AsyncMock(return_value=_lesson_recall("Первая фраза.", "Вторая фраза."))
    with patch("wiederholen.bot.commands.lesson_recall.generate_lesson_recall", mock):
        yield mock


@pytest.fixture
def check() -> Iterator[AsyncMock]:
    mock = AsyncMock(
        return_value=TranslationCheck(
            is_correct=True, explanation=None, correction=None
        )
    )
    with patch("wiederholen.bot.commands.lesson_recall.check_translation", mock):
        yield mock


@pytest.fixture
def send(
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    flags: dict,
    client: Mock,
):
    class Send:
        async def message(self, text: str, **kwargs) -> list[Any]:
            return await feed_message(text, **self._kwargs(kwargs))

        async def callback(self, data: str, **kwargs) -> list[Any]:
            return await feed_callback_query(data, **self._kwargs(kwargs))

        def _kwargs(self, kwargs: dict) -> dict:
            return {
                "course": COURSE,
                "feature_flags": flags,
                "anthropic_client": client,
            } | kwargs

    return Send()


async def _shown_exercise(state: FSMContext) -> Exercise:
    return Exercise.from_dict((await state.get_data())["shown_exercise"])


async def _answer_lesson(
    send: Any, state: FSMContext, rights: list[bool], **kwargs
) -> list[Any]:
    await send.message("/wiederholen", **kwargs)
    requests: list[Any] = []
    for index, right in enumerate(rights):
        if index > 0:
            await send.callback(NEXT_EXERCISE, **kwargs)
        exercise = await _shown_exercise(state)
        requests = await send.message(
            exercise.answer[0] if right else "falsch", **kwargs
        )
    return requests


async def _finish_lesson(send: Any, state: FSMContext, **kwargs) -> list[Any]:
    return await _answer_lesson(send, state, [False, True, True, True], **kwargs)


def _course_with_recalls(words: tuple[str, ...] = WORDS) -> Course:
    return Course(
        [make_exercise(word=word, recalls=True) for word in words],
        lesson_recall_guide=GUIDE,
    )


def _sent(requests: list[Any]) -> list[SendMessage]:
    return [r for r in requests if isinstance(r, SendMessage)]


def _buttons(request: Any) -> list[tuple[str, str | None]]:
    assert isinstance(request.reply_markup, InlineKeyboardMarkup)
    return [
        (button.text, button.callback_data)
        for row in request.reply_markup.inline_keyboard
        for button in row
    ]


async def _start(send: Any, state: FSMContext) -> list[Any]:
    await _finish_lesson(send, state)
    return await send.callback(LESSON_RECALL)


def _summary(requests: list[Any]) -> SendMessage:
    [summary] = [
        r
        for r in _sent(requests)
        if (r.text or "").startswith(RU.streak_text.split("{")[0])
    ]
    return summary


async def test_a_lesson_finished_before_first_answers_were_kept_marks_none(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    data = await state.get_data()
    del data["finished_lesson"]["first_answer_exercise_keys"]
    await state.set_data(data)

    await send.callback(LESSON_RECALL)

    assert generate.call_args.kwargs["first_answer_exercise_keys"] == frozenset()


async def test_the_summary_has_the_start_and_below_it_the_skip_button(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    requests = await _finish_lesson(send, state)

    summary = _sent(requests)[-1]
    assert summary.text is not None
    assert summary.text.endswith(RU.lesson_recall_offer)
    assert _buttons(summary) == PRACTICE
    assert isinstance(summary.reply_markup, InlineKeyboardMarkup)
    # The skip button in a row of its own, below the start
    assert [len(row) for row in summary.reply_markup.inline_keyboard] == [1, 1]
    assert button_styles(summary) == [RECOMMENDED, None]
    generate.assert_not_called()


async def test_skip_starts_the_next_lesson_without_a_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)

    requests = await send.callback(SKIP_LESSON_RECALL)

    generate.assert_not_called()
    assert any(isinstance(r, EditMessageReplyMarkup) for r in requests)
    assert await state.get_state() == "UserState:answering"
    assert (await state.get_data())["shown_lesson_counter"][0] == 1
    assert STARTED_AT_KEY not in await state.get_data()

    assert STARTED_AT_KEY not in await state.get_data()


async def test_skip_during_the_generation_leaves_it_alone(
    send: Any, state: FSMContext
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time()})

    await send.callback(SKIP_LESSON_RECALL)

    assert await state.get_state() == LessonRecallState.generating.state


async def test_skip_after_a_lost_generation_leaves_no_lesson_recall_behind(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 120})

    await send.callback(SKIP_LESSON_RECALL)

    assert await state.get_state() == "UserState:answering"
    assert _WAITING_SINCE_KEY not in await state.get_data()


async def test_skip_after_a_lost_generation_on_a_done_day_clears_the_state(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 120})

    await send.callback(
        SKIP_LESSON_RECALL, course=Course([], lesson_recall_guide=GUIDE)
    )

    assert await state.get_state() is None
    requests = await send.message("hallo")
    assert RU.lesson_recall_generation_failed not in [r.text for r in _sent(requests)]


async def test_a_skip_during_the_start_of_a_lesson_recall_stops_it(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)

    async def skip_lands(state: FSMContext) -> None:
        await state.update_data(finished_lesson=None)

    with patch(
        "wiederholen.bot.commands.lesson_recall.forget_buttoned_message",
        side_effect=skip_lands,
    ):
        await send.callback(LESSON_RECALL)

    generate.assert_not_called()
    assert await state.get_state() is None
    assert STARTED_AT_KEY not in await state.get_data()


async def test_skip_after_the_start_leaves_the_lesson_recall_alone(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)

    await send.callback(SKIP_LESSON_RECALL)

    assert await state.get_state() == LessonRecallState.translating.state


async def test_a_start_after_skip_starts_no_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await send.callback(SKIP_LESSON_RECALL)
    shown = (await state.get_data())["shown_exercise"]

    await send.callback(LESSON_RECALL)

    generate.assert_not_called()
    assert await state.get_state() == "UserState:answering"
    assert (await state.get_data())["shown_exercise"] == shown


async def test_the_practice_offer_stays_right_above_its_button(
    send: Any, state: FSMContext
) -> None:
    boarded_at = datetime.now(UTC) - timedelta(days=4)
    await state.update_data(language="ru", boarded_at=boarded_at.isoformat())

    requests = await _finish_lesson(send, state, language_code="en")

    summary = _sent(requests)[-1]
    assert summary.text is not None
    assert f"{EN.language_offer}: /language" in summary.text
    assert summary.text.endswith(RU.lesson_recall_offer)


async def test_without_an_api_key_there_is_no_lesson_recall(
    send: Any, state: FSMContext
) -> None:
    requests = await _finish_lesson(send, state, anthropic_client=None)

    assert _buttons(_sent(requests)[-1]) == [NEXT_LESSON]


async def test_a_lesson_with_a_lesson_recall_gets_no_optional_recall(
    send: Any, state: FSMContext
) -> None:
    requests = await _answer_lesson(send, state, [True], course=_course_with_recalls())

    assert _buttons(_sent(requests)[-1]) == [(RU.cmd_wiederholen, NEXT_EXERCISE)]


async def test_a_lesson_of_three_exercises_has_a_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    course = _course_with_recalls(WORDS[:3])

    requests = await _answer_lesson(send, state, [True, True, True], course=course)

    assert _buttons(_sent(requests)[-1]) == PRACTICE


async def test_a_lesson_of_two_exercises_has_no_lesson_recall(
    send: Any, state: FSMContext
) -> None:
    course = _course_with_recalls(WORDS[:2])

    first = await _answer_lesson(send, state, [True], course=course)
    await send.callback(NEXT_EXERCISE, course=course)
    last = await send.message((await _shown_exercise(state)).answer[0], course=course)

    assert RECALL in [data for _, data in _buttons(_sent(first)[-1])]
    assert NEXT_LESSON in _buttons(_sent(last)[-1])


async def test_a_lesson_with_a_lesson_recall_gets_no_required_recall(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    introduce_pairs: IntroducePairs,
) -> None:
    course = _course_with_recalls()
    await introduce_pairs(course.exercises)

    first = await _answer_lesson(send, state, [False], course=course)
    await send.callback(NEXT_EXERCISE, course=course)
    for _ in range(2):
        await send.message((await _shown_exercise(state)).answer[0], course=course)
        await send.callback(NEXT_EXERCISE, course=course)
    last = await send.message("falsch", course=course)

    assert _buttons(_sent(first)[-1]) == [(RU.cmd_wiederholen, NEXT_EXERCISE)]
    assert _buttons(_sent(last)[-1]) == PRACTICE


async def test_the_start_sends_the_lesson_and_shows_the_first_sentence(
    send: Any, state: FSMContext, generate: AsyncMock, client: Mock
) -> None:
    await _finish_lesson(send, state)
    finished_lesson = (await state.get_data())["finished_lesson"]

    requests = await send.callback(LESSON_RECALL)

    assert any(isinstance(r, EditMessageReplyMarkup) for r in requests)
    args, kwargs = generate.call_args
    assert args[0] is client
    assert [e.content_key for e in args[1]] == finished_lesson["exercise_keys"]
    assert kwargs["wrong_exercise_keys"] == frozenset(
        finished_lesson["wrong_exercise_keys"]
    )
    assert len(kwargs["wrong_exercise_keys"]) == 1
    assert kwargs["first_answer_exercise_keys"] == frozenset(
        finished_lesson["exercise_keys"]
    )
    assert kwargs["guide"] == (GUIDE,)
    assert kwargs["language"] == "ru"
    (sentence,) = _sent(requests)
    assert sentence.text == "1/2 ✍️ Переведите:\nПервая фраза."
    assert _buttons(sentence) == [(RU.btn_lesson_recall_dont_know, DONT_KNOW)]
    assert await state.get_state() == LessonRecallState.translating.state


async def test_a_second_tap_during_the_generation_asks_to_wait(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time()})

    requests = await send.callback(LESSON_RECALL)

    generate.assert_not_called()
    answers = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert [a.text for a in answers] == [RU.lesson_recall_wait]
    assert _sent(requests) == []
    assert not any(isinstance(r, EditMessageReplyMarkup) for r in requests)
    assert STARTED_AT_KEY not in await state.get_data()


async def test_a_tap_after_a_lost_generation_starts_again(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 120})

    await send.callback(LESSON_RECALL)

    generate.assert_called_once()
    assert await state.get_state() == LessonRecallState.translating.state


async def test_a_late_tap_keeps_the_started_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    data = await state.get_data()

    requests = await send.callback(LESSON_RECALL)

    generate.assert_called_once()
    assert _sent(requests) == []
    assert await state.get_state() == LessonRecallState.translating.state
    assert await state.get_data() == data


async def test_continue_without_a_finished_lesson_shows_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await send.callback(LESSON_RECALL)

    generate.assert_not_called()
    assert await state.get_state() == "UserState:answering"


async def test_continue_without_an_api_key_shows_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state, anthropic_client=None)

    await send.callback(LESSON_RECALL, anthropic_client=None)

    generate.assert_not_called()
    assert await state.get_state() == "UserState:answering"


async def _use_up_the_daily_limit(state: FSMContext, hours_ago: float = 1) -> None:
    started_at = time.time() - hours_ago * 60 * 60
    await state.update_data({STARTED_AT_KEY: [started_at] * DAILY_LESSON_RECALLS})


async def test_a_started_lesson_recall_counts_toward_the_daily_limit(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await send.message("/wiederholen")

    assert len((await state.get_data())[STARTED_AT_KEY]) == 1


async def test_a_failed_generation_does_not_count_toward_the_daily_limit(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    generate.side_effect = AIGenerationError("boom")

    await _start(send, state)

    assert STARTED_AT_KEY not in await state.get_data()


async def test_after_the_daily_limit_continue_shows_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _use_up_the_daily_limit(state)

    requests = await _finish_lesson(send, state)
    await send.callback(LESSON_RECALL)

    assert _buttons(_sent(requests)[-1]) == [NEXT_LESSON]
    generate.assert_not_called()
    assert await state.get_state() == "UserState:answering"


async def test_after_the_daily_limit_the_summary_says_when_practice_returns(
    send: Any, state: FSMContext
) -> None:
    await _use_up_the_daily_limit(state, hours_ago=1)

    requests = await _finish_lesson(send, state)

    summary = _sent(requests)[-1].text
    assert summary is not None
    assert summary.endswith(RU.lesson_recall_limit_text.format(wait="23 ч"))


async def test_a_day_with_more_lesson_recalls_waits_until_fewer_than_the_limit(
    send: Any, state: FSMContext
) -> None:
    # Six lesson recalls from a time with the unlimited flag: the practice
    # comes back when the fourth oldest stops counting, 7 hours from now
    now = time.time()
    hours_ago = [20, 19, 18, 17, 16, 1]
    await state.update_data({STARTED_AT_KEY: [now - h * 60 * 60 for h in hours_ago]})

    requests = await _finish_lesson(send, state)

    summary = _sent(requests)[-1].text
    assert summary is not None
    assert summary.endswith(RU.lesson_recall_limit_text.format(wait="7 ч"))


async def test_after_the_daily_limit_the_optional_recall_comes_back(
    send: Any, state: FSMContext
) -> None:
    await _use_up_the_daily_limit(state)

    requests = await _answer_lesson(send, state, [True], course=_course_with_recalls())

    assert RECALL in [data for _, data in _buttons(_sent(requests)[-1])]


async def test_a_lesson_recall_older_than_a_day_does_not_count(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _use_up_the_daily_limit(state, hours_ago=25)

    requests = await _finish_lesson(send, state)
    await send.callback(LESSON_RECALL)

    assert _buttons(_summary(requests)) == PRACTICE
    assert RU.lesson_recall_limit_text.split("{")[0] not in str(_summary(requests).text)
    assert len((await state.get_data())[STARTED_AT_KEY]) == 1


async def test_a_chat_in_the_unlimited_flag_has_no_daily_limit(
    send: Any, state: FSMContext, generate: AsyncMock, chat_id: int
) -> None:
    flags = {"lesson_recall_unlimited": frozenset({chat_id})}
    await _use_up_the_daily_limit(state)

    requests = await _finish_lesson(send, state, feature_flags=flags)

    assert _buttons(_summary(requests)) == PRACTICE
    assert RU.lesson_recall_limit_text.split("{")[0] not in str(_summary(requests).text)


async def test_the_daily_limit_is_recorded_on_the_update_span(
    send: Any, state: FSMContext
) -> None:
    await _use_up_the_daily_limit(state)
    await _answer_lesson(send, state, [True, True, True])
    await send.callback(NEXT_EXERCISE)

    with patch(
        "wiederholen.bot.commands.wiederholen.trace", spec=otel_trace
    ) as mock_trace:
        await send.message((await _shown_exercise(state)).answer[0])

    set_attribute = mock_trace.get_current_span.return_value.set_attribute
    set_attribute.assert_any_call("lesson_recall.limit_reached", True)


async def test_a_start_skips_exercises_that_the_course_no_longer_has(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state, anthropic_client=None)

    await send.callback(
        LESSON_RECALL, course=Course([HOFFEN], lesson_recall_guide=GUIDE)
    )

    assert list(generate.call_args.args[1]) == [HOFFEN]


async def test_a_course_without_the_exercises_of_the_lesson_fails_the_start(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state, anthropic_client=None)
    other = make_exercise(word="singen")

    requests = await send.callback(
        LESSON_RECALL, course=Course([other], lesson_recall_guide=GUIDE)
    )

    generate.assert_not_called()
    assert _sent(requests)[-1].text == RU.lesson_recall_generation_failed


async def test_a_failed_generation_leads_to_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    generate.side_effect = AIGenerationError("boom")

    requests = await send.callback(LESSON_RECALL)

    message = _sent(requests)[-1]
    assert message.text == RU.lesson_recall_generation_failed
    assert _buttons(message) == [(RU.cmd_wiederholen, NEXT_EXERCISE)]
    assert await state.get_state() is None


async def test_a_generation_result_is_dropped_if_the_chat_moved_on(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    async def move_on(*args, **kwargs) -> LessonRecall:
        await state.set_state(None)
        return _lesson_recall("Фраза.")

    generate.side_effect = move_on
    await _finish_lesson(send, state)

    requests = await send.callback(LESSON_RECALL)

    assert _sent(requests) == []
    assert len((await state.get_data())[STARTED_AT_KEY]) == 1


async def test_a_translation_is_checked(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock, client: Mock
) -> None:
    await _start(send, state)

    requests = await send.message("Wir warten.")

    args, kwargs = check.call_args
    assert args[0] is client
    assert args[1] == generate.return_value
    assert args[2:] == (0, "Wir warten.")
    assert kwargs == {"guide": (GUIDE,)}
    [result] = _sent(requests)
    assert result.text == f"{RU.correct_mark} {RU.correct}"


async def test_a_right_translation_waits_for_the_learner(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    [result] = _sent(await send.message("Wir warten."))

    assert _buttons(result) == [(RU.btn_next_sentence, NEXT_SENTENCE)]
    assert await state.get_state() == LessonRecallState.reading.state
    [sentence] = _sent(await send.callback(NEXT_SENTENCE))
    assert sentence.text == "2/2 ✍️ Переведите:\nВторая фраза."


async def test_a_wrong_translation_shows_the_correction_then_the_explanation(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False,
        explanation="После warten нужен auf.",
        correction="Wir warten auf <b>.",
    )

    requests = await send.message("Wir warten für <b>.")

    assert _sent(requests)[-1].text == (
        "✏️ Ваш вариант с исправлениями:\n<blockquote>Wir warten <u>auf</u> &lt;b&gt;.</blockquote>"
        "\n\nПосле warten нужен auf."
    )
    assert _sent(requests)[-1].parse_mode == "HTML"


async def test_a_completion_marks_every_added_word_then_the_explanation(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=True,
        explanation="«Ой» и «опять» — это ach и schon wieder.",
        correction=None,
        completion="Ach, du <erschrickst> schon wieder!",
    )

    requests = await send.message("Du <erschrickst>")

    assert _sent(requests)[-1].text == (
        f"{RU.correct_mark} Правильно! Можно добавить:\n<blockquote><u>Ach</u>, du &lt;erschrickst&gt; "
        "<u>schon</u> <u>wieder</u>!</blockquote>"
        "\n\n«Ой» и «опять» — это ach и schon wieder."
    )


@pytest.mark.parametrize(
    "completion",
    [
        "Du erschreckst schon wieder.",
        "Du erschrickstst",
        "Du erschrickst",
        "du erschrickst!",
    ],
    ids=[
        "changes a word",
        "adds letters",
        "same as the answer",
        "differs in case and punctuation",
    ],
)
async def test_a_completion_that_doesnt_only_add_words_isnt_shown(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock, completion: str
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=True, explanation=None, correction=None, completion=completion
    )

    requests = await send.message("Du erschrickst")

    assert _sent(requests)[-1].text == f"{RU.correct_mark} {RU.correct}"


async def test_a_correction_that_only_removes_words_strikes_them_through(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction="Wir warten auf den Bus."
    )

    requests = await send.message("Wir warten sehr auf den Bus.")

    assert _sent(requests)[-1].text == (
        "✏️ "
        "Ваш вариант с исправлениями:\n<blockquote>Wir warten <s>sehr</s> auf den Bus.</blockquote>"
    )


async def test_a_correction_that_changes_most_words_has_no_marks(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction="Wir warten auf <den> Bus."
    )

    requests = await send.message("Ich hoffe für ein Auto.")

    assert _sent(requests)[-1].text == (
        "✏️ Ваш вариант с исправлениями:\n<blockquote>Wir warten auf &lt;den&gt; Bus.</blockquote>"
    )


async def test_a_short_correction_with_two_changes_keeps_its_marks(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction="Er ist geblieben."
    )

    requests = await send.message("Er hat gewartet.")

    assert _sent(requests)[-1].text == (
        "✏️ Ваш вариант с исправлениями:\n<blockquote>Er <u>ist</u> <u>geblieben</u>.</blockquote>"
    )


async def test_an_unchanged_correction_shows_the_reference(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction="Wir warten."
    )

    requests = await send.message(" Wir warten. ")

    assert (
        _sent(requests)[-1].text
        == "❌ Вариант перевода:\n<blockquote>Ref 0</blockquote>"
    )


async def test_a_wrong_translation_without_a_correction_shows_the_reference_first(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation="После warten нужен auf <b>.", correction=None
    )

    requests = await send.message("Wir warten für.")

    assert _sent(requests)[-1].text == (
        "❌ Вариант перевода:\n<blockquote>Ref 0</blockquote>"
        "\n\nПосле warten нужен auf &lt;b&gt;."
    )
    assert _sent(requests)[-1].parse_mode == "HTML"


_RECALL_WITH_MARKUP_IN_THE_REFERENCE = LessonRecall(
    exercises=(WARTEN,),
    sentences=(
        LessonRecallSentence(
            text="Первая фраза.", reference="Tom & <Jerry>", exercise_indexes=(0,)
        ),
    ),
    language="ru",
)


async def test_a_wrong_translation_escapes_the_reference(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    generate.return_value = _RECALL_WITH_MARKUP_IN_THE_REFERENCE
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction=None
    )

    requests = await send.message("Wir warten.")

    assert _sent(requests)[-2].text == (
        "❌ Вариант перевода:\n<blockquote>Tom &amp; &lt;Jerry&gt;</blockquote>"
    )


async def test_dont_know_escapes_the_reference(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    generate.return_value = _RECALL_WITH_MARKUP_IN_THE_REFERENCE
    await _start(send, state)

    requests = await send.callback(DONT_KNOW)

    assert (
        _sent(requests)[-1].text
        == "💡 Вариант перевода:\n<blockquote>Tom &amp; &lt;Jerry&gt;</blockquote>"
    )


async def test_the_last_result_leads_to_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    await send.message("Wir warten.")
    await send.callback(NEXT_SENTENCE)

    requests = await send.message("Ich hoffe.")

    result, summary = _sent(requests)
    assert result.text == f"{RU.correct_mark} {RU.correct}"
    assert result.reply_markup is None
    assert summary.text == RU.practice_streak_text.format(days="1 день")
    assert _buttons(summary) == [NEXT_LESSON]
    assert await state.get_state() is None
    data = await state.get_data()
    assert "lesson_recall" not in data
    assert "finished_lesson" not in data
    assert "lesson" in data


async def test_dont_know_on_the_last_sentence_leads_to_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await send.callback(DONT_KNOW)
    await send.callback(NEXT_SENTENCE)

    requests = await send.callback(DONT_KNOW)

    # Without a streak with practice, nothing is left for a summary
    [reference] = _sent(requests)
    assert reference.text == "💡 Вариант перевода:\n<blockquote>Ref 1</blockquote>"
    assert _buttons(reference) == [NEXT_LESSON]


async def test_a_next_exercise_button_of_another_message_leaves_the_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    await send.callback(NEXT_EXERCISE)
    await send.message("Wir warten.")

    check.assert_not_called()
    assert await state.get_state() != LessonRecallState.translating.state


async def test_a_failed_check_keeps_the_answer_for_another_try(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.side_effect = AIGenerationError("boom")

    requests = await send.message("Wir warten.")

    message = _sent(requests)[-1]
    assert message.text == RU.lesson_recall_check_failed
    assert _buttons(message) == [
        (RU.btn_lesson_recall_resend, RESEND),
        (RU.btn_lesson_recall_skip, DONT_KNOW),
    ]
    assert button_styles(message) == [RECOMMENDED, None]
    check.side_effect = None
    requests = await send.callback(RESEND)
    assert check.call_args.args[2:] == (0, "Wir warten.")
    assert _sent(requests)[-1].text == f"{RU.correct_mark} {RU.correct}"


async def test_a_resend_without_an_answer_does_nothing(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    requests = await send.callback(RESEND)

    check.assert_not_called()
    assert _sent(requests) == []


async def test_dont_know_shows_the_reference_without_a_model_call(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    requests = await send.callback(DONT_KNOW)

    check.assert_not_called()
    [reference] = _sent(requests)
    assert reference.text == "💡 Вариант перевода:\n<blockquote>Ref 0</blockquote>"
    assert reference.parse_mode == "HTML"
    assert _buttons(reference) == [(RU.btn_next_sentence, NEXT_SENTENCE)]


async def test_dont_know_shows_the_explanation_of_the_sentence(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    generate.return_value = LessonRecall(
        exercises=(WARTEN,),
        sentences=(
            LessonRecallSentence(
                text="Первая фраза.",
                reference="Wir warten auf den Bus.",
                exercise_indexes=(0,),
                explanation="После warten нужен auf <b>.",
            ),
        ),
        language="ru",
    )
    await _start(send, state)

    requests = await send.callback(DONT_KNOW)

    check.assert_not_called()
    assert _sent(requests)[-1].text == (
        "💡 Вариант перевода:\n<blockquote>Wir warten auf den Bus.</blockquote>"
        "\n\nПосле warten нужен auf &lt;b&gt;."
    )


async def test_a_second_fast_dont_know_doesnt_skip_the_next_sentence(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await send.callback(DONT_KNOW)

    requests = await send.callback(DONT_KNOW)

    assert _sent(requests) == []
    assert (await state.get_data())["lesson_recall_position"] == 1
    assert await state.get_state() == LessonRecallState.reading.state


async def test_dont_know_on_an_inaccessible_message_does_nothing(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    feed_raw_update: FeedRawUpdate,
    telegram_user_id: int,
) -> None:
    await _start(send, state)

    requests = await feed_raw_update(
        {
            "update_id": 4,
            "callback_query": {
                "id": "x",
                "from": {"id": telegram_user_id, "is_bot": False, "first_name": "T"},
                "chat_instance": "1",
                "data": DONT_KNOW,
            },
        },
        course=COURSE,
    )

    assert _sent(requests) == []
    assert (await state.get_data())["lesson_recall_position"] == 0


@pytest.mark.parametrize(
    "waiting", [LessonRecallState.generating, LessonRecallState.checking]
)
async def test_a_message_while_the_model_works_gets_a_short_reply(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock, waiting: Any
) -> None:
    await _start(send, state)
    await state.set_state(waiting)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 10})

    requests = await send.message("Hallo?")

    assert [r.text for r in _sent(requests)] == [RU.lesson_recall_wait]
    check.assert_not_called()


async def test_a_lost_generation_leads_to_the_next_exercise(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 120})

    requests = await send.message("Hallo?")

    assert _sent(requests)[-1].text == RU.lesson_recall_generation_failed
    assert await state.get_state() is None


async def test_a_lost_check_offers_to_send_the_answer_again(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    await state.set_state(LessonRecallState.checking)
    await state.update_data(
        {"lesson_recall_answer": "Wir warten.", _WAITING_SINCE_KEY: time.time() - 120}
    )

    requests = await send.message("Hallo?")

    check.assert_not_called()
    assert _sent(requests)[-1].text == RU.lesson_recall_check_failed
    await send.callback(RESEND)
    assert check.call_args.args[2:] == (0, "Wir warten.")


async def test_a_check_result_is_dropped_if_the_sentence_changed(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    async def second_message_moves_on(*args, **kwargs) -> TranslationCheck:
        await state.update_data(lesson_recall_position=1)
        return TranslationCheck(is_correct=True, explanation=None, correction=None)

    check.side_effect = second_message_moves_on

    requests = await send.message("Wir warten.")

    assert _sent(requests) == []


async def test_a_check_result_is_dropped_if_the_chat_moved_on(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    async def move_on(*args, **kwargs) -> TranslationCheck:
        await state.set_state(None)
        return TranslationCheck(is_correct=True, explanation=None, correction=None)

    check.side_effect = move_on

    requests = await send.message("Wir warten.")

    assert _sent(requests) == []


async def test_a_dropped_check_result_records_no_mistakes(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
) -> None:
    await _start(send, state)

    async def move_on(*args, **kwargs) -> TranslationCheck:
        await state.set_state(None)
        return TranslationCheck(
            is_correct=False,
            explanation=None,
            correction=None,
            mistakes=(Pair(word="warten", topic="government"),),
        )

    check.side_effect = move_on

    with patch("wiederholen.bot.commands.lesson_recall.default_tracer", tracer):
        await send.message("Wir warten.")

    (span,) = exporter.get_finished_spans()
    assert "lesson_recall.mistakes" not in (span.attributes or {})
    assert span.events == ()


async def test_a_button_while_checking_asks_to_wait(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await state.set_state(LessonRecallState.checking)

    requests = await send.callback(DONT_KNOW)

    answers = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert [a.text for a in answers] == [RU.lesson_recall_wait]
    assert _sent(requests) == []


async def test_an_old_dont_know_button_is_answered(
    send: Any, state: FSMContext
) -> None:
    requests = await send.callback(DONT_KNOW)

    assert any(isinstance(r, AnswerCallbackQuery) for r in requests)
    assert _sent(requests) == []


async def test_a_too_long_translation_isnt_checked(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    requests = await send.message("Wir warten " + "sehr " * 60)

    check.assert_not_called()
    notice, sentence = _sent(requests)
    assert notice.text == RU.lesson_recall_too_long.format(limit=300)
    assert sentence.text == "1/2 ✍️ Переведите:\nПервая фраза."
    assert _buttons(sentence) == [(RU.btn_lesson_recall_dont_know, DONT_KNOW)]
    assert any(isinstance(r, EditMessageReplyMarkup) for r in requests)
    assert await state.get_state() == LessonRecallState.translating.state


async def test_a_translation_of_the_maximum_length_is_checked(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    await send.message("a" * 300 + "  ")

    check.assert_called_once()


async def test_a_too_long_translation_is_recorded_on_the_update_span(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)

    with patch(
        "wiederholen.bot.commands.lesson_recall.trace", spec=otel_trace
    ) as mock_trace:
        await send.message("a" * 301)

    set_attribute = mock_trace.get_current_span.return_value.set_attribute
    set_attribute.assert_called_once_with("lesson_recall.too_long", True)


async def test_a_message_without_text_shows_the_sentence_again(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    feed_raw_update: FeedRawUpdate,
    chat_id: int,
    flags: dict,
) -> None:
    await _start(send, state)

    requests = await feed_raw_update(
        {
            "update_id": 3,
            "message": {
                "message_id": 2,
                "date": datetime.now(tz=UTC),
                "chat": {"id": chat_id, "type": "private"},
                "from": {"id": chat_id, "is_bot": False, "first_name": "Test"},
                "sticker": {
                    "file_id": "x",
                    "file_unique_id": "x",
                    "type": "regular",
                    "width": 1,
                    "height": 1,
                    "is_animated": False,
                    "is_video": False,
                },
            },
        },
        course=COURSE,
        feature_flags=flags,
    )

    check.assert_not_called()
    assert _sent(requests)[-1].text == "1/2 ✍️ Переведите:\nПервая фраза."


async def test_wiederholen_ends_the_lesson_recall(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)

    await send.message("/wiederholen")

    check.assert_not_called()
    assert await state.get_state() == "UserState:answering"


async def test_a_wait_reply_uses_the_language_of_the_start(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    generate.return_value = _lesson_recall("Sentence one.", "Two.", language="en")
    await _start(send, state)
    await state.set_state(LessonRecallState.checking)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 10})

    requests = await send.message("Hallo?")

    assert [r.text for r in _sent(requests)] == ["⏳ One moment, I'm still thinking…"]


async def test_the_check_uses_the_language_of_the_start(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    generate.return_value = _lesson_recall("Sentence one.", "Two.", language="en")
    await _start(send, state)

    requests = await send.message("Wir warten.")

    assert _sent(requests)[-1].text == "✅ Correct!"


async def test_the_task_and_the_check_get_the_language_part_of_the_start(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    course = replace(
        COURSE, lesson_recall_guide_parts={"ru": "Russian", "en": "English"}
    )
    await _finish_lesson(send, state, course=course)
    await send.callback(LESSON_RECALL, course=course)
    await state.update_data(language="en")

    await send.message("Wir warten.", course=course)

    assert generate.call_args.kwargs["guide"] == (GUIDE, "Russian")
    assert check.call_args.kwargs["guide"] == (GUIDE, "Russian")


async def test_a_language_outside_the_course_gets_the_default_language_part(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    course = replace(COURSE, lesson_recall_guide_parts={"ru": "Russian"})
    await state.update_data(language="tr")
    await _finish_lesson(send, state, course=course)

    await send.callback(LESSON_RECALL, course=course)

    assert generate.call_args.kwargs["guide"] == (GUIDE, "Russian")
    assert generate.call_args.kwargs["language"] == "ru"


async def test_the_spans_record_the_generation_and_the_check(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
) -> None:
    def echo_exercises(_client: Any, exercises: Any, **_kwargs: Any) -> LessonRecall:
        return LessonRecall(
            exercises=tuple(exercises),
            sentences=(
                LessonRecallSentence(
                    text="Раз.", reference="Eins.", exercise_indexes=(0,)
                ),
                LessonRecallSentence(
                    text="Два.", reference="Zwei.", exercise_indexes=(0, 2)
                ),
            ),
            language="ru",
        )

    generate.side_effect = echo_exercises
    with patch("wiederholen.bot.commands.lesson_recall.default_tracer", tracer):
        await _start(send, state)
        check.return_value = TranslationCheck(
            is_correct=False, explanation=None, correction="Wir warten auf."
        )
        await send.message("Wir warten.")
        await send.callback(NEXT_SENTENCE)
        check.side_effect = AIGenerationError("model did not call the expected tool")
        await send.message("Ich hoffe.")
        check.side_effect = None
        check.return_value = TranslationCheck(
            is_correct=False, explanation=None, correction=None
        )
        await send.message("Wir hoffen.")

    generation, corrected, failure, uncorrected = exporter.get_finished_spans()
    assert generation.name == "lesson_recall.generate"
    assert dict(generation.attributes or {}) == {
        "lesson_recall.exercises": 4,
        "lesson_recall.wrong_exercises": 1,
        "lesson_recall.first_answer_exercises": 4,
        "lesson_recall.sentences": 2,
    }
    exercises = [event.attributes or {} for event in generation.events]
    assert [event.name for event in generation.events] == ["LessonRecallExercise"] * 4
    assert sorted(str(e["word"]) for e in exercises) == sorted(WORDS)
    assert [e["used"] for e in exercises] == [True, False, True, False]
    assert all(e["topic"] == "government" for e in exercises)
    assert sum(bool(e["answered_wrong"]) for e in exercises) == 1
    assert all(e["first_answer"] for e in exercises)
    assert corrected.name == "lesson_recall.check"
    assert dict(corrected.attributes or {}) == {
        "lesson_recall.sentence_topics": ("government",),
        "lesson_recall.verdict": "wrong",
        "lesson_recall.mistakes": 0,
        "lesson_recall.corrected": True,
    }
    assert dict(uncorrected.attributes or {}) == {
        "lesson_recall.sentence_topics": ("government", "government"),
        "lesson_recall.verdict": "wrong",
        "lesson_recall.mistakes": 0,
        "lesson_recall.corrected": False,
    }
    assert dict(failure.attributes or {}) == {
        "lesson_recall.sentence_topics": ("government", "government"),
        "lesson_recall.failure": "model did not call the expected tool",
    }


@pytest.mark.parametrize(
    ("completion", "completed"),
    [
        ("Du erschrickst schon wieder.", True),
        ("Du erschreckst schon wieder.", False),
        ("Du erschrickst.", None),
        (None, None),
    ],
    ids=["shown", "changes a word", "adds no word", "none"],
)
async def test_the_check_records_whether_it_showed_the_completion(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
    completion: str | None,
    completed: bool | None,
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=True, explanation=None, correction=None, completion=completion
    )

    with patch("wiederholen.bot.commands.lesson_recall.default_tracer", tracer):
        await send.message("Du erschrickst")

    (span,) = exporter.get_finished_spans()
    assert (span.attributes or {}).get("lesson_recall.completed") == completed


async def test_the_check_records_the_mistakes_and_introduces_new_pairs(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
    introduce_pairs: IntroducePairs,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)
    await introduce_pairs([WARTEN])
    warten_entry = (await read_student_record(student_id))["word_schedule"]["warten"]
    check.return_value = TranslationCheck(
        is_correct=False,
        explanation=None,
        correction=None,
        mistakes=(
            Pair(word="warten", topic="government"),
            Pair(word="hoffen", topic="government"),
            Pair(word="Kino", topic="genus"),
        ),
    )

    with patch("wiederholen.bot.commands.lesson_recall.default_tracer", tracer):
        await send.message("Wir warten.")

    (span,) = exporter.get_finished_spans()
    assert (span.attributes or {})["lesson_recall.mistakes"] == 3
    assert [(event.name, dict(event.attributes or {})) for event in span.events] == [
        ("PracticeStreakExtended", {"days": 1}),
        (
            "LessonRecallMistake",
            {
                "in_course": True,
                "introduced": True,
                "introduces": False,
                "word": "warten",
                "topic": "government",
            },
        ),
        (
            "LessonRecallMistake",
            {
                "in_course": True,
                "introduced": False,
                "introduces": True,
                "word": "hoffen",
                "topic": "government",
            },
        ),
        (
            "LessonRecallMistake",
            {"in_course": False, "introduced": False, "introduces": False},
        ),
    ]
    schedule = (await read_student_record(student_id))["word_schedule"]
    assert schedule["warten"] == warten_entry
    today = datetime.now(UTC).date().isoformat()
    assert schedule["hoffen"]["government"] == {
        "introduced_at": today,
        "repetition_interval": 0,
        "due_date": today,
    }


async def test_a_correct_translation_introduces_the_pairs_of_its_mistakes(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=True,
        explanation=None,
        correction=None,
        mistakes=(Pair(word="hoffen", topic="government"),),
    )

    await send.message("Wir hoffen.")

    schedule = (await read_student_record(student_id))["word_schedule"]
    assert schedule["hoffen"]["government"]["due_date"] == (
        datetime.now(UTC).date().isoformat()
    )


async def test_a_mistake_doesnt_introduce_a_pair_of_a_deselected_topic(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    course = Course(
        [*COURSE.exercises, film],
        lesson_recall_guide=GUIDE,
        areas={"grammar": Area(title={"ru": "Грамматика", "en": "Grammar"})},
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "Глаголы", "en": "Verbs"},
                topics=frozenset({"government"}),
                area="grammar",
            ),
            "nouns": TopicGroup(
                title={"ru": "Существительные", "en": "Nouns"},
                topics=frozenset({"genus"}),
                area="grammar",
            ),
        },
    )
    await _start(send, state)
    await state.update_data(topic_groups=["verbs"])
    check.return_value = TranslationCheck(
        is_correct=False,
        explanation=None,
        correction=None,
        mistakes=(Pair(word="Film", topic="genus"),),
    )

    await send.message("Wir warten auf die Film.", course=course)

    schedule = (await read_student_record(student_id)).get("word_schedule", {})
    assert "Film" not in schedule


async def test_a_failure_to_record_the_mistakes_keeps_the_verdict(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
    student_record_book: StudentRecordBook,
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=True,
        explanation=None,
        correction=None,
        mistakes=(Pair(word="warten", topic="government"),),
    )

    with (
        patch("wiederholen.bot.commands.lesson_recall.default_tracer", tracer),
        patch.object(
            student_record_book, "check_out", side_effect=ConnectionError("down")
        ),
    ):
        requests = await send.message("Wir warten.")

    assert _sent(requests)[0].text == f"{RU.correct_mark} {RU.correct}"
    (span,) = exporter.get_finished_spans()
    assert (span.attributes or {})["lesson_recall.mistakes"] == 1
    assert [event.name for event in span.events] == ["exception"]


async def test_the_last_sentence_is_recorded_on_the_update_span(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await send.callback(DONT_KNOW)
    await send.callback(NEXT_SENTENCE)

    with patch(
        "wiederholen.bot.commands.lesson_recall.trace", spec=otel_trace
    ) as mock_trace:
        await send.callback(DONT_KNOW)

    set_attribute = mock_trace.get_current_span.return_value.set_attribute
    assert set_attribute.call_args_list[-1].args == ("lesson_recall.finished", True)


async def test_dont_know_is_recorded_on_the_update_span(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)

    with patch(
        "wiederholen.bot.commands.lesson_recall.trace", spec=otel_trace
    ) as mock_trace:
        await send.callback(DONT_KNOW)

    assert mock_trace.get_current_span.return_value.set_attribute.call_args_list == [
        call("lesson_recall.skipped", True),
        call("lesson_recall.sentence_topics", [WARTEN.topic]),
    ]


async def test_a_wrong_translation_waits_for_the_learner(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation="После warten нужен auf.", correction=None
    )

    requests = await send.message("Wir warten für.")

    [result] = _sent(requests)
    assert _buttons(result) == [(RU.btn_next_sentence, NEXT_SENTENCE)]
    assert await state.get_state() == LessonRecallState.reading.state


async def test_continue_after_a_wrong_translation_shows_the_next_sentence(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction=None
    )
    await send.message("Wir warten für.")

    requests = await send.callback(NEXT_SENTENCE)

    assert isinstance(requests[0], EditMessageReplyMarkup)
    assert requests[0].reply_markup is None
    assert _sent(requests)[-1].text == "2/2 ✍️ Переведите:\nВторая фраза."
    assert await state.get_state() == LessonRecallState.translating.state


async def test_a_message_while_reading_shows_the_next_sentence_unchecked(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction=None
    )
    await send.message("Wir warten für.")

    requests = await send.message("Ich hoffe.")

    check.assert_called_once()
    assert any(isinstance(r, EditMessageReplyMarkup) for r in requests)
    assert _sent(requests)[-1].text == "2/2 ✍️ Переведите:\nВторая фраза."
    assert await state.get_state() == LessonRecallState.translating.state


async def test_continue_on_an_inaccessible_message_does_nothing(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    feed_raw_update: FeedRawUpdate,
    telegram_user_id: int,
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction=None
    )
    await send.message("Wir warten für.")

    requests = await feed_raw_update(
        {
            "update_id": 5,
            "callback_query": {
                "id": "x",
                "from": {"id": telegram_user_id, "is_bot": False, "first_name": "T"},
                "chat_instance": "1",
                "data": NEXT_SENTENCE,
            },
        },
        course=COURSE,
    )

    assert _sent(requests) == []
    assert await state.get_state() == LessonRecallState.reading.state


async def test_an_old_continue_button_is_answered(send: Any, state: FSMContext) -> None:
    requests = await send.callback(NEXT_SENTENCE)

    assert any(isinstance(r, AnswerCallbackQuery) for r in requests)
    assert _sent(requests) == []


async def test_the_summary_counts_the_right_translations(
    send: Any, state: FSMContext, generate: AsyncMock, check: AsyncMock
) -> None:
    await _start(send, state)
    check.return_value = TranslationCheck(
        is_correct=False, explanation=None, correction=None
    )
    await send.message("Wir warten für.")
    await send.callback(NEXT_SENTENCE)
    check.return_value = TranslationCheck(
        is_correct=True, explanation="Отлично, hoffen auf.", correction=None
    )

    requests = await send.message("Ich hoffe auf.")

    result, summary = _sent(requests)
    assert result.text == f"{RU.correct_mark} Отлично, hoffen auf."
    assert summary.text == RU.practice_streak_text.format(days="1 день")


async def test_an_answered_sentence_adds_a_day_to_the_streak_with_practice(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)

    await send.message("Wir warten.")

    practice = (await read_student_record(student_id))["practice_streak"]
    assert (practice["days"], practice["practiced"]) == (1, True)


async def test_only_the_first_answered_sentence_opens_the_student_record(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    student_record_book: StudentRecordBook,
) -> None:
    await _start(send, state)

    with patch.object(
        student_record_book, "check_out", wraps=student_record_book.check_out
    ) as check_out:
        await send.message("Wir warten.")
        await send.callback(NEXT_SENTENCE)
        await send.message("Ich hoffe.")

    assert check_out.call_count == 1


async def test_a_finished_lesson_with_a_lesson_recall_marks_it_offered(
    send: Any,
    state: FSMContext,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _finish_lesson(send, state)

    practice = (await read_student_record(student_id))["practice_streak"]
    assert practice["lesson_recall_offered"] is True


async def test_a_finished_lesson_after_the_daily_limit_isnt_marked_offered(
    send: Any,
    state: FSMContext,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await state.update_data({STARTED_AT_KEY: [time.time()] * DAILY_LESSON_RECALLS})

    await _finish_lesson(send, state)

    practice = (await read_student_record(student_id))["practice_streak"]
    assert practice["lesson_recall_offered"] is False


async def test_an_answer_whose_check_failed_is_practice(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)
    check.side_effect = AIGenerationError("boom")

    await send.message("Wir warten.")

    practice = (await read_student_record(student_id))["practice_streak"]
    assert (practice["days"], practice["practiced"]) == (1, True)


async def test_an_answer_left_during_the_check_isnt_practice(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)

    async def move_on(*args, **kwargs) -> TranslationCheck:
        await state.set_state(None)
        raise AIGenerationError("boom")

    check.side_effect = move_on

    await send.message("Wir warten.")

    practice = (await read_student_record(student_id))["practice_streak"]
    assert (practice["days"], practice["practiced"]) == (0, False)


async def test_the_summary_of_a_lesson_recall_without_translations_has_no_streak_with_practice(
    send: Any, state: FSMContext, generate: AsyncMock
) -> None:
    await _start(send, state)
    await send.callback(DONT_KNOW)
    await send.callback(NEXT_SENTENCE)

    requests = await send.callback(DONT_KNOW)

    [reference] = _sent(requests)
    assert RU.practice_streak_text.split("{")[0] not in (reference.text or "")
    assert _buttons(reference) == [NEXT_LESSON]


async def test_a_failed_generation_is_marked(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    generate.side_effect = AIGenerationError("boom")

    await _start(send, state)

    practice = (await read_student_record(student_id))["practice_streak"]
    assert practice["lesson_recall_failed"] is True


async def test_a_lost_generation_is_marked(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    read_student_record: ReadStudentRecord,
    student_id: StudentID,
) -> None:
    await _finish_lesson(send, state)
    await state.set_state(LessonRecallState.generating)
    await state.update_data({_WAITING_SINCE_KEY: time.time() - 120})

    await send.message("Hallo?")

    practice = (await read_student_record(student_id))["practice_streak"]
    assert practice["lesson_recall_failed"] is True


async def test_a_failure_to_mark_a_failed_generation_keeps_the_message(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    student_record_book: StudentRecordBook,
) -> None:
    await _finish_lesson(send, state)
    generate.side_effect = AIGenerationError("boom")

    with patch.object(
        student_record_book, "check_out", side_effect=ConnectionError("down")
    ):
        requests = await send.callback(LESSON_RECALL)

    assert _sent(requests)[-1].text == RU.lesson_recall_generation_failed


async def _seed_a_practiced_day_of_the_streak(
    seed_student_record: SeedStudentRecord, student_id: StudentID
) -> None:
    # The previous day of the streak, 20 hours ago, had practice
    day_ago = (datetime.now(UTC) - timedelta(hours=20)).isoformat()
    await seed_student_record(
        student_id,
        {
            "last_lesson_finished_at": day_ago,
            "streak": {"days": 3, "counted_at": day_ago},
            "practice_streak": {
                "days": 2,
                "practiced": True,
                "lesson_recall_offered": True,
                "lesson_recall_failed": False,
            },
        },
    )


async def test_the_offer_says_that_practice_keeps_the_streak_with_practice(
    send: Any,
    state: FSMContext,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await _seed_a_practiced_day_of_the_streak(seed_student_record, student_id)

    requests = await _finish_lesson(send, state)

    summary = _summary(requests)
    assert summary.text == (
        RU.streak_text.format(days="4 дня")
        + "\n\n"
        + RU.lesson_recall_offer_keeps_streak
    )
    assert _buttons(summary) == PRACTICE


async def test_the_summary_without_a_lesson_recall_shows_the_streak_with_practice(
    send: Any,
    state: FSMContext,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await _seed_a_practiced_day_of_the_streak(seed_student_record, student_id)
    await _use_up_the_daily_limit(state)

    requests = await _finish_lesson(send, state)

    assert _summary(requests).text == (
        RU.streak_text.format(days="4 дня")
        + "\n"
        + RU.practice_streak_text.format(days="2 дня")
        + "\n"
        + RU.lesson_recall_limit_text.format(wait="23 ч")
    )


async def test_an_answer_after_the_streak_broke_shows_no_streak_with_practice(
    send: Any,
    state: FSMContext,
    generate: AsyncMock,
    check: AsyncMock,
    read_student_record: ReadStudentRecord,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await _start(send, state)
    student_record = await read_student_record(student_id)
    student_record["last_lesson_finished_at"] = (
        datetime.now(UTC) - timedelta(hours=37)
    ).isoformat()
    await seed_student_record(student_id, student_record)
    await send.message("Wir warten.")
    await send.callback(NEXT_SENTENCE)

    requests = await send.message("Ich hoffe.")

    [result] = _sent(requests)
    assert result.text == f"{RU.correct_mark} {RU.correct}"
    assert _buttons(result) == [NEXT_LESSON]
    assert (await read_student_record(student_id))["practice_streak"]["days"] == 0
