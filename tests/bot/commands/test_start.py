import pytest
from aiogram.fsm.context import FSMContext
from aiogram.methods import EditMessageReplyMarkup, SendMessage
from aiogram.types import InlineKeyboardMarkup
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN, LOCALES, RU
from wiederholen.school import Course, Language
from wiederholen.school.curriculum import TopicGroup


def _course() -> Course:
    return Course(
        [],
        topic_groups={
            "verb_forms": TopicGroup(
                title={"ru": "Формы глаголов", "en": "Verb forms"},
                topics=frozenset({"partizip_ii"}),
            ),
            "cases": TopicGroup(
                title={"ru": "Падежи", "en": "Cases"},
                topics=frozenset({"verb_case"}),
            ),
        },
    )


@pytest.mark.parametrize(
    "language_code,language",
    [("ru", "ru"), ("en", "en"), ("en-GB", "en"), ("de", "en"), (None, "en")],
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

    assert requests[0].text == RU.start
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
    "payload,expected",
    [
        (
            "ru-cases",
            f"{RU.start}\n\n✅ Темы: Падежи\n{RU.topics_change_hint}",
        ),
        (
            "en-cases-verb_forms",
            f"{EN.start}\n\n✅ Topics: Verb forms, Cases\n{EN.topics_change_hint}",
        ),
    ],
)
async def test_deep_link_payload_selects_topic_groups(
    state: FSMContext,
    feed_message: FeedMessage,
    payload: str,
    expected: str,
) -> None:
    requests = await feed_message(f"/start {payload}", course=_course())

    assert requests[0].text == expected
    data = await state.get_data()
    assert data["language"] == payload.split("-")[0]
    assert sorted(data["topic_groups"]) == sorted(payload.split("-")[1:])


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


async def test_deep_link_payload_without_language_gives_usual_start(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/start cases", course=_course(), language_code="ru")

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
    requests = await feed_message("/start cases", course=_course(), language_code="en")

    assert requests[0].text == EN.start
    assert (await state.get_data())["language"] == "en"


@pytest.mark.usefixtures("traced_dispatcher")
@pytest.mark.parametrize(
    "language_code,recorded", [("de-AT", "de"), ("pt-br", "pt"), ("<b>", None)]
)
async def test_records_the_language_of_the_app_of_a_new_chat(
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
    language_code: str,
    recorded: str | None,
) -> None:
    await feed_message("/start", course=_course(), language_code=language_code)

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert attributes.get("telegram.start.app_language") == recorded
    assert attributes["telegram.language"] == "en"


@pytest.mark.usefixtures("traced_dispatcher")
async def test_doesnt_record_the_language_of_the_app_of_an_existing_chat(
    state: FSMContext,
    exporter: InMemorySpanExporter,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="ru")

    await feed_message("/start", course=_course(), language_code="de")

    attributes = dict(exporter.get_finished_spans()[0].attributes or {})
    assert "telegram.start.app_language" not in attributes
