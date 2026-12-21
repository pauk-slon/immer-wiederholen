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
    AREA_MARK,
    OLD_SELECT_ALL,
    TOGGLE_TOPIC_AREA_PREFIX,
    TOGGLE_TOPIC_GROUP_PREFIX,
    TOPICS_DONE,
)
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN, RU
from wiederholen.school import Course
from wiederholen.school.curriculum import Area, TopicGroup


def _course(*, vocabulary_opt_in: bool = False) -> Course:
    return Course(
        [],
        areas={
            "grammar": Area(title={"ru": "Грамматика", "en": "Grammar"}),
            "vocabulary": Area(
                title={"ru": "Лексика", "en": "Vocabulary"}, opt_in=vocabulary_opt_in
            ),
        },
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
            "art": TopicGroup(
                title={"ru": "Искусство", "en": "Art"},
                topics=frozenset({"art_meaning"}),
                area="vocabulary",
            ),
        },
    )


def _area(title: str, *, checked: bool, count: str = "") -> str:
    mark = "✅" if checked else "⬜"
    text = f"{title} · {count}" if count else RU.btn_topics_area.format(title=title)
    return f"{mark} {AREA_MARK} {text}"


def _button_texts(markup: InlineKeyboardMarkup) -> list[str]:
    return [button.text for row in markup.inline_keyboard for button in row]


def _edited_buttons(requests: list) -> list[str]:
    [edit] = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    return _button_texts(edit.reply_markup)


async def _stored(state: FSMContext) -> tuple[list[str], list[str]]:
    data = await state.get_data()
    return data.get("topic_areas", []), data.get("topic_groups", [])


