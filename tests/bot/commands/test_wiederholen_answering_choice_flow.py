from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.fsm.context import FSMContext
from aiogram.methods import DeleteMessage, SendMessage
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
from opentelemetry import trace as otel_trace

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import (
    IntroducePairs,
    ReadStudentRecord,
    SeedStudentRecord,
)
from wiederholen.bot.commands.wiederholen import (
    NEXT_EXERCISE,
    RECALL,
    STUDY_MORE,
    UserState,
)
from wiederholen.bot.l10n import RU
from wiederholen.school import Course, Exercise, StudentID, Tutor

_DELETION = DeleteMessage(chat_id=1, message_id=1)


class TestHandleAnswer:
    async def test_correct_answer_shows_success_text(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise()
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(exercise.answer[0], course=Course([exercise]))

        assert requests[-1].text == f"{RU.correct_mark} {exercise.explanation['ru']}"

    async def test_a_short_message_removes_the_options_and_is_deleted(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise()
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(exercise.answer[0], course=Course([exercise]))

        removal, deletion, result = requests
        assert isinstance(removal, SendMessage)
        assert isinstance(removal.reply_markup, ReplyKeyboardRemove)
        assert removal.disable_notification is True
        assert isinstance(deletion, DeleteMessage)
        assert deletion.message_id == 1000
        assert isinstance(result.reply_markup, InlineKeyboardMarkup)

    @pytest.mark.parametrize(
        "error",
        [
            TelegramBadRequest(method=_DELETION, message="message to delete not found"),
            TelegramRetryAfter(
                method=_DELETION, message="Too Many Requests", retry_after=3
            ),
            TelegramNetworkError(method=_DELETION, message="timeout"),
        ],
    )
    async def test_a_failed_deletion_still_shows_the_result(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
        bot: Bot,
        error: TelegramAPIError,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        exercise = make_exercise()
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        with patch.object(bot, "delete_message", AsyncMock(side_effect=error)):
            requests = await feed_message(exercise.answer[0], course=Course([exercise]))

        assert requests[-1].text.startswith(RU.correct_mark)
        assert isinstance(requests[-1].reply_markup, InlineKeyboardMarkup)
        assert "Failed to delete the keyboard removal message" in caplog.text

    async def test_wrong_answer_shows_correct_answer(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise()
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(
            exercise.distractors[0], course=Course([exercise])
        )

        assert exercise.answer[0] in requests[-1].text
        assert requests[-1].text.endswith(f"\n\n{exercise.explanation['ru']}")

    async def test_wrong_option_underlines_where_it_differs(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
        introduce_pairs: IntroducePairs,
    ) -> None:
        exercise = make_exercise(
            answer="an den", distractors=["an dem", "auf den", "auf dem"]
        )
        await introduce_pairs([exercise])
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message("an dem", course=Course([exercise]))

        assert requests[-1].text.startswith("❌ Правильный ответ: an de<u>n</u>\n\n")
        assert requests[-1].parse_mode == "HTML"

    async def test_typed_answer_that_is_not_an_option_is_correct_with_the_setting(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise(answer=["auf", "an"], distractors=["für", "um"])
        course = Course(
            [exercise], primary_answer_only_topics=frozenset({exercise.topic})
        )
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message("an", course=course)

        assert requests[-1].text.startswith(RU.correct_mark)

    @pytest.mark.parametrize(
        ("distractors", "answer", "answer_input"),
        [
            (["für", "an", "um"], "auf", "option"),
            (["für", "an", "um"], "an", "option"),
            (["für", "an", "um"], "zu", "typed_over_options"),
            ([], "auf", "typed"),
        ],
    )
    async def test_the_way_of_answering_is_recorded_on_the_update_span(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
        distractors: list[str],
        answer: str,
        answer_input: str,
    ) -> None:
        exercise = make_exercise(distractors=distractors)
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        with patch(
            "wiederholen.bot.commands.wiederholen.trace", spec=otel_trace
        ) as mock_trace:
            await feed_message(answer, course=Course([exercise]))

        set_attribute = mock_trace.get_current_span.return_value.set_attribute
        set_attribute.assert_any_call("exercise.answer_input", answer_input)


class TestNextExerciseButton:
    async def test_appears_after_correct_answer(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise()
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(exercise.answer[0], course=Course([exercise]))

        assert isinstance(requests[-1].reply_markup, InlineKeyboardMarkup)
        buttons = [
            btn.callback_data
            for row in requests[-1].reply_markup.inline_keyboard
            for btn in row
        ]
        assert NEXT_EXERCISE in buttons

    async def test_appears_after_wrong_answer_without_recall(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise(recalls=False)
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(
            exercise.distractors[0], course=Course([exercise])
        )

        assert isinstance(requests[-1].reply_markup, InlineKeyboardMarkup)
        buttons = [
            btn.callback_data
            for row in requests[-1].reply_markup.inline_keyboard
            for btn in row
        ]
        assert NEXT_EXERCISE in buttons

    async def test_not_shown_after_wrong_answer_with_recall(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise(recalls=True)
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(
            exercise.distractors[0], course=Course([exercise])
        )

        assert not isinstance(requests[0].reply_markup, InlineKeyboardMarkup)

    async def test_appears_after_recall(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise(
            recalls=[{"answer": ["Ich warte auf den Bus."]}],
        )
        await state.set_state(UserState.recalling)
        await state.update_data(
            shown_exercise=exercise.to_dict(),
            shown_recall=exercise.recalls[0].to_dict(),
            language="ru",
        )

        requests = await feed_message(
            "Ich warte auf den Bus.", course=Course([exercise])
        )

        assert len(requests) == 1
        assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
        buttons = [
            btn.callback_data
            for row in requests[0].reply_markup.inline_keyboard
            for btn in row
        ]
        assert NEXT_EXERCISE in buttons

    async def test_practice_button_appears_after_correct_answer_with_recall(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
    ) -> None:
        exercise = make_exercise(recalls=True)
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        requests = await feed_message(exercise.answer[0], course=Course([exercise]))

        assert isinstance(requests[-1].reply_markup, InlineKeyboardMarkup)
        buttons = [
            btn.callback_data
            for row in requests[-1].reply_markup.inline_keyboard
            for btn in row
        ]
        assert buttons == [RECALL, NEXT_EXERCISE]

    async def test_clicking_practice_starts_recall(
        self,
        state: FSMContext,
        feed_message: FeedMessage,
        feed_callback_query: FeedCallbackQuery,
    ) -> None:
        exercise = make_exercise(recalls=True)
        await state.set_state(UserState.answering)
        await state.update_data(shown_exercise=exercise.to_dict())

        await feed_message(exercise.answer[0], course=Course([exercise]))
        requests = await feed_callback_query(RECALL, course=Course([exercise]))
        recall_message = requests[1]

        assert exercise.recalls
        assert exercise.recalls[0].question in recall_message.text
        assert await state.get_state() == UserState.recalling

    async def test_clicking_shows_new_exercise(
        self,
        state: FSMContext,
        feed_callback_query: FeedCallbackQuery,
    ) -> None:
        exercise = make_exercise()
        await state.update_data(language="ru")

        requests = await feed_callback_query(NEXT_EXERCISE, course=Course([exercise]))

        send_message = next(
            r for r in requests if hasattr(r, "text") and exercise.question in r.text
        )
        assert isinstance(send_message.reply_markup, ReplyKeyboardMarkup)
        assert await state.get_state() == UserState.answering

    async def test_avoids_repeating_previously_shown_question(
        self,
        state: FSMContext,
        feed_callback_query: FeedCallbackQuery,
        seed_student_record: SeedStudentRecord,
        student_id: StudentID,
    ) -> None:
        mit = Exercise(
            word="sprechen",
            topic="government",
            question="Ich spreche ___ meiner Mutter.",
            answer=["mit"],
            distractors=["über", "an", "für"],
            explanation={"ru": "x", "en": "y"},
        )
        ueber = Exercise(
            word="sprechen",
            topic="government",
            question="Wir sprechen ___ das Problem.",
            answer=["über"],
            distractors=["mit", "an", "für"],
            explanation={"ru": "x", "en": "y"},
        )
        await state.update_data(language="ru")
        await seed_student_record(
            student_id,
            {"last_exercise": {"question": mit.question}},
        )

        requests = await feed_callback_query(NEXT_EXERCISE, course=Course([mit, ueber]))

        send_message = next(
            r for r in requests if hasattr(r, "text") and ueber.question in r.text
        )
        assert ueber.question in send_message.text

    async def test_clicking_shows_nothing_due_message_once_cap_is_reached(
        self,
        state: FSMContext,
        feed_callback_query: FeedCallbackQuery,
        seed_student_record: SeedStudentRecord,
        student_id: StudentID,
    ) -> None:
        exercise = make_exercise(word="warten")
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        word_schedule = {
            f"introduced{i}": {
                "government": {
                    "repetition_interval": 1,
                    "due_date": (today + timedelta(days=30)).isoformat(),
                    "introduced_at": today.isoformat(),
                },
            }
            for i in range(Tutor.NEW_WORDS_PER_DAY)
        }
        await state.update_data(language="ru")
        await seed_student_record(
            student_id,
            {
                "word_schedule": word_schedule,
                "today_answers": {
                    "date": today.isoformat(),
                    "answered": Tutor.DAILY_ANSWERS_TARGET,
                    "correct": 0,
                },
            },
        )

        requests = await feed_callback_query(
            NEXT_EXERCISE, course=Course([exercise, *capped_exercises])
        )

        send_message = next(r for r in requests if hasattr(r, "text"))
        assert send_message.text == RU.daily_limit_text
        assert isinstance(send_message.reply_markup, InlineKeyboardMarkup)
        buttons = [
            btn.callback_data
            for row in send_message.reply_markup.inline_keyboard
            for btn in row
        ]
        assert STUDY_MORE in buttons
        assert await state.get_state() is None


class TestStudyMoreButton:
    async def test_clicking_grants_extra_words_and_shows_an_exercise(
        self,
        state: FSMContext,
        feed_callback_query: FeedCallbackQuery,
        seed_student_record: SeedStudentRecord,
        student_id: StudentID,
    ) -> None:
        exercise = make_exercise(word="warten")
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        word_schedule = {
            f"introduced{i}": {
                "government": {
                    "repetition_interval": 1,
                    "due_date": (today + timedelta(days=30)).isoformat(),
                    "introduced_at": today.isoformat(),
                },
            }
            for i in range(Tutor.NEW_WORDS_PER_DAY)
        }
        await state.update_data(language="ru")
        await seed_student_record(
            student_id,
            {
                "word_schedule": word_schedule,
                "today_answers": {
                    "date": today.isoformat(),
                    "answered": Tutor.DAILY_ANSWERS_TARGET,
                    "correct": 0,
                },
            },
        )

        requests = await feed_callback_query(
            STUDY_MORE,
            course=Course([exercise, *capped_exercises]),
        )

        send_message = next(
            r for r in requests if hasattr(r, "text") and exercise.question in r.text
        )
        assert exercise.question in send_message.text
        assert await state.get_state() == UserState.answering

    async def test_clicking_persists_the_grant_in_the_student_record(
        self,
        state: FSMContext,
        feed_callback_query: FeedCallbackQuery,
        seed_student_record: SeedStudentRecord,
        read_student_record: ReadStudentRecord,
        student_id: StudentID,
    ) -> None:
        exercise = make_exercise(word="warten")
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        word_schedule = {
            f"introduced{i}": {
                "government": {
                    "repetition_interval": 1,
                    "due_date": (today + timedelta(days=30)).isoformat(),
                    "introduced_at": today.isoformat(),
                },
            }
            for i in range(Tutor.NEW_WORDS_PER_DAY)
        }
        await state.update_data(language="ru")
        await seed_student_record(
            student_id,
            {
                "word_schedule": word_schedule,
                "today_answers": {
                    "date": today.isoformat(),
                    "answered": Tutor.DAILY_ANSWERS_TARGET,
                    "correct": 0,
                },
            },
        )

        await feed_callback_query(
            STUDY_MORE,
            course=Course([exercise, *capped_exercises]),
        )

        student_record = await read_student_record(student_id)
        assert student_record["new_words_granted_until"] == {
            "date": today.isoformat(),
            "count": Tutor.NEW_WORDS_PER_DAY + Tutor.NEW_WORD_BUDGET_GRANT,
        }
