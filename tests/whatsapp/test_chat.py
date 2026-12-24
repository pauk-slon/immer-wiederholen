import hashlib
import hmac
import json

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import ReadStudentRecord
from tests.plugins.whatsapp import (
    WA_ID,
    WHATSAPP_VERIFY_TOKEN,
    OpenWhatsApp,
    body_of,
    reply_ids,
    reply_titles,
)
from wiederholen.school import Course, Exercise, Language, StudentIdentityStore
from wiederholen.school.curriculum import Area, TopicGroup
from wiederholen.whatsapp.chat import LANGUAGE, NEXT, TOPICS
from wiederholen.whatsapp.chat_store import WhatsAppChatStore
from wiederholen.whatsapp.texts import TEXTS


def _course_with_two_areas(*exercises: Exercise) -> Course:
    title: dict[Language, str] = {"ru": "Тема", "en": "Topic"}
    return Course(
        list(exercises),
        areas={
            "grammar": Area(title={"ru": "Грамматика", "en": "Grammar"}),
            "vocabulary": Area(
                title={"ru": "Лексика", "en": "Vocabulary"}, opt_in=True
            ),
        },
        topic_groups={
            "verbs": TopicGroup(title, frozenset({"government"}), area="grammar"),
            "art": TopicGroup(
                {"ru": "Искусство", "en": "Art"},
                frozenset({"art_meaning"}),
                area="vocabulary",
            ),
        },
    )


async def _start(wa, text: str = "Hallo") -> None:
    await wa.text(text)
    await wa.tap(NEXT)


async def test_verify_webhook_returns_the_challenge(
    open_whatsapp: OpenWhatsApp,
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        response = await wa.client.get(
            "/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": WHATSAPP_VERIFY_TOKEN,
                "hub.challenge": "42",
            },
        )

    assert response.status_code == 200
    assert response.text == "42"


async def test_verify_webhook_refuses_a_wrong_token(
    open_whatsapp: OpenWhatsApp,
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        response = await wa.client.get(
            "/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong",
                "hub.challenge": "42",
            },
        )

    assert response.status_code == 403


async def test_a_webhook_with_a_wrong_signature_is_refused(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        body = json.dumps(
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        wa.make_message(type="text", text={"body": "x"})
                                    ]
                                }
                            }
                        ]
                    }
                ]
            }
        ).encode()
        signature = hmac.new(b"other secret", body, hashlib.sha256).hexdigest()
        response = await wa.client.post(
            "/webhook",
            content=body,
            headers={"x-hub-signature-256": f"sha256={signature}"},
        )

    assert response.status_code == 403
    assert sent_messages == []


