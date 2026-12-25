import asyncio
from datetime import UTC, datetime, timedelta
from itertools import count
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.methods import EditMessageReplyMarkup, SendMessage, TelegramMethod
from aiogram.types import Chat, Message
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer

from tests.conftest import TmpYamlFile
from tests.plugins.aiogram import FeedCallbackQuery
from tests.plugins.curriculum import ExerciseData, make_exercise, make_exercise_data
from tests.plugins.student_record_book import ReadStudentRecord, SeedStudentRecord
from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import RU, format_count
from wiederholen.bot.reminder import POLL_INTERVAL_SECONDS, main, run, tick
from wiederholen.bot.reminder_settings import SNOOZE_REMINDER
from wiederholen.school import (
    Course,
    Language,
    StudentID,
    StudentIdentityStore,
    StudentRecordBook,
)
from wiederholen.school.curriculum import Area, TopicGroup


def _stale_answer() -> str:
    return (datetime.now(UTC) - timedelta(hours=25)).isoformat()


def _make_request_mock() -> AsyncMock:
    # A realistic SendMessage response, mirroring tests/plugins/aiogram.py's
    # own feed_raw_update fixture (see its comment): the reminder now reads
    # the sent message's own message_id back (to track it via
    # remember_buttoned_message()), so the bare `True` every other method
    # still gets here isn't enough for SendMessage specifically. tick() has
    # no incoming update to feed the way feed_raw_update does, so this
    # builds an equivalent mock directly rather than reusing that fixture.
    message_ids = count(1000)

    def make_fake_response(method: TelegramMethod) -> object:
        if isinstance(method, SendMessage):
            assert isinstance(method.chat_id, int)
            return Message(
                message_id=next(message_ids),
                date=datetime.now(tz=UTC),
                chat=Chat(id=method.chat_id, type="private"),
            )
        return True

    return AsyncMock(
        side_effect=lambda bot, method, timeout=None: make_fake_response(method)
    )


async def test_tick_sends_reminder_and_records_it(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    sent = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert len(sent) == 1
    assert sent[0].chat_id == 1
    assert "last_reminded_at" in await read_student_record(student_id)


async def test_tick_sends_reminder_with_study_and_snooze_buttons(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    sent = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert len(sent) == 1
    assert sent[0].reply_markup is not None
    [[study, snooze]] = sent[0].reply_markup.inline_keyboard
    assert (study.text, study.callback_data, study.style) == (
        RU.btn_start,
        NEXT_EXERCISE,
        RECOMMENDED,
    )
    assert (snooze.text, snooze.callback_data, snooze.style) == (
        RU.btn_snooze,
        SNOOZE_REMINDER,
        None,
    )


async def test_tick_clears_a_stale_button_before_reminding(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(last_buttoned_message_id=77)

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    edits = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], EditMessageReplyMarkup)
    ]
    assert len(edits) == 1
    assert edits[0].message_id == 77
    assert edits[0].reply_markup is None


async def test_tick_remembers_the_reminder_message_as_the_new_buttoned_message(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    data = await state.get_data()
    assert data["last_buttoned_message_id"] is not None


async def test_tick_skips_chat_with_nothing_due(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise(word="warten")
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 30,
                        "due_date": (
                            datetime.now(UTC).date() + timedelta(days=20)
                        ).isoformat(),
                    },
                },
            },
            "last_exercise": {"answered_at": _stale_answer()},
        },
    )

    mock_request = AsyncMock(return_value=True)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    assert mock_request.call_args_list == []


async def test_tick_skips_chat_whose_material_is_only_in_unselected_groups(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise(topic="partizip_ii")
    course = Course(
        [exercise],
        areas={"grammar": Area(title={"ru": "Грамматика", "en": "Grammar"})},
        topic_groups={
            "verb_forms": TopicGroup(
                title={"ru": "Формы глаголов", "en": "Verb forms"},
                topics=frozenset({"partizip_ii"}),
                area="grammar",
            ),
            "cases": TopicGroup(
                title={"ru": "Падежи", "en": "Cases"},
                topics=frozenset({"verb_case"}),
                area="grammar",
            ),
        },
    )
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(topic_groups=["cases"])

    mock_request = AsyncMock(return_value=True)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot, redis_storage, student_record_book, student_identity_store, course
        )

    assert mock_request.call_args_list == []


async def test_tick_skips_chat_whose_material_is_only_in_an_opt_in_area(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise(topic="art_meaning")
    title: dict[Language, str] = {"ru": "Тема", "en": "Topic"}
    course = Course(
        [exercise],
        areas={
            "grammar": Area(title=title),
            "vocabulary": Area(title=title, opt_in=True),
        },
        topic_groups={
            "cases": TopicGroup(title, frozenset({"verb_case"}), area="grammar"),
            "art": TopicGroup(title, frozenset({"art_meaning"}), area="vocabulary"),
        },
    )
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(language="ru")

    mock_request = AsyncMock(return_value=True)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot, redis_storage, student_record_book, student_identity_store, course
        )

    assert mock_request.call_args_list == []


