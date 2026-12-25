import os
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Protocol
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.methods import (
    SetMyCommands,
    SetMyDescription,
    SetMyName,
    SetMyShortDescription,
    TelegramMethod,
)
from aiogram.methods.base import TelegramType
from anthropic import AsyncAnthropic
from redis.asyncio import Redis

from tests.conftest import TmpYamlFile
from tests.plugins.curriculum import ExerciseData, make_exercise_data
from wiederholen.bot import dispatcher
from wiederholen.bot.__main__ import main
from wiederholen.school import Course, CueStore, StudentRecordBook, Tutor
from wiederholen.school.curriculum import Exercise


@pytest.fixture
def exercise_data() -> ExerciseData:
    return make_exercise_data(word="sprechen")


@pytest.fixture
def fsm_storage_url() -> str:
    return "redis://localhost:6379/1"


@pytest.fixture
def student_record_storage_url() -> str:
    return "redis://localhost:6379/0"


@pytest.fixture
def bot_info_data() -> dict:
    return {
        "ru": {
            "name": "Тестовый бот",
            "description": "Тестовое описание",
            "short_description": "Кратко",
        },
        "en": {
            "name": "Test bot",
            "description": "Test description",
            "short_description": "Short",
        },
    }


@pytest.fixture(autouse=True)
def _env(
    monkeypatch,
    telegram_bot_token: str,
    fsm_storage_url: str,
    student_record_storage_url: str,
    tmp_yaml_file: TmpYamlFile,
    exercise_data: ExerciseData,
) -> Generator[None]:
    monkeypatch.setenv("BOT_TOKEN", telegram_bot_token)
    monkeypatch.setenv("BOT_FSM_STORAGE_URL", fsm_storage_url)
    monkeypatch.setenv("STUDENT_RECORD_STORAGE_URL", student_record_storage_url)
    # All optional and unrelated to most tests here — pinned absent so a
    # real value set on the host running these tests (e.g. compose.override.
    # yaml's local dev config) can't leak in.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("BOT_FEATURE_FLAGS", raising=False)
    monkeypatch.delenv("R2_ACCOUNT_ID", raising=False)
    with tmp_yaml_file([exercise_data], filename="exercises/government.yaml") as path:
        monkeypatch.setenv("COURSE_PATH", str(path.parents[1]))
        yield None


class MakeRequest(Protocol):
    async def __call__(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,
    ) -> TelegramType: ...


class MockMainIO(Protocol):
    def __call__(
        self,
        *,
        request_side_effect: MakeRequest | None = None,
    ) -> AbstractContextManager[tuple[AsyncMock, AsyncMock]]: ...


@pytest.fixture
def mock_main_io() -> MockMainIO:
    @contextmanager
    def factory(
        *,
        request_side_effect: MakeRequest | None = None,
    ) -> Generator[tuple[AsyncMock, AsyncMock]]:
        with (
            patch(
                "aiogram.client.session.aiohttp.AiohttpSession.make_request",
                AsyncMock(
                    side_effect=request_side_effect or (lambda *args, **kwargs: True),
                ),
            ) as mock_request,
            patch(
                "wiederholen.bot.dispatcher.start_polling", AsyncMock()
            ) as mock_polling,
        ):
            yield mock_request, mock_polling

    return factory


async def test_starts_polling_with_bot_and_dependencies(
    telegram_bot_token: str,
    exercise_data: ExerciseData,
    mock_main_io: MockMainIO,
) -> None:
    with mock_main_io() as (_mock_request, mock_polling):
        await main()

    mock_polling.assert_called_once()
    args, kwargs = mock_polling.call_args
    assert isinstance(args[0], Bot)
    assert args[0].token == telegram_bot_token
    assert isinstance(kwargs["course"], Course)
    assert isinstance(kwargs["student_record_book"], StudentRecordBook)
    assert kwargs["feature_flags"] == {}
    assert kwargs["anthropic_client"] is None
    assert kwargs["cue_store"] is None
    assert kwargs["greeting"] is None
    exercise = Tutor(kwargs["course"], {}).next_exercise()
    assert exercise is not None
    assert exercise == Exercise.from_dict(dict(exercise_data))


async def test_starts_polling_with_feature_flags_from_env(
    monkeypatch, mock_main_io: MockMainIO
) -> None:
    monkeypatch.setenv("BOT_FEATURE_FLAGS", "some_flag:1,2")

    with mock_main_io() as (_mock_request, mock_polling):
        await main()

    _args, kwargs = mock_polling.call_args
    assert kwargs["feature_flags"] == {"some_flag": frozenset({1, 2})}


