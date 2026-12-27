import re
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.methods import SendMessage, SendPhoto
from aiogram.types import (
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from tests.plugins.aiogram import FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import SeedStudentRecord
from wiederholen.bot.commands import wiederholen as wiederholen_command
from wiederholen.bot.commands.wiederholen import STUDY_MORE, UserState
from wiederholen.bot.l10n import RU, format_count
from wiederholen.school import Course, CueStore, Exercise, Language, StudentID, Tutor


async def test_sends_exercise_question(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert exercise.question in requests[0].text


async def test_emphasizes_the_task_material_of_the_question(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(question="Wenn ich (haben) Zeit & Lust, (kommen) ich.")
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert (
        "Wenn ich (<b>haben</b>) Zeit &amp; Lust, (<b>kommen</b>) ich."
        in requests[0].text
    )


async def test_shows_the_task_material_plain_when_emphasis_is_off(
    feed_message: FeedMessage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wiederholen_command, "EMPHASIZE_TASK_MATERIAL", False)
    exercise = make_exercise(question="Er kommt mit dem (frisch) Brot.")
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert exercise.question in requests[0].text


async def test_sets_answering_state(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert await state.get_state() == UserState.answering


async def test_saves_shown_exercise(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    data = await state.get_data()
    assert data["shown_exercise"] == exercise.to_dict()


async def test_reply_keyboard_contains_all_options(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert isinstance(requests[0].reply_markup, ReplyKeyboardMarkup)
    buttons = [btn.text for row in requests[0].reply_markup.keyboard for btn in row]
    assert sorted(buttons) == sorted([*exercise.distractors, *exercise.answer])


async def test_reply_keyboard_contains_every_answer_without_the_setting(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(answer=["auf", "an"], distractors=["für", "um"])
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert isinstance(requests[0].reply_markup, ReplyKeyboardMarkup)
    buttons = [btn.text for row in requests[0].reply_markup.keyboard for btn in row]
    assert sorted(buttons) == sorted(["auf", "an", "für", "um"])


async def test_reply_keyboard_contains_only_the_primary_answer_with_the_setting(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(answer=["auf", "an"], distractors=["für", "um"])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    requests = await feed_message("/wiederholen", course=course)

    assert isinstance(requests[0].reply_markup, ReplyKeyboardMarkup)
    buttons = [btn.text for row in requests[0].reply_markup.keyboard for btn in row]
    assert sorted(buttons) == sorted(["auf", "für", "um"])


async def test_reply_keyboard_remove_for_input_exercise(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[])
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert isinstance(requests[0].reply_markup, ReplyKeyboardRemove)


async def test_omits_word_bank_parenthetical_when_absent(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "(" not in requests[0].text


async def test_shows_shuffled_word_bank_in_parentheses(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="nebensatzkonjunktion_wortstellung",
        answer="sie wohnt in Hamburg",
        distractors=[],
        word_bank=["sie", "wohnt", "in Hamburg"],
    )
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    text = requests[0].text
    assert exercise.question in text
    match = re.search(r"\((.+)\)", text)
    assert match is not None
    assert exercise.word_bank is not None
    assert sorted(match.group(1).split(" / ")) == sorted(exercise.word_bank)


async def test_word_bank_with_distractors_comes_as_options_without_chunks(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="nebensatzkonjunktion_wortstellung",
        answer="ich krank bin",
        distractors=["ich bin krank", "bin ich krank"],
        word_bank=["ich", "krank", "bin"],
    )
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "(" not in requests[0].text
    assert isinstance(requests[0].reply_markup, ReplyKeyboardMarkup)
    buttons = [btn.text for row in requests[0].reply_markup.keyboard for btn in row]
    assert sorted(buttons) == sorted(
        ["ich krank bin", "ich bin krank", "bin ich krank"]
    )


async def test_omits_description_block_when_absent(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "💭" not in requests[0].text


async def test_shows_description_in_ru_by_default(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning",
        distractors=[],
        description={
            "ru": "Поезд едет через туннель.",
            "en": "The train goes through the tunnel.",
        },
    )
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "💭 Поезд едет через туннель." in requests[0].text


async def test_shows_description_in_current_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    exercise = make_exercise(
        topic="preposition_meaning",
        distractors=[],
        description={
            "ru": "Поезд едет через туннель.",
            "en": "The train goes through the tunnel.",
        },
    )
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "💭 The train goes through the tunnel." in requests[0].text


async def test_omits_topic_instruction_when_topic_has_none(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "ℹ️" not in requests[0].text


async def test_shows_topic_instruction_in_current_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    exercise = make_exercise(topic="konjunktion_wortstellung", distractors=[])
    topic_instructions: dict[str, dict[Language, str]] = {
        "konjunktion_wortstellung": {
            "ru": "Заполни пропуски в правильном порядке.",
            "en": "Fill in the blank with the words in the correct order.",
        },
    }
    requests = await feed_message(
        "/wiederholen",
        course=Course([exercise], topic_instructions=topic_instructions),
    )

    assert len(requests) == 1
    assert (
        "ℹ️ Fill in the blank with the words in the correct order." in requests[0].text
    )


async def test_shows_both_description_and_topic_instruction_independently(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning",
        distractors=[],
        description={"ru": "Поезд едет через туннель.", "en": "..."},
    )
    topic_instructions: dict[str, dict[Language, str]] = {
        "preposition_meaning": {"ru": "Напишите пропущенное слово.", "en": "..."},
    }
    requests = await feed_message(
        "/wiederholen",
        course=Course([exercise], topic_instructions=topic_instructions),
    )

    assert len(requests) == 1
    assert "💭 Поезд едет через туннель." in requests[0].text
    assert "ℹ️ Напишите пропущенное слово." in requests[0].text


async def test_avoids_repeating_previously_shown_question(
    state: FSMContext,
    feed_message: FeedMessage,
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
    await seed_student_record(student_id, {"last_exercise": {"question": mit.question}})

    requests = await feed_message("/wiederholen", course=Course([mit, ueber]))

    assert len(requests) == 1
    assert ueber.question in requests[0].text


async def test_omits_grammar_class_hint_when_absent(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    assert "🔍" not in requests[0].text


async def test_shows_grammar_class_hint_when_a_qualifying_candidate_exists(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    exercise = make_exercise(
        word="singen", topic="praeteritum", grammar_classes=["i-a-u"]
    )
    candidate = make_exercise(
        word="finden", topic="praeteritum", grammar_classes=["i-a-u"]
    )
    today = datetime.now(UTC).date()
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                # Due far in the future and already has an entry, so it's
                # never selectable as the exercise itself — only readable as
                # a hint candidate via get_repetition_interval().
                "finden": {
                    "praeteritum": {
                        "repetition_interval": 5,
                        "due_date": (today + timedelta(days=30)).isoformat(),
                    }
                }
            }
        },
    )

    requests = await feed_message("/wiederholen", course=Course([exercise, candidate]))

    assert len(requests) == 1
    assert requests[0].parse_mode == "HTML"
    hint_text = RU.grammar_class_hint.format(word="finden")
    assert f"<tg-spoiler>{hint_text}</tg-spoiler>" in requests[0].text


async def test_shows_nothing_due_message_once_daily_new_word_cap_is_reached(
    state: FSMContext,
    feed_message: FeedMessage,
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

    requests = await feed_message(
        "/wiederholen", course=Course([exercise, *capped_exercises])
    )

    assert len(requests) == 1
    assert requests[0].text == RU.daily_limit_text
    assert await state.get_state() is None
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        btn.callback_data
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert STUDY_MORE in buttons


async def test_attaches_image_when_the_store_finds_one(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning", description={"ru": "x", "en": "y"}
    )
    course = Course(
        [exercise], cue_generatable_topics=frozenset({"preposition_meaning"})
    )
    cue_store = AsyncMock(spec=CueStore)
    cue_store.get_cue_url.return_value = "https://images.example.com/abc.png"

    requests = await feed_message("/wiederholen", course=course, cue_store=cue_store)

    photos = [r for r in requests if isinstance(r, SendPhoto)]
    assert len(photos) == 1
    assert photos[0].photo == "https://images.example.com/abc.png"
    assert photos[0].caption is not None
    assert exercise.question in photos[0].caption
    assert not any(isinstance(r, SendMessage) for r in requests)


async def test_falls_back_to_text_when_the_store_has_no_image(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning", description={"ru": "x", "en": "y"}
    )
    course = Course(
        [exercise], cue_generatable_topics=frozenset({"preposition_meaning"})
    )
    cue_store = AsyncMock(spec=CueStore)
    cue_store.get_cue_url.return_value = None

    requests = await feed_message("/wiederholen", course=course, cue_store=cue_store)

    assert not any(isinstance(r, SendPhoto) for r in requests)
    assert any(isinstance(r, SendMessage) for r in requests)


async def test_falls_back_to_text_when_the_lookup_raises(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning", description={"ru": "x", "en": "y"}
    )
    course = Course(
        [exercise], cue_generatable_topics=frozenset({"preposition_meaning"})
    )
    cue_store = AsyncMock(spec=CueStore)
    cue_store.get_cue_url.side_effect = RuntimeError("boom")

    requests = await feed_message("/wiederholen", course=course, cue_store=cue_store)

    assert not any(isinstance(r, SendPhoto) for r in requests)
    assert any(isinstance(r, SendMessage) for r in requests)


async def test_ignores_the_cue_store_when_the_cue_is_turned_off(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(
        topic="preposition_meaning", description={"ru": "x", "en": "y"}, cue=False
    )
    course = Course(
        [exercise], cue_generatable_topics=frozenset({"preposition_meaning"})
    )
    cue_store = AsyncMock(spec=CueStore)
    cue_store.get_cue_url.return_value = "https://images.example.com/abc.png"

    requests = await feed_message("/wiederholen", course=course, cue_store=cue_store)

    assert not any(isinstance(r, SendPhoto) for r in requests)
    cue_store.get_cue_url.assert_not_called()


async def test_ignores_the_cue_store_for_a_non_eligible_topic(
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise()
    cue_store = AsyncMock(spec=CueStore)
    cue_store.get_cue_url.return_value = "https://images.example.com/abc.png"

    requests = await feed_message(
        "/wiederholen", course=Course([exercise]), cue_store=cue_store
    )

    assert not any(isinstance(r, SendPhoto) for r in requests)
    cue_store.get_cue_url.assert_not_called()


async def test_shows_the_streak_when_the_day_is_done(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    exercise = make_exercise(word="warten")
    now = datetime.now(UTC)
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 4,
                        "due_date": (now.date() + timedelta(days=4)).isoformat(),
                        "introduced_at": (now.date() - timedelta(days=4)).isoformat(),
                    },
                },
            },
            "last_exercise": {
                "question": exercise.question,
                "answered_at": (now - timedelta(minutes=5)).isoformat(),
                "is_recall_optional": False,
            },
            "streak": {
                "days": 5,
                "counted_at": (now - timedelta(minutes=5)).isoformat(),
            },
        },
    )

    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert len(requests) == 1
    streak_line = RU.streak_text.format(days=format_count(5, "days", "ru"))
    assert requests[0].text == f"{RU.nothing_due_text}\n\n{streak_line}"


async def test_without_new_words_the_day_done_message_has_no_button(
    state: FSMContext,
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    exercise = make_exercise(word="warten")
    today = datetime.now(UTC).date()
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 1,
                        "due_date": (today + timedelta(days=30)).isoformat(),
                        "introduced_at": today.isoformat(),
                    },
                },
            },
        },
    )
    await state.update_data(last_buttoned_message_id=1)

    requests = await feed_message("/wiederholen", course=Course([exercise]))

    assert requests[-1].text == RU.nothing_due_text
    assert requests[-1].reply_markup is None
    assert (await state.get_data())["last_buttoned_message_id"] is None


async def test_shows_the_same_exercise_again_while_waiting_for_an_answer(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    course = Course([make_exercise(word="warten"), make_exercise(word="hoffen")])
    first = await feed_message("/wiederholen", course=course)
    data_after_first = await state.get_data()

    again = await feed_message("/wiederholen", course=course)

    assert len(again) == 1
    assert again[0].text == first[0].text
    assert isinstance(again[0].reply_markup, ReplyKeyboardMarkup)
    assert await state.get_data() == data_after_first
    assert await state.get_state() == UserState.answering


async def test_shows_the_same_grammar_class_hint_again(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    exercise = make_exercise(
        word="singen", topic="praeteritum", grammar_classes=["i-a-u"]
    )
    candidate = make_exercise(
        word="finden", topic="praeteritum", grammar_classes=["i-a-u"]
    )
    today = datetime.now(UTC).date()
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "finden": {
                    "praeteritum": {
                        "repetition_interval": 5,
                        "due_date": (today + timedelta(days=30)).isoformat(),
                    }
                }
            }
        },
    )
    course = Course([exercise, candidate])
    await feed_message("/wiederholen", course=course)

    again = await feed_message("/wiederholen", course=course)

    hint_text = RU.grammar_class_hint.format(word="finden")
    assert f"<tg-spoiler>{hint_text}</tg-spoiler>" in again[0].text


async def test_shows_the_next_exercise_after_the_answer(
    feed_message: FeedMessage,
) -> None:
    course = Course(
        [
            make_exercise(word="warten", answer="auf"),
            make_exercise(word="hoffen", answer="auf"),
        ]
    )
    first = await feed_message("/wiederholen", course=course)
    await feed_message("auf", course=course)

    requests = await feed_message("/wiederholen", course=course)

    assert requests[-1].text != first[0].text