async def test_tick_skips_chat_that_turned_reminders_off(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(remind_after_hours=0)

    mock_request = AsyncMock(return_value=True)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    assert mock_request.call_args_list == []


async def test_tick_skips_chat_known_to_have_blocked_the_bot(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(bot_blocked=True)

    mock_request = AsyncMock(return_value=True)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    assert mock_request.call_args_list == []


async def test_tick_honors_a_shorter_chosen_interval(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    answered_at = (datetime.now(UTC) - timedelta(hours=5)).isoformat()
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": answered_at}}
    )
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(remind_after_hours=4)

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    sent = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert len(sent) == 1


async def test_tick_does_not_crash_when_chat_blocked_the_bot(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
    read_student_record: ReadStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )

    async def make_request_side_effect(bot, method, timeout=None):
        if isinstance(method, SendMessage):
            raise TelegramForbiddenError(
                method=method, message="bot was blocked by the user"
            )
        return True

    mock_request = AsyncMock(side_effect=make_request_side_effect)
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    assert "last_reminded_at" not in await read_student_record(student_id)
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    assert (await state.get_data())["bot_blocked"] is True


async def test_tick_continues_after_one_chat_fails(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    exercise = make_exercise()
    bot = Bot(token=telegram_bot_token)
    student_id_1 = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id_1, {"last_exercise": {"answered_at": _stale_answer()}}
    )
    # malformed data for chat 2 raises while parsing, must not affect chat 1
    student_id_2 = await student_identity_store.resolve_or_create_student_id(
        "telegram", "2"
    )
    await seed_student_record(
        student_id_2,
        {"last_exercise": {"answered_at": "not-a-valid-datetime"}},
    )

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([exercise]),
        )

    sent_chat_ids = {
        call.args[1].chat_id
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    }
    assert sent_chat_ids == {1}


async def test_run_ticks_then_sleeps_between_iterations(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    bot = Bot(token=telegram_bot_token)
    course = Course([make_exercise()])
    sleep_calls: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)
        raise asyncio.CancelledError

    with (
        patch.object(bot.session, "make_request", AsyncMock(return_value=True)),
        patch("wiederholen.bot.reminder.asyncio.sleep", fake_sleep),
        pytest.raises(asyncio.CancelledError),
    ):
        await run(
            bot, redis_storage, student_record_book, student_identity_store, course
        )

    assert sleep_calls == [POLL_INTERVAL_SECONDS]


async def test_main_calls_run_with_constructed_dependencies(
    monkeypatch, telegram_bot_token: str, tmp_yaml_file: TmpYamlFile
) -> None:
    exercise_data: ExerciseData = make_exercise_data(word="sprechen")
    monkeypatch.setenv("BOT_TOKEN", telegram_bot_token)
    monkeypatch.setenv("BOT_FSM_STORAGE_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("STUDENT_RECORD_STORAGE_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("STUDENT_IDENTITY_STORAGE_URL", "redis://localhost:6379/0")
    with tmp_yaml_file([exercise_data], filename="exercises/government.yaml") as path:
        monkeypatch.setenv("COURSE_PATH", str(path.parents[1]))
        mock_run = AsyncMock()
        with patch("wiederholen.bot.reminder.run", mock_run):
            await main()

    mock_run.assert_called_once()
    args, _kwargs = mock_run.call_args
    (
        bot_arg,
        fsm_storage_arg,
        student_record_book_arg,
        student_identity_store_arg,
        course_arg,
    ) = args
    assert isinstance(bot_arg, Bot)
    assert bot_arg.token == telegram_bot_token
    assert isinstance(fsm_storage_arg, RedisStorage)
    assert isinstance(student_record_book_arg, StudentRecordBook)
    assert isinstance(student_identity_store_arg, StudentIdentityStore)
    assert isinstance(course_arg, Course)


async def _send_reminder(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> SendMessage:
    bot = Bot(token=telegram_bot_token)
    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )
    sent = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert len(sent) == 1
    return sent[0]


async def test_tick_reminds_without_a_streak_line_when_the_streak_is_broken(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    now = datetime.now(UTC)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": (now - timedelta(hours=40)).isoformat()},
            "streak": {
                "days": 5,
                "counted_at": (now - timedelta(hours=40)).isoformat(),
            },
        },
    )

    sent = await _send_reminder(
        telegram_bot_token, redis_storage, student_record_book, student_identity_store
    )

    assert sent.text == RU.reminder_text


async def test_tick_reminds_when_the_streak_ends(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    now = datetime.now(UTC)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": (now - timedelta(hours=25)).isoformat()},
            "streak": {
                "days": 3,
                "counted_at": (now - timedelta(hours=25)).isoformat(),
            },
        },
    )

    sent = await _send_reminder(
        telegram_bot_token, redis_storage, student_record_book, student_identity_store
    )

    streak_line = RU.reminder_streak_text.format(
        days=format_count(3, "days", "ru"), hours="11 ч"
    )
    assert sent.text == f"{RU.reminder_text}\n\n{streak_line}"


