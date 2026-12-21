from aiogram.fsm.context import FSMContext
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageReplyMarkup,
    EditMessageText,
)
from aiogram.types import InlineKeyboardMarkup

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage, button_styles
from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.topics import (
    SELECT_ALL_TOPIC_GROUPS,
    TOGGLE_TOPIC_GROUP_PREFIX,
    TOPICS_DONE,
)
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN, RU
from wiederholen.school import Course
from wiederholen.school.curriculum import TopicGroup


def _course() -> Course:
    return Course(
        [],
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


def _button_texts(markup: InlineKeyboardMarkup) -> list[str]:
    return [button.text for row in markup.inline_keyboard for button in row]


async def test_checks_every_group_by_default(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/topics", course=_course())

    assert len(requests) == 1
    assert requests[0].text == RU.topics_prompt
    assert _button_texts(requests[0].reply_markup) == [
        f"✅ {RU.btn_topics_all}",
        "✅ Формы глаголов",
        "✅ Падежи",
        RU.btn_topics_done,
    ]
    assert button_styles(requests[0]) == [None, None, None, RECOMMENDED]


async def test_marks_selected_groups(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(topic_groups=["cases"], language="en")

    requests = await feed_message("/topics", course=_course())

    assert requests[0].text == EN.topics_prompt
    assert _button_texts(requests[0].reply_markup) == [
        f"⬜ {EN.btn_topics_all}",
        "⬜ Verb forms",
        "✅ Cases",
        EN.btn_topics_done,
    ]


async def test_says_unavailable_when_the_course_has_no_groups(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/topics", course=Course([]))

    assert len(requests) == 1
    assert requests[0].text == RU.topics_unavailable


async def test_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/topics", course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77


async def test_unchecking_a_group_of_all_topics_keeps_the_others(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course()
    )

    assert (await state.get_data())["topic_groups"] == ["verb_forms"]
    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert _button_texts(edits[0].reply_markup) == [
        f"⬜ {RU.btn_topics_all}",
        "✅ Формы глаголов",
        "⬜ Падежи",
        RU.btn_topics_done,
    ]


async def test_toggling_a_selected_group_deselects_it(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases", "verb_forms"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert (await state.get_data())["topic_groups"] == ["verb_forms"]


async def test_toggling_drops_groups_the_course_no_longer_has(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    # Only unknown groups give every topic, so the tap unchecks one of them
    await state.update_data(topic_groups=["removed_group"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert (await state.get_data())["topic_groups"] == ["verb_forms"]


async def test_toggling_an_unknown_group_selects_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}removed_group", course=_course()
    )

    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert (await state.get_data()).get("topic_groups") is None


async def test_done_summarizes_selected_groups_in_course_order(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases", "verb_forms"])

    requests = await feed_callback_query(TOPICS_DONE, course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert len(edits) == 1
    assert edits[0].text == RU.topics_selected.format(topics="Формы глаголов, Падежи")
    assert [
        (button.text, button.callback_data)
        for row in edits[0].reply_markup.inline_keyboard
        for button in row
    ] == [(RU.btn_continue, NEXT_EXERCISE)]
    assert (await state.get_data())["last_buttoned_message_id"] is not None


async def test_done_without_a_selection_says_every_topic_is_included(
    feed_callback_query: FeedCallbackQuery,
) -> None:
    requests = await feed_callback_query(TOPICS_DONE, course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert edits[0].text == RU.topics_all_selected


async def test_all_topics_clears_the_selection(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    requests = await feed_callback_query(SELECT_ALL_TOPIC_GROUPS, course=_course())

    assert (await state.get_data())["topic_groups"] == []
    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert _button_texts(edits[0].reply_markup) == [
        f"✅ {RU.btn_topics_all}",
        "✅ Формы глаголов",
        "✅ Падежи",
        RU.btn_topics_done,
    ]


async def test_all_topics_without_a_selection_changes_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    # Telegram refuses an edit that doesn't change the message
    requests = await feed_callback_query(SELECT_ALL_TOPIC_GROUPS, course=_course())

    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert (await state.get_data()).get("topic_groups") is None


async def test_the_last_checked_group_stays_checked(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course()
    )

    assert (await state.get_data())["topic_groups"] == ["cases"]
    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    [answer] = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert answer.text == RU.topics_keep_one


async def test_selecting_every_group_checks_all_topics(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}verb_forms", course=_course()
    )

    assert (await state.get_data())["topic_groups"] == []
    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert _button_texts(edits[0].reply_markup) == [
        f"✅ {RU.btn_topics_all}",
        "✅ Формы глаголов",
        "✅ Падежи",
        RU.btn_topics_done,
    ]
