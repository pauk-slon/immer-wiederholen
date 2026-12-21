from datetime import UTC, datetime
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
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from wiederholen.bot.commands.start import OFFERED_LANGUAGE_PREFIX
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.l10n import EN, LOCALES, RU
from wiederholen.school import Course, Language
from wiederholen.school.curriculum import Area, TopicGroup


def _course(
    languages: tuple[Language, ...] = ("ru", "en"),
    default_language: Language = "ru",
) -> Course:
    return Course(
        [],
        languages=languages,
        default_language=default_language,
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


@pytest.mark.parametrize(
    "language_code,language",
    [
        ("ru", "ru"),
        ("ru-RU-u-nu-latn", "ru"),
        ("en", "en"),
        ("en-GB", "en"),
        ("de", "ru"),
        (None, "ru"),
    ],
)
async def test_new_chat_gets_the_language_of_the_telegram_app(
    state: FSMContext,
    feed_message: FeedMessage,
    language_code: str | None,
    language: Language,
) -> None:
    requests = await feed_message(
        "/start", course=_course(), language_code=language_code
    )

    assert len(requests) == 1
    assert requests[0].text == LOCALES[language].start
    assert (await state.get_data())["language"] == language


async def test_existing_chat_without_a_stored_language_keeps_ru(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=None)
    requests = await feed_message("/start", course=_course(), language_code="en")

    assert requests[0].text == RU.start
    assert "language" not in await state.get_data()


async def test_link_language_wins_over_the_telegram_app(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start ru", course=_course(), language_code="en")

    assert requests[0].text.startswith(RU.start)
    assert (await state.get_data())["language"] == "ru"


@pytest.mark.parametrize("language", ["ru", "en"])
async def test_greets_with_the_greeting_of_the_course(
    state: FSMContext,
    feed_message: FeedMessage,
    language: str,
) -> None:
    await state.update_data(language=language)
    greeting = {"ru": "Привет из курса!", "en": "Hi from the course!"}
    requests = await feed_message("/start", course=_course(), greeting=greeting)

    assert requests[0].text == greeting[language]


async def test_greeting_of_the_course_keeps_the_topic_groups_of_a_link(
    feed_message: FeedMessage,
) -> None:
    greeting = {"ru": "Привет из курса!", "en": "Hi from the course!"}
    requests = await feed_message(
        "/start ru-cases", course=_course(), greeting=greeting
    )

    assert requests[0].text.startswith("Привет из курса!\n\n✅")
    assert "Падежи" in requests[0].text


@pytest.mark.parametrize("language,expected", [("ru", RU.start), ("en", EN.start)])
async def test_responds_in_current_language(
    state: FSMContext,
    feed_message: FeedMessage,
    language: str,
    expected: str,
) -> None:
    await state.update_data(language=language)
    requests = await feed_message("/start", course=_course())

    assert len(requests) == 1
    assert requests[0].text == expected


@pytest.mark.parametrize("payload,expected", [("en", EN.start), ("ru", RU.start)])
async def test_deep_link_payload_sets_language(
    state: FSMContext,
    feed_message: FeedMessage,
    payload: str,
    expected: str,
) -> None:
    requests = await feed_message(f"/start {payload}", course=_course())

    assert len(requests) == 1
    assert requests[0].text == expected
    assert (await state.get_data())["language"] == payload


@pytest.mark.parametrize(
    "stored,payload,expected", [("ru", "en", RU.start), ("en", "ru", EN.start)]
)
async def test_deep_link_payload_keeps_stored_language(
    state: FSMContext,
    feed_message: FeedMessage,
    stored: str,
    payload: str,
    expected: str,
) -> None:
    await state.update_data(language=stored)
    requests = await feed_message(f"/start {payload}", course=_course())

    assert len(requests) == 1
    assert requests[0].text == expected
    assert (await state.get_data())["language"] == stored


async def test_deep_link_payload_keeps_default_language_of_existing_chat(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=None)
    requests = await feed_message("/start en", course=_course())

    assert len(requests) == 1
    assert requests[0].text == RU.start
    assert "language" not in await state.get_data()


async def test_unknown_deep_link_payload_falls_back_to_stored_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    requests = await feed_message("/start whatever", course=_course())

    assert len(requests) == 1
    assert requests[0].text == EN.start
    assert (await state.get_data())["language"] == "en"


async def test_greeting_has_next_exercise_button(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start", course=_course())

    markup = requests[0].reply_markup
    assert isinstance(markup, InlineKeyboardMarkup)
    assert markup.inline_keyboard[0][0].callback_data == NEXT_EXERCISE
    # feed_raw_update numbers the messages that the bot sends from 1000
    assert (await state.get_data())["last_buttoned_message_id"] == 1000


async def test_greeting_of_a_new_chat_offers_to_start(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start", course=_course(), language_code="ru")

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    assert requests[0].reply_markup.inline_keyboard[0][0].text == RU.btn_start


async def test_greeting_of_an_existing_chat_offers_to_continue(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    # The learner can be in the middle of a lesson
    await state.update_data(language="ru")

    requests = await feed_message("/start", course=_course())

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    assert requests[0].reply_markup.inline_keyboard[0][0].text == RU.btn_continue


async def test_clears_a_stale_button(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/start", course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77


async def test_deep_link_payload_after_start_keeps_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    # After /start the chat isn't new anymore
    await feed_message("/start", course=_course(), language_code="ru")

    requests = await feed_message("/start en", course=_course())

    assert requests[-1].text == RU.start
    assert (await state.get_data())["language"] == "ru"


@pytest.mark.parametrize(
    "payload,expected,stored",
    [
        (
            "ru-cases",
            f"{RU.start}\n\n✅ Темы: Падежи\n{RU.topics_change_hint}",
            ["cases"],
        ),
        # Every group of the course is stored as no selection, as in /topics
        (
            "en-cases-verb_forms",
            f"{EN.start}\n\n✅ Topics: Grammar (all topics)\n{EN.topics_change_hint}",
            [],
        ),
    ],
)
async def test_deep_link_payload_selects_topic_groups(
    state: FSMContext,
    feed_message: FeedMessage,
    payload: str,
    expected: str,
    stored: list[str],
) -> None:
    requests = await feed_message(f"/start {payload}", course=_course())

    assert requests[0].text == expected
    data = await state.get_data()
    assert data["language"] == payload.split("-")[0]
    assert data["topic_groups"] == stored


async def test_deep_link_payload_skips_unknown_topic_groups(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start en-nouns-cases", course=_course())

    assert requests[0].text == (
        f"{EN.start}\n\n✅ Topics: Cases\n{EN.topics_change_hint}"
    )
    assert (await state.get_data())["topic_groups"] == ["cases"]


async def test_deep_link_payload_with_only_unknown_groups_gives_usual_start(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start en-nouns", course=_course())

    assert requests[0].text == EN.start
    data = await state.get_data()
    assert data["language"] == "en"
    assert "topic_groups" not in data


@pytest.mark.parametrize(
    "payload",
    ["cases", "en-cases", "de-cases"],
    ids=["no language", "a language of the bot only", "not a language of the bot"],
)
async def test_deep_link_payload_without_language_of_the_course_selects_groups(
    state: FSMContext,
    feed_message: FeedMessage,
    payload: str,
) -> None:
    requests = await feed_message(
        f"/start {payload}", course=_course(languages=("ru",)), language_code="ru"
    )

    assert requests[0].text == (
        f"{RU.start}\n\n✅ Темы: Падежи\n{RU.topics_change_hint}"
    )
    data = await state.get_data()
    assert data["language"] == "ru"
    assert data["topic_groups"] == ["cases"]


async def test_deep_link_payload_without_language_or_groups_gives_usual_start(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message(
        "/start whatever", course=_course(), language_code="ru"
    )

    assert requests[0].text == RU.start
    data = await state.get_data()
    assert data["language"] == "ru"
    assert "topic_groups" not in data


async def test_deep_link_payload_keeps_topic_groups_of_existing_chat(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(topic_groups=["verb_forms"])

    requests = await feed_message("/start ru-cases", course=_course())

    assert requests[0].text == RU.start
    assert (await state.get_data())["topic_groups"] == ["verb_forms"]


async def test_selected_topic_groups_narrow_the_first_exercise(
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = Course(
        [
            make_exercise(word="sprechen", topic="partizip_ii"),
            make_exercise(word="helfen", topic="verb_case"),
        ],
        areas=_course().areas,
        topic_groups=_course().topic_groups,
    )
    await feed_message("/start ru-cases", course=course)

    requests = await feed_callback_query(NEXT_EXERCISE, course=course)

    texts = [request.text for request in requests if isinstance(request, SendMessage)]
    assert any("Ich ___ helfen." in text for text in texts)
    assert not any("sprechen" in text for text in texts)


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_new_chat_and_topic_groups_in_the_span(
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
) -> None:
    await feed_message("/start ru-cases-nouns", course=_course())

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert attributes["telegram.start.new_chat"] is True
    assert attributes["telegram.start.language"] == "ru"
    assert attributes["telegram.start.topic_groups"] == ("cases",)
    assert attributes["telegram.language"] == "ru"


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_the_language_of_a_link_without_groups(
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
) -> None:
    await feed_message("/start en", course=_course())

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert attributes["telegram.start.language"] == "en"
    assert "telegram.start.topic_groups" not in attributes
    assert attributes["telegram.language"] == "en"


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_an_existing_chat_in_the_span(
    state: FSMContext,
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="ru")

    await feed_message("/start ru-cases", course=_course())

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert attributes["telegram.start.new_chat"] is False
    assert "telegram.start.language" not in attributes
    assert "telegram.start.topic_groups" not in attributes


async def test_link_without_a_known_language_gets_the_language_of_the_app(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start de", course=_course(), language_code="en")

    assert requests[0].text == EN.start
    assert (await state.get_data())["language"] == "en"


@pytest.mark.parametrize("payload", [None, "en", "en-cases"])
async def test_new_chat_records_its_onboarding(
    state: FSMContext, feed_message: FeedMessage, payload: str | None
) -> None:
    before = datetime.now(UTC)

    await feed_message(
        "/start" if payload is None else f"/start {payload}", course=_course()
    )

    boarded_at = datetime.fromisoformat((await state.get_data())["boarded_at"])
    assert before <= boarded_at <= datetime.now(UTC)


async def test_existing_chat_gets_no_onboarding(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="ru")

    await feed_message("/start en-cases", course=_course())

    assert "boarded_at" not in await state.get_data()


async def test_a_second_start_keeps_the_onboarding(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await feed_message("/start", course=_course())
    boarded_at = (await state.get_data())["boarded_at"]

    await feed_message("/start", course=_course())

    assert (await state.get_data())["boarded_at"] == boarded_at


async def test_onboarding_survives_answering_an_exercise(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    exercise = make_exercise(recalls=False)
    await feed_message("/start", course=Course([exercise]))
    boarded_at = (await state.get_data())["boarded_at"]
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    await feed_message(exercise.answer[0], course=Course([exercise]))

    assert (await state.get_data())["boarded_at"] == boarded_at


def _buttons(markup: InlineKeyboardMarkup) -> list[tuple[str, str | None]]:
    return [
        (button.text, button.callback_data)
        for row in markup.inline_keyboard
        for button in row
    ]


async def test_link_in_another_language_gets_an_offer_of_the_app_language(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    requests = await feed_message("/start en", course=_course(), language_code="ru")

    assert requests[0].text == f"{EN.start}\n\n{RU.language_offer}"
    assert _buttons(requests[0].reply_markup) == [
        (EN.btn_start, NEXT_EXERCISE),
        (RU.btn_language_offer, f"{OFFERED_LANGUAGE_PREFIX}ru"),
    ]
    data = await state.get_data()
    assert data["language"] == "en"
    assert "language_settled" not in data


@pytest.mark.parametrize(
    "text,language_code",
    [
        ("/start en", "en"),
        ("/start en", "de"),
        ("/start en", None),
        ("/start", "ru"),
        ("/start cases", "ru"),
    ],
)
async def test_no_offer_without_another_known_app_language(
    feed_message: FeedMessage, text: str, language_code: str | None
) -> None:
    requests = await feed_message(text, course=_course(), language_code=language_code)

    assert RU.language_offer not in requests[0].text
    assert EN.language_offer not in requests[0].text
    assert len(_buttons(requests[0].reply_markup)) == 1


async def test_no_offer_in_an_existing_chat(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="en")

    requests = await feed_message("/start en", course=_course(), language_code="ru")

    assert requests[0].text == EN.start
    assert len(_buttons(requests[0].reply_markup)) == 1


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_the_offer_in_the_span(
    exporter: InMemorySpanExporter, feed_message: FeedMessage
) -> None:
    await feed_message("/start en", course=_course(), language_code="ru")

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert attributes["telegram.start.language_offer"] == "ru"


@pytest.mark.usefixtures("traced_dispatcher")
async def test_records_no_offer_in_the_span_without_one(
    exporter: InMemorySpanExporter, feed_message: FeedMessage
) -> None:
    await feed_message("/start en", course=_course(), language_code="en")

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert "telegram.start.language_offer" not in attributes


async def test_taking_the_offer_greets_again_in_the_app_language(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    await feed_message("/start en-cases", course=_course(), language_code="ru")

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course()
    )

    [edit] = [r for r in requests if isinstance(r, EditMessageText)]
    assert edit.text.startswith(f"{RU.start}\n\n✅")
    assert "Падежи" in edit.text
    assert RU.language_offer not in edit.text
    assert _buttons(edit.reply_markup) == [(RU.btn_start, NEXT_EXERCISE)]
    data = await state.get_data()
    assert (data["language"], data["language_settled"]) == ("ru", True)
    assert data["topic_groups"] == ["cases"]


async def test_taking_the_offer_keeps_the_topics_of_a_link_with_every_group(
    feed_message: FeedMessage, feed_callback_query: FeedCallbackQuery
) -> None:
    await feed_message(
        "/start en-cases-verb_forms", course=_course(), language_code="ru"
    )

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course()
    )

    [edit] = [r for r in requests if isinstance(r, EditMessageText)]
    assert edit.text == (
        f"{RU.start}\n\n✅ Темы: Грамматика (все темы)\n{RU.topics_change_hint}"
    )


async def test_taking_the_offer_keeps_the_greeting_of_the_course(
    feed_message: FeedMessage, feed_callback_query: FeedCallbackQuery
) -> None:
    greeting = {"ru": "Привет из курса!", "en": "Hi from the course!"}
    await feed_message(
        "/start en", course=_course(), language_code="ru", greeting=greeting
    )

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course(), greeting=greeting
    )

    [edit] = [r for r in requests if isinstance(r, EditMessageText)]
    assert edit.text == "Привет из курса!"


async def test_offer_with_an_unknown_language_changes_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="en")

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}de", course=_course()
    )

    assert not any(isinstance(r, EditMessageText) for r in requests)
    data = await state.get_data()
    assert data["language"] == "en"
    assert "language_settled" not in data


def _fail_edits(monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    monkeypatch.setattr(
        Message,
        "edit_text",
        AsyncMock(
            side_effect=TelegramBadRequest(
                method=EditMessageText(text=RU.start), message=message
            )
        ),
    )


async def test_a_second_tap_on_the_offer_is_answered(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fail_edits(monkeypatch, "Bad Request: message is not modified")

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course()
    )

    assert (await state.get_data())["language"] == "ru"
    assert [type(r) for r in requests] == [AnswerCallbackQuery]


async def test_other_edit_errors_of_the_offer_still_raise(
    feed_callback_query: FeedCallbackQuery, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_edits(monkeypatch, "Bad Request: message to edit not found")

    with pytest.raises(TelegramBadRequest):
        await feed_callback_query(f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course())


async def test_new_chat_gets_a_language_of_the_course(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    requests = await feed_message("/start", course=_course(("ru",)), language_code="en")

    assert requests[0].text == RU.start
    assert (await state.get_data())["language"] == "ru"


async def test_link_in_a_language_beyond_the_course_keeps_its_groups(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    requests = await feed_message(
        "/start en-cases", course=_course(("ru",)), language_code="en"
    )

    assert requests[0].text.startswith(RU.start)
    assert RU.language_offer not in requests[0].text
    data = await state.get_data()
    assert data["language"] == "ru"
    assert data["topic_groups"]


async def test_no_offer_of_an_app_language_beyond_the_course(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message(
        "/start en", course=_course(("en",), "en"), language_code="ru"
    )

    assert requests[0].text == EN.start


async def test_offer_of_a_language_beyond_the_course_changes_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(language="en")

    requests = await feed_callback_query(
        f"{OFFERED_LANGUAGE_PREFIX}ru", course=_course(("en",), "en")
    )

    assert not any(isinstance(r, EditMessageText) for r in requests)
    assert await state.get_data() == {"language": "en"}