async def test_starts_polling_with_anthropic_client_from_env(
    monkeypatch, mock_main_io: MockMainIO
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    course_path = Path(os.environ["COURSE_PATH"])
    (course_path / "lesson_recall.md").write_text("Write two sentences.")

    with mock_main_io() as (_mock_request, mock_polling):
        await main()

    _args, kwargs = mock_polling.call_args
    assert isinstance(kwargs["anthropic_client"], AsyncAnthropic)


async def test_starts_polling_with_cue_store_from_env(
    monkeypatch, mock_main_io: MockMainIO
) -> None:
    monkeypatch.setenv("R2_ACCOUNT_ID", "acc")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("R2_BUCKET", "images")
    monkeypatch.setenv("R2_PUBLIC_URL_BASE", "https://images.example.com")

    with mock_main_io() as (_mock_request, mock_polling):
        await main()

    _args, kwargs = mock_polling.call_args
    assert isinstance(kwargs["cue_store"], CueStore)


async def test_configures_redis_storage_from_env(
    mock_main_io: MockMainIO, fsm_storage_url: str
) -> None:
    with mock_main_io():
        await main()

    storage = dispatcher.fsm.storage
    assert isinstance(storage, RedisStorage)
    expected = Redis.from_url(fsm_storage_url).connection_pool.connection_kwargs
    assert storage.redis.connection_pool.connection_kwargs == expected


async def test_configures_student_record_book_from_its_own_env_var(
    mock_main_io: MockMainIO, student_record_storage_url: str
) -> None:
    # A distinct DB number from fsm_storage_url (see the fixtures above) is
    # what makes this test actually prove student_record_book reads
    # STUDENT_RECORD_STORAGE_URL, rather than accidentally still sharing
    # BOT_FSM_STORAGE_URL's connection.
    with mock_main_io() as (_mock_request, mock_polling):
        await main()

    _args, kwargs = mock_polling.call_args
    student_record_book = kwargs["student_record_book"]
    expected = Redis.from_url(
        student_record_storage_url
    ).connection_pool.connection_kwargs
    assert student_record_book.redis.connection_pool.connection_kwargs == expected


async def test_sets_name_for_all_languages(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
    bot_info_data: dict,
) -> None:
    with (
        tmp_yaml_file({"info": bot_info_data}, filename="bot.yaml"),
        mock_main_io() as (mock_request, _mock_polling),
    ):
        await main()

    name_calls = {
        call.args[1].language_code: call.args[1].name
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyName)
    }
    # None is the default, for an app in any other language
    assert name_calls == {
        **{lc: p["name"] for lc, p in bot_info_data.items()},
        None: bot_info_data["ru"]["name"],
    }


async def test_sets_description_for_all_languages(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
    bot_info_data: dict,
) -> None:
    with (
        tmp_yaml_file({"info": bot_info_data}, filename="bot.yaml"),
        mock_main_io() as (mock_request, _mock_polling),
    ):
        await main()

    description_calls = {
        call.args[1].language_code: call.args[1].description
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyDescription)
    }
    assert description_calls == {
        **{lc: p["description"] for lc, p in bot_info_data.items()},
        None: bot_info_data["ru"]["description"],
    }


async def test_sets_short_description_for_all_languages(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
    bot_info_data: dict,
) -> None:
    with (
        tmp_yaml_file({"info": bot_info_data}, filename="bot.yaml"),
        mock_main_io() as (mock_request, _mock_polling),
    ):
        await main()

    short_description_calls = {
        call.args[1].language_code: call.args[1].short_description
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyShortDescription)
    }
    assert short_description_calls == {
        **{lc: p["short_description"] for lc, p in bot_info_data.items()},
        None: bot_info_data["ru"]["short_description"],
    }


async def test_starts_polling_with_the_greeting_of_the_course(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
) -> None:
    greeting = {"ru": "Привет!", "en": "Hi!"}
    with (
        tmp_yaml_file({"greeting": greeting}, filename="bot.yaml"),
        mock_main_io() as (_mock_request, mock_polling),
    ):
        await main()

    _args, kwargs = mock_polling.call_args
    assert kwargs["greeting"] == greeting


@pytest.mark.parametrize(
    "info",
    [{"ru": {"name": "Бот", "description": "О", "short_description": "К"}}, "Бот"],
)
async def test_bot_info_without_every_language_fails_the_start(
    mock_main_io: MockMainIO, tmp_yaml_file: TmpYamlFile, info: object
) -> None:
    with (
        tmp_yaml_file({"info": info}, filename="bot.yaml"),
        mock_main_io() as (_mock_request, mock_polling),
        pytest.raises(ValueError, match="info must have keys"),
    ):
        await main()

    mock_polling.assert_not_called()