async def test_a_new_chat_gets_the_greeting_in_the_default_language(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(_course_with_two_areas(make_exercise())) as wa:
        await wa.text("Hallo")

    [greeting] = sent_messages
    assert greeting["to"] == WA_ID
    assert body_of(greeting) == TEXTS["ru"].greeting
    assert reply_ids(greeting) == [NEXT, TOPICS, LANGUAGE]


async def test_a_new_chat_gets_the_language_of_the_country_of_the_number(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    course = Course([make_exercise()], languages=("ru", "en"), default_language="en")
    async with open_whatsapp(course) as wa:
        await wa.text("Hallo", wa_id="79161234567")
        await wa.text("Hello", wa_id="4915112345678")

    assert body_of(sent_messages[0]) == TEXTS["ru"].greeting
    assert body_of(sent_messages[1]) == TEXTS["en"].greeting


async def test_a_greeting_has_no_topics_button_without_areas(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await wa.text("Hallo")

    assert reply_ids(sent_messages[0]) == [NEXT, LANGUAGE]


async def test_an_exercise_with_three_options_has_buttons(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    exercise = make_exercise(distractors=["für", "an"])
    async with open_whatsapp(Course([exercise])) as wa:
        await _start(wa)

    question = sent_messages[-1]
    assert question["interactive"]["type"] == "button"
    assert body_of(question).startswith(f"❓ {exercise.question}")
    assert sorted(reply_titles(question)) == ["an", "auf", "für"]


async def test_an_exercise_with_four_options_has_a_list(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await _start(wa)

    question = sent_messages[-1]
    assert question["interactive"]["type"] == "list"
    assert sorted(reply_titles(question)) == ["an", "auf", "für", "um"]


async def test_an_exercise_without_options_asks_to_type_the_answer(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await _start(wa)

    question = sent_messages[-1]
    assert question["type"] == "text"
    assert body_of(question).endswith(TEXTS["ru"].type_answer)


async def test_long_options_are_numbered_in_the_text(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    exercise = make_exercise(
        answer="auf den Bus warten", distractors=["für den Bus sehr lange warten"]
    )
    async with open_whatsapp(Course([exercise])) as wa:
        await _start(wa)
        question = sent_messages[-1]
        [number] = [
            line.split(".")[0]
            for line in body_of(question).split("\n")
            if line[:1].isdigit() and line.endswith(" auf den Bus warten")
        ]
        await wa.text(number)

    assert question["type"] == "text"
    assert body_of(sent_messages[-1]).startswith(TEXTS["ru"].correct)


async def test_a_tapped_option_is_checked(
    open_whatsapp: OpenWhatsApp,
    sent_messages: list[dict],
    student_identity_store: StudentIdentityStore,
    read_student_record: ReadStudentRecord,
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await _start(wa)
        question = sent_messages[-1]
        answer_id = reply_ids(question)[reply_titles(question).index("auf")]
        await wa.tap(answer_id)

    result = sent_messages[-1]
    assert body_of(result).startswith(TEXTS["ru"].correct)
    assert "warten + Akk" in body_of(result)
    assert reply_ids(result)[0] == NEXT
    student_id = await student_identity_store.resolve_student_id("whatsapp", WA_ID)
    assert student_id is not None
    assert (await read_student_record(student_id))["word_schedule"]


async def test_a_wrong_answer_shows_the_right_one(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await _start(wa)
        await wa.text("für")

    assert body_of(sent_messages[-1]).startswith(TEXTS["ru"].wrong.format(answer="auf"))


async def test_next_shows_the_pending_exercise_again(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    course = Course([make_exercise(word="warten"), make_exercise(word="denken")])
    async with open_whatsapp(course) as wa:
        await _start(wa)
        await wa.tap(NEXT)

    assert body_of(sent_messages[-1]) == body_of(sent_messages[-2])
    assert reply_ids(sent_messages[-1]) == reply_ids(sent_messages[-2])


async def test_an_old_answer_button_shows_the_pending_exercise_again(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await _start(wa)
        await wa.tap("a:000000000000:0")

    assert body_of(sent_messages[-1]) == body_of(sent_messages[-2])


async def test_a_repeated_message_is_handled_once(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await _start(wa)
        answer = wa.make_message(type="text", text={"body": "auf"})
        await wa.post(answer)
        await wa.post(answer)

    results = [m for m in sent_messages if body_of(m).startswith(TEXTS["ru"].correct)]
    assert len(results) == 1


async def test_messages_of_one_chat_are_handled_in_their_order(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await wa.text("Hallo")
        await wa.post(
            wa.make_message(type="text", text={"body": "/start"}),
            wa.make_message(
                type="interactive",
                interactive={"type": "button_reply", "button_reply": {"id": NEXT}},
            ),
            wa.make_message(type="text", text={"body": "auf"}),
        )

    assert body_of(sent_messages[1]) == TEXTS["ru"].greeting
    assert body_of(sent_messages[2]).startswith("❓")
    assert body_of(sent_messages[3]).startswith(TEXTS["ru"].correct)


async def test_a_reaction_is_ignored(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await _start(wa)
        count = len(sent_messages)
        await wa.post(
            wa.make_message(
                type="reaction", reaction={"emoji": "👍", "message_id": "x"}
            )
        )

    assert len(sent_messages) == count


async def test_a_lesson_ends_with_a_summary_and_the_settings(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    words = ["warten", "denken", "achten"]
    course = _course_with_two_areas(
        *(make_exercise(word=word, distractors=[]) for word in words)
    )
    async with open_whatsapp(course) as wa:
        await _start(wa)
        for position in (1, 2, 3):
            assert body_of(sent_messages[-1]).startswith(f"{position}/3 ❓")
            await wa.text("auf")
            if position < 3:
                assert reply_ids(sent_messages[-1]) == [NEXT]
                await wa.tap(NEXT)

    summary = sent_messages[-1]
    assert TEXTS["ru"].lesson_finished.format(correct=3, size=3) in body_of(summary)
    assert reply_ids(summary) == [NEXT, TOPICS, LANGUAGE]
    assert reply_titles(summary)[0] == TEXTS["ru"].btn_next_lesson


async def test_the_language_menu_lists_the_languages_of_the_course(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    course = Course(
        [make_exercise()], languages=("ru", "en", "tr"), default_language="ru"
    )
    async with open_whatsapp(course) as wa:
        await wa.text("Hallo")
        await wa.tap(LANGUAGE)

    menu = sent_messages[-1]
    assert reply_ids(menu) == ["lang:ru", "lang:en", "lang:tr"]
    assert reply_titles(menu) == ["Русский", "English", "Türkçe"]


async def test_a_chosen_language_applies_to_texts_and_explanations(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await wa.text("Hallo")
        await wa.tap("lang:en")
        await wa.tap(NEXT)
        await wa.text("auf")

    assert body_of(sent_messages[1]) == TEXTS["en"].language_set.format(
        language="English"
    )
    assert body_of(sent_messages[2]).endswith(TEXTS["en"].type_answer)
    assert body_of(sent_messages[3]).startswith(TEXTS["en"].correct)
    assert "warten + Acc" in body_of(sent_messages[3])


async def test_a_language_the_course_lacks_is_refused(
    open_whatsapp: OpenWhatsApp,
    sent_messages: list[dict],
    whatsapp_chat_store: WhatsAppChatStore,
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        await wa.text("Hallo")
        await wa.tap("lang:ar")

    chat = await whatsapp_chat_store.get(WA_ID)
    assert chat is not None
    assert chat["language"] == "ru"
    assert reply_ids(sent_messages[-1]) == ["lang:ru", "lang:en"]


async def test_topics_offer_the_areas_and_then_their_groups(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(_course_with_two_areas(make_exercise())) as wa:
        await wa.text("Hallo")
        await wa.tap(TOPICS)
        areas = sent_messages[-1]
        await wa.tap("area:vocabulary:0")

    assert reply_ids(areas) == ["area:grammar:0", "area:vocabulary:0"]
    assert reply_titles(areas) == ["Грамматика", "Лексика"]
    groups = sent_messages[-1]
    assert reply_ids(groups) == ["group:vocabulary:art"]
    assert reply_titles(groups) == ["Искусство"]


async def test_the_empty_selection_shows_its_groups_as_selected(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(_course_with_two_areas(make_exercise())) as wa:
        await wa.text("Hallo")
        await wa.tap("area:grammar:0")

    assert reply_titles(sent_messages[-1]) == ["✅ Тема"]


async def test_a_tapped_group_is_added_and_its_exercises_come(
    open_whatsapp: OpenWhatsApp,
    sent_messages: list[dict],
    whatsapp_chat_store: WhatsAppChatStore,
) -> None:
    course = _course_with_two_areas(
        make_exercise(word="warten", distractors=[]),
        make_exercise(
            word="das Gemälde",
            question="das Gemälde",
            topic="art_meaning",
            answer="painting",
            distractors=[],
        ),
    )
    async with open_whatsapp(course) as wa:
        await wa.text("Hallo")
        await wa.tap("group:vocabulary:art")
        added = sent_messages[-1]
        await wa.tap("group:grammar:verbs")
        await wa.tap(NEXT)

    assert body_of(added).startswith(TEXTS["ru"].group_added.format(group="Искусство"))
    assert reply_ids(added) == ["area:vocabulary:0", NEXT]
    chat = await whatsapp_chat_store.get(WA_ID)
    assert chat is not None
    assert chat["topic_areas"] == ["vocabulary"]
    assert body_of(sent_messages[-1]).startswith("❓ das Gemälde")


async def test_a_deselected_topic_ends_the_pending_exercise(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    course = _course_with_two_areas(
        make_exercise(word="warten", distractors=[]),
        make_exercise(
            word="das Gemälde",
            question="das Gemälde",
            topic="art_meaning",
            answer="painting",
            distractors=[],
        ),
    )
    async with open_whatsapp(course) as wa:
        await _start(wa)
        assert body_of(sent_messages[-1]).startswith("❓ Ich ___ warten.")
        await wa.tap("group:vocabulary:art")
        await wa.tap("group:grammar:verbs")
        await wa.tap(NEXT)

    assert body_of(sent_messages[-1]).startswith("❓ das Gemälde")


async def test_an_area_with_many_groups_has_pages(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    topics = [f"topic_{i}" for i in range(12)]
    course = Course(
        [make_exercise(topic=topic) for topic in topics],
        areas={"grammar": Area(title={"ru": "Грамматика", "en": "Grammar"})},
        topic_groups={
            f"group_{i}": TopicGroup(
                {"ru": f"Группа {i}", "en": f"Group {i}"},
                frozenset({topic}),
                area="grammar",
            )
            for i, topic in enumerate(topics)
        },
    )
    async with open_whatsapp(course) as wa:
        await wa.text("Hallo")
        await wa.tap(TOPICS)
        first = sent_messages[-1]
        await wa.tap("area:grammar:1")

    assert len(reply_ids(first)) == 10
    assert reply_ids(first)[-1] == "area:grammar:1"
    assert reply_ids(sent_messages[-1]) == [
        "group:grammar:group_9",
        "group:grammar:group_10",
        "group:grammar:group_11",
    ]


async def test_a_message_span_records_no_typed_text(
    open_whatsapp: OpenWhatsApp, exporter: InMemorySpanExporter
) -> None:
    async with open_whatsapp(Course([make_exercise(distractors=[])])) as wa:
        await _start(wa)
        await wa.text("geheime Antwort")

    spans = [s for s in exporter.get_finished_spans() if s.name == "whatsapp.message"]
    assert [(s.attributes or {})["whatsapp.action"] for s in spans] == [
        "text",
        NEXT,
        "text",
    ]
    assert (spans[0].attributes or {})["whatsapp.new_chat"] is True
    assert (spans[-1].attributes or {})["whatsapp.message.type"] == "text"
    assert (spans[-1].attributes or {})["whatsapp.language"] == "ru"
    assert all(
        "geheime" not in str(value)
        for span in spans
        for value in (span.attributes or {}).values()
    )


async def test_a_typed_number_is_an_option_itself_when_no_numbers_are_shown(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    exercise = make_exercise(answer="3", distractors=["4", "5"])
    async with open_whatsapp(Course([exercise])) as wa:
        await _start(wa)
        await wa.text("3")

    assert body_of(sent_messages[-1]).startswith(TEXTS["ru"].correct)


async def test_the_last_selected_group_cant_be_removed(
    open_whatsapp: OpenWhatsApp,
    sent_messages: list[dict],
    whatsapp_chat_store: WhatsAppChatStore,
) -> None:
    async with open_whatsapp(_course_with_two_areas(make_exercise())) as wa:
        await wa.text("Hallo")
        await wa.tap("group:grammar:verbs")

    assert body_of(sent_messages[-1]) == TEXTS["ru"].last_group
    chat = await whatsapp_chat_store.get(WA_ID)
    assert chat is not None
    assert "topic_groups" not in chat


async def test_a_page_past_the_end_shows_the_first_page(
    open_whatsapp: OpenWhatsApp, sent_messages: list[dict]
) -> None:
    async with open_whatsapp(_course_with_two_areas(make_exercise())) as wa:
        await wa.text("Hallo")
        await wa.tap("area:grammar:3")

    assert reply_ids(sent_messages[-1]) == ["group:grammar:verbs"]


async def test_a_repeated_message_is_marked_on_its_span(
    open_whatsapp: OpenWhatsApp, exporter: InMemorySpanExporter
) -> None:
    async with open_whatsapp(Course([make_exercise()])) as wa:
        message = wa.make_message(type="text", text={"body": "Hallo"})
        await wa.post(message)
        await wa.post(message)

    spans = [s for s in exporter.get_finished_spans() if s.name == "whatsapp.message"]
    assert [(s.attributes or {}).get("whatsapp.repeated") for s in spans] == [
        None,
        True,
    ]