async def test_tick_mentions_the_streak_with_practice(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    now = datetime.now(UTC)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": (now - timedelta(hours=25)).isoformat()},
            "streak": {
                "days": 3,
                "counted_at": (now - timedelta(hours=25)).isoformat(),
            },
            "practice_streak": {
                "days": 2,
                "practiced": False,
                "lesson_recall_offered": True,
                "lesson_recall_failed": False,
            },
        },
    )

    sent = await _send_reminder(
        telegram_bot_token, redis_storage, student_record_book, student_identity_store
    )

    streak_line = RU.reminder_streak_text.format(
        days=format_count(3, "days", "ru"), hours="11 ч"
    )
    practice_line = RU.practice_streak_text.format(days=format_count(2, "days", "ru"))
    assert sent.text == f"{RU.reminder_text}\n\n{streak_line}\n{practice_line}"


async def test_tick_reminds_again_when_the_streak_has_12_hours_left(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    now = datetime.now(UTC)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id,
        {
            "last_exercise": {
                "answered_at": (now - timedelta(hours=24, minutes=30)).isoformat()
            },
            "last_reminded_at": (now - timedelta(hours=20)).isoformat(),
            "streak": {
                "days": 3,
                "counted_at": (now - timedelta(hours=24, minutes=30)).isoformat(),
            },
        },
    )
    bot = Bot(token=telegram_bot_token)
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(remind_after_hours=4)

    sent = await _send_reminder(
        telegram_bot_token, redis_storage, student_record_book, student_identity_store
    )

    streak_line = RU.reminder_streak_text.format(
        days=format_count(3, "days", "ru"), hours="12 ч"
    )
    assert sent.text == f"{RU.reminder_text}\n\n{streak_line}"


async def test_tick_hides_the_snooze_button_when_the_streak_ends_soon(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    # The streak breaks 36 hours after the last answer, so in 1 hour here
    answered_at = (datetime.now(UTC) - timedelta(hours=35)).isoformat()
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": answered_at},
            "streak": {"days": 3, "counted_at": answered_at},
        },
    )

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    [sent] = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert sent.reply_markup is not None
    [[study]] = sent.reply_markup.inline_keyboard
    # Without a choice, the button has no style
    assert (study.callback_data, study.style) == (NEXT_EXERCISE, None)


async def test_tick_records_the_kind_of_reminder(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
    tracer: Tracer,
    exporter: InMemorySpanExporter,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(
        student_id, {"last_exercise": {"answered_at": _stale_answer()}}
    )

    with (
        patch.object(bot.session, "make_request", _make_request_mock()),
        patch("wiederholen.bot.reminder.default_tracer", tracer),
    ):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    [span] = [
        s for s in exporter.get_finished_spans() if s.name == "reminder.check_chat"
    ]
    assert span.attributes is not None
    assert span.attributes["reminder.kind"] == "usual"
    assert span.attributes["reminder.sent"] is True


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
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": _stale_answer()},
            "last_reminded_at": (datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
        },
    )
    await feed_callback_query(SNOOZE_REMINDER, course=course)

    async def tick_and_get_sent() -> list[SendMessage]:
        mock_request = _make_request_mock()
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


async def test_tick_sends_a_comeback_reminder_after_a_week(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(student_id, _record_silent_for_a_week())

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    [sent] = [
        call.args[1]
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]
    assert sent.text == f"{RU.reminder_comeback_text}\n\n{RU.reminder_turn_off_hint}"


async def test_tick_sends_no_comeback_reminder_when_reminders_are_off(
    telegram_bot_token: str,
    redis_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    seed_student_record: SeedStudentRecord,
) -> None:
    bot = Bot(token=telegram_bot_token)
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "1"
    )
    await seed_student_record(student_id, _record_silent_for_a_week())
    state = FSMContext(
        storage=redis_storage, key=StorageKey(bot_id=bot.id, chat_id=1, user_id=1)
    )
    await state.update_data(remind_after_hours=0)

    mock_request = _make_request_mock()
    with patch.object(bot.session, "make_request", mock_request):
        await tick(
            bot,
            redis_storage,
            student_record_book,
            student_identity_store,
            Course([make_exercise()]),
        )

    assert not [
        call
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SendMessage)
    ]


def _record_silent_for_a_week() -> dict:
    now = datetime.now(UTC)
    return {
        "last_exercise": {
            "answered_at": (now - timedelta(days=7, minutes=10)).isoformat()
        },
        "last_reminded_at": (now - timedelta(days=6, minutes=10)).isoformat(),
    }