async def test_the_default_profile_is_in_the_default_language_of_the_course(
    mock_main_io: MockMainIO, tmp_yaml_file: TmpYamlFile
) -> None:
    with (
        tmp_yaml_file(
            {"languages": ["ru", "en"], "default_language": "en"},
            filename="course.yaml",
        ),
        mock_main_io() as (mock_request, _mock_polling),
    ):
        await main()

    commands = {
        call.args[1].language_code: call.args[1].commands
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyCommands)
    }
    assert commands[None] == commands["en"]


@pytest.mark.parametrize(
    "greeting",
    [{"ru": "Привет!"}, "Привет!", {"ru": "Привет!", "en": "Hi!", "de": "Hallo!"}],
)
async def test_a_greeting_without_every_language_fails_the_start(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
    greeting: object,
) -> None:
    with (
        tmp_yaml_file({"greeting": greeting}, filename="bot.yaml"),
        mock_main_io() as (_mock_request, mock_polling),
        pytest.raises(ValueError, match="greeting must have keys"),
    ):
        await main()

    mock_polling.assert_not_called()


@pytest.mark.parametrize("text", ["", "  ", 42])
async def test_an_empty_greeting_fails_the_start(
    mock_main_io: MockMainIO,
    tmp_yaml_file: TmpYamlFile,
    text: object,
) -> None:
    with (
        tmp_yaml_file({"greeting": {"ru": "Привет!", "en": text}}, filename="bot.yaml"),
        mock_main_io() as (_mock_request, mock_polling),
        pytest.raises(ValueError, match="greeting.en must be a non-empty text"),
    ):
        await main()

    mock_polling.assert_not_called()


async def test_skips_name_and_description_when_bot_yaml_is_absent(
    mock_main_io: MockMainIO,
) -> None:
    with mock_main_io() as (mock_request, _mock_polling):
        await main()

    assert not any(
        isinstance(call.args[1], SetMyName | SetMyDescription | SetMyShortDescription)
        for call in mock_request.call_args_list
    )


async def test_sets_commands_for_all_languages(mock_main_io: MockMainIO) -> None:
    with mock_main_io() as (mock_request, _mock_polling):
        await main()

    commands = {
        call.args[1].language_code: call.args[1].commands
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyCommands)
    }
    assert commands.keys() == {"ru", "en", None}
    # None is the default, in the default language of the course
    assert commands[None] == commands["ru"]


async def test_sets_commands_only_for_the_languages_of_the_course(
    mock_main_io: MockMainIO, tmp_yaml_file: TmpYamlFile
) -> None:
    with (
        tmp_yaml_file(
            {"languages": ["ru"], "default_language": "ru"}, filename="course.yaml"
        ),
        mock_main_io() as (mock_request, _mock_polling),
    ):
        await main()

    commands = {
        call.args[1].language_code: call.args[1].commands
        for call in mock_request.call_args_list
        if isinstance(call.args[1], SetMyCommands)
    }
    assert commands.keys() == {"ru", None}
    assert commands[None] == commands["ru"]


async def test_a_greeting_needs_only_the_languages_of_the_course(
    mock_main_io: MockMainIO, tmp_yaml_file: TmpYamlFile
) -> None:
    with (
        tmp_yaml_file(
            {"languages": ["ru"], "default_language": "ru"}, filename="course.yaml"
        ),
        tmp_yaml_file({"greeting": {"ru": "Привет!"}}, filename="bot.yaml"),
        mock_main_io() as (_mock_request, mock_polling),
    ):
        await main()

    _args, kwargs = mock_polling.call_args
    assert kwargs["greeting"] == {"ru": "Привет!"}


@pytest.mark.parametrize(
    "failing_method",
    [SetMyName, SetMyDescription, SetMyShortDescription, SetMyCommands],
)
async def test_does_not_crash_on_rate_limit(
    mock_main_io: MockMainIO, failing_method: type
) -> None:
    async def make_request_side_effect(bot, method, timeout=None):
        if isinstance(method, failing_method):
            raise TelegramRetryAfter(
                method=method,
                message="flood control",
                retry_after=1,
            )
        return True

    with mock_main_io(
        request_side_effect=make_request_side_effect,
    ) as (_mock_request, mock_polling):
        await main()

    mock_polling.assert_called_once()