async def test_checks_every_group_by_default(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/topics", course=_course())

    assert len(requests) == 1
    assert requests[0].text == RU.topics_prompt
    assert _button_texts(requests[0].reply_markup) == [
        _area("Грамматика", checked=True),
        "✅ Формы глаголов",
        "✅ Падежи",
        _area("Лексика", checked=True),
        "✅ Искусство",
        RU.btn_topics_done,
    ]
    assert button_styles(requests[0]) == [None] * 5 + [RECOMMENDED]


async def test_the_empty_selection_leaves_out_an_opt_in_area(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/topics", course=_course(vocabulary_opt_in=True))

    assert _button_texts(requests[0].reply_markup)[3:5] == [
        _area("Лексика", checked=False),
        "⬜ Искусство",
    ]


async def test_marks_selected_groups_and_counts_them_in_their_area(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(topic_groups=["cases"], language="en")

    requests = await feed_message("/topics", course=_course())

    assert requests[0].text == EN.topics_prompt
    assert _button_texts(requests[0].reply_markup) == [
        f"⬜ {AREA_MARK} Grammar · 1/2",
        "⬜ Verb forms",
        "✅ Cases",
        f"⬜ {AREA_MARK} {EN.btn_topics_area.format(title='Vocabulary')}",
        "⬜ Art",
        EN.btn_topics_done,
    ]


async def test_a_stored_area_includes_all_its_groups(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(topic_areas=["vocabulary"])

    requests = await feed_message("/topics", course=_course())

    assert _button_texts(requests[0].reply_markup)[:5] == [
        _area("Грамматика", checked=False),
        "⬜ Формы глаголов",
        "⬜ Падежи",
        _area("Лексика", checked=True),
        "✅ Искусство",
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


async def test_unchecking_a_group_of_the_empty_selection_keeps_the_others(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course()
    )

    assert await _stored(state) == (["vocabulary"], ["verb_forms"])
    assert _edited_buttons(requests) == [
        _area("Грамматика", checked=False, count="1/2"),
        "✅ Формы глаголов",
        "⬜ Падежи",
        _area("Лексика", checked=True),
        "✅ Искусство",
        RU.btn_topics_done,
    ]


async def test_toggling_a_selected_group_deselects_it(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases", "verb_forms"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert await _stored(state) == ([], ["verb_forms"])


async def test_unchecking_a_group_of_a_stored_area_stores_its_other_groups(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_areas=["grammar"], topic_groups=["art"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert await _stored(state) == (["vocabulary"], ["verb_forms"])


async def test_checking_the_last_group_of_an_area_stores_the_area(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["verb_forms"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert await _stored(state) == (["grammar"], [])


async def test_toggling_drops_groups_the_course_no_longer_has(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    # Only unknown ids give the empty selection, so the tap unchecks a group
    await state.update_data(topic_areas=["removed_area"], topic_groups=["removed"])

    await feed_callback_query(f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course())

    assert await _stored(state) == (["vocabulary"], ["verb_forms"])


async def test_toggling_an_unknown_group_selects_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}removed_group", course=_course()
    )

    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert await _stored(state) == ([], [])


async def test_the_last_checked_group_stays_checked(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}cases", course=_course()
    )

    assert await _stored(state) == ([], ["cases"])
    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    [answer] = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert answer.text == RU.topics_keep_one


async def test_selecting_every_group_stores_the_empty_selection(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases", "art"])

    await feed_callback_query(
        f"{TOGGLE_TOPIC_GROUP_PREFIX}verb_forms", course=_course()
    )

    assert await _stored(state) == ([], [])


async def test_selecting_an_opt_in_area_stores_it(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_AREA_PREFIX}vocabulary", course=_course(vocabulary_opt_in=True)
    )

    assert await _stored(state) == (["grammar", "vocabulary"], [])
    assert _edited_buttons(requests)[3:5] == [
        _area("Лексика", checked=True),
        "✅ Искусство",
    ]


async def test_unchecking_an_area_unchecks_its_groups(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_AREA_PREFIX}grammar", course=_course()
    )

    assert await _stored(state) == (["vocabulary"], [])
    assert _edited_buttons(requests)[:3] == [
        _area("Грамматика", checked=False),
        "⬜ Формы глаголов",
        "⬜ Падежи",
    ]


async def test_checking_a_partly_checked_area_checks_all_its_groups(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    await feed_callback_query(f"{TOGGLE_TOPIC_AREA_PREFIX}grammar", course=_course())

    assert await _stored(state) == (["grammar"], [])


async def test_the_only_checked_area_stays_checked(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_areas=["grammar"])

    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_AREA_PREFIX}grammar", course=_course()
    )

    assert await _stored(state) == (["grammar"], [])
    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    [answer] = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert answer.text == RU.topics_keep_one_area


async def test_the_only_area_of_a_course_stays_checked(
    feed_callback_query: FeedCallbackQuery,
) -> None:
    course = _course()
    course = Course(
        [],
        areas={"grammar": course.areas["grammar"]},
        topic_groups={"cases": course.topic_groups["cases"]},
    )

    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_AREA_PREFIX}grammar", course=course
    )

    [answer] = [r for r in requests if isinstance(r, AnswerCallbackQuery)]
    assert answer.text == RU.topics_keep_one


async def test_an_old_all_topics_button_shows_the_current_buttons(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_groups=["cases"])

    requests = await feed_callback_query(OLD_SELECT_ALL, course=_course())

    assert _edited_buttons(requests)[:3] == [
        _area("Грамматика", checked=False, count="1/2"),
        "⬜ Формы глаголов",
        "✅ Падежи",
    ]
    assert await _stored(state) == ([], ["cases"])


async def test_toggling_an_unknown_area_selects_nothing(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    requests = await feed_callback_query(
        f"{TOGGLE_TOPIC_AREA_PREFIX}removed_area", course=_course()
    )

    assert not [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert await _stored(state) == ([], [])


async def test_done_names_a_whole_area_and_the_single_groups(
    state: FSMContext, feed_callback_query: FeedCallbackQuery
) -> None:
    await state.update_data(topic_areas=["vocabulary"], topic_groups=["cases"])

    requests = await feed_callback_query(TOPICS_DONE, course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert len(edits) == 1
    whole = RU.topics_selected_area.format(title="Лексика")
    assert edits[0].text == RU.topics_selected.format(topics=f"Падежи, {whole}")
    assert [
        (button.text, button.callback_data)
        for row in edits[0].reply_markup.inline_keyboard
        for button in row
    ] == [(RU.btn_continue, NEXT_EXERCISE)]
    assert (await state.get_data())["last_buttoned_message_id"] is not None


async def test_done_with_every_group_says_every_topic_is_included(
    feed_callback_query: FeedCallbackQuery,
) -> None:
    requests = await feed_callback_query(TOPICS_DONE, course=_course())

    edits = [r for r in requests if isinstance(r, EditMessageText)]
    assert edits[0].text == RU.topics_all_selected


async def test_done_without_a_selection_names_the_empty_selection(
    feed_callback_query: FeedCallbackQuery,
) -> None:
    requests = await feed_callback_query(
        TOPICS_DONE, course=_course(vocabulary_opt_in=True)
    )

    edits = [r for r in requests if isinstance(r, EditMessageText)]
    whole = RU.topics_selected_area.format(title="Грамматика")
    assert edits[0].text == RU.topics_selected.format(topics=whole)
