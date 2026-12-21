from dataclasses import replace
from datetime import UTC, datetime, timedelta

from aiogram.fsm.context import FSMContext
from aiogram.methods import EditMessageReplyMarkup
from aiogram.types import InlineKeyboardMarkup

from tests.plugins.aiogram import FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import SeedStudentRecord
from wiederholen.bot.commands.progress import FEW_ANSWERS, NOT_STARTED
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN, RU, Locale, format_count
from wiederholen.school import Course, StudentID, Tutor
from wiederholen.school.curriculum import Area, TopicGroup

_AREAS = {"grammar": Area(title={"ru": "Грамматика", "en": "Grammar"})}


def _without_levels(locale: Locale, **counts: int) -> str:
    return f"{locale.progress_title}\n\n{locale.progress_today.format(**counts)}"


async def test_defaults_to_ru(feed_message: FeedMessage) -> None:
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    requests = await feed_message("/progress", course=Course(exercises))

    assert len(requests) == 1
    assert requests[0].text == _without_levels(RU, answered_count=0, correct_today=0)


async def test_responds_in_current_language(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    exercises = [make_exercise(word="warten")]
    requests = await feed_message("/progress", course=Course(exercises))

    assert len(requests) == 1
    assert requests[0].text == _without_levels(EN, answered_count=0, correct_today=0)


async def test_shows_the_level_of_each_started_group(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    today = datetime.now(UTC).date()
    verbs = [f"verb{i}" for i in range(2 * Tutor.GROUP_LEVEL_MIN_PAIRS)]
    course = Course(
        [
            *(
                make_exercise(word=word, topic="partizip_ii", level=["A1"])
                for word in verbs
            ),
            make_exercise(word="fahren", topic="partizip_ii", level=["B1"]),
            make_exercise(word="Haus", topic="genus", answer="das", level=["A1"]),
            make_exercise(word="mit", topic="dativ", answer="mit", level=["A1"]),
        ],
        areas=_AREAS,
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "Формы глаголов", "en": "Verb forms"},
                topics=frozenset({"partizip_ii"}),
                area="grammar",
            ),
            "nouns": TopicGroup(
                title={"ru": "Существительные", "en": "Nouns"},
                topics=frozenset({"genus"}),
                area="grammar",
            ),
            "prepositions": TopicGroup(
                title={"ru": "Предлоги", "en": "Prepositions"},
                topics=frozenset({"dativ"}),
                area="grammar",
            ),
        },
    )
    entry = {
        "repetition_interval": 1,
        "due_date": today.isoformat(),
        "introduced_at": (today - timedelta(days=30)).isoformat(),
        "recent_answers": [[(today - timedelta(days=1)).isoformat(), True]],
    }
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                **{word: {"partizip_ii": entry} for word in verbs},
                # Without a history, an interval of 1 doesn't tell the state
                "Haus": {"genus": {**entry, "recent_answers": []}},
            }
        },
    )

    requests = await feed_message("/progress", course=course)

    assert len(requests) == 1
    assert requests[0].text == (
        f"{RU.progress_title}\n\n"
        f"{RU.progress_levels_title}\n"
        "Формы глаголов: 33\n"
        f"Существительные: {FEW_ANSWERS}\n"
        f"Предлоги: {NOT_STARTED}\n"
        f"<i>{NOT_STARTED} — {RU.progress_not_started}</i>\n"
        f"<i>{FEW_ANSWERS} — {RU.progress_few_answers}</i>\n\n"
        f"{RU.progress_today.format(answered_count=0, correct_today=0)}"
    )


async def test_reflects_todays_answer_count(
    state: FSMContext,
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    exercise = make_exercise(word="warten")
    today = datetime.now(UTC).date().isoformat()
    student_record = {"today_answers": {"date": today, "answered": 12, "correct": 9}}
    await seed_student_record(student_id, student_record)

    requests = await feed_message("/progress", course=Course([exercise]))

    assert len(requests) == 1
    assert requests[0].text == _without_levels(RU, answered_count=12, correct_today=9)


async def test_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/progress", course=Course([]))

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77
    # A new button — the progress message's own — takes its place, rather
    # than leaving nothing tracked.
    data = await state.get_data()
    assert data["last_buttoned_message_id"] is not None


async def test_offers_a_next_exercise_button(feed_message: FeedMessage) -> None:
    requests = await feed_message("/progress", course=Course([]))

    assert len(requests) == 1
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        (btn.text, btn.callback_data)
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert buttons == [(RU.btn_continue, NEXT_EXERCISE)]


async def test_next_exercise_button_is_remembered_for_later_cleanup(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await feed_message("/progress", course=Course([]))

    data = await state.get_data()
    assert data["last_buttoned_message_id"] is not None


async def test_reflects_the_streak(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    answered_at = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    await seed_student_record(
        student_id,
        {
            "last_exercise": {"answered_at": answered_at},
            "streak": {"days": 2, "counted_at": answered_at},
        },
    )

    requests = await feed_message("/progress", course=Course([make_exercise()]))

    assert len(requests) == 1
    today = RU.progress_today.format(answered_count=0, correct_today=0)
    streak_line = RU.streak_text.format(days=format_count(2, "days", "ru"))
    assert requests[0].text == f"{RU.progress_title}\n\n{today}\n{streak_line}"


async def test_leaves_out_the_topics_outside_every_group(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    today = datetime.now(UTC).date()
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 1,
                        "due_date": (today + timedelta(days=1)).isoformat(),
                        "introduced_at": today.isoformat(),
                    }
                }
            }
        },
    )

    requests = await feed_message(
        "/progress", course=Course([make_exercise(level=["A1"])])
    )

    answered_today = RU.progress_today.format(answered_count=0, correct_today=0)
    assert requests[0].text == f"{RU.progress_title}\n\n{answered_today}"


async def test_escapes_the_title_of_a_group(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    course = Course(
        [make_exercise(word="gehen", topic="partizip_ii", level=["A1"])],
        areas=_AREAS,
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "Verben <A&B>", "en": "Verbs"},
                topics=frozenset({"partizip_ii"}),
                area="grammar",
            )
        },
    )

    requests = await feed_message("/progress", course=course)

    assert f"Verben &lt;A&amp;B&gt;: {NOT_STARTED}" in requests[0].text
    assert FEW_ANSWERS not in requests[0].text


def _course_with_vocabulary(*, opt_in: bool) -> Course:
    return Course(
        [
            make_exercise(word="gehen", topic="partizip_ii", level=["A1"]),
            make_exercise(word="das Gemälde", topic="art_meaning", level=["A2"]),
        ],
        areas={
            "grammar": Area(title={"ru": "Грамматика", "en": "Grammar"}),
            "vocabulary": Area(
                title={"ru": "Лексика <A&B>", "en": "Vocabulary"}, opt_in=opt_in
            ),
        },
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "Формы глаголов", "en": "Verb forms"},
                topics=frozenset({"partizip_ii"}),
                area="grammar",
            ),
            "art": TopicGroup(
                title={"ru": "Искусство", "en": "Art"},
                topics=frozenset({"art_meaning"}),
                area="vocabulary",
            ),
        },
    )


def _levels_blocks(text: str) -> str:
    # Everything between the title and today's answers
    return "\n\n".join(text.split("\n\n")[1:-1])


async def test_puts_the_groups_under_the_headings_of_their_areas(
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=False)
    )

    assert _levels_blocks(requests[0].text) == (
        f"{RU.progress_levels_title}\n"
        "<b>Грамматика</b>\n"
        f"Формы глаголов: {NOT_STARTED}\n\n"
        "<b>Лексика &lt;A&amp;B&gt;</b>\n"
        f"Искусство: {NOT_STARTED}\n\n"
        f"<i>{NOT_STARTED} — {RU.progress_not_started}</i>"
    )


async def test_one_shown_area_gets_no_heading(feed_message: FeedMessage) -> None:
    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=True)
    )

    assert _levels_blocks(requests[0].text) == (
        f"{RU.progress_levels_title}\n"
        f"Формы глаголов: {NOT_STARTED}\n"
        f"<i>{NOT_STARTED} — {RU.progress_not_started}</i>"
    )


async def test_shows_a_selected_group_of_an_opt_in_area(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(topic_groups=["art"])

    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=True)
    )

    assert "<b>Лексика &lt;A&amp;B&gt;</b>\nИскусство:" in requests[0].text


def _answered_yesterday() -> dict:
    today = datetime.now(UTC).date()
    return {
        "repetition_interval": 1,
        "due_date": today.isoformat(),
        "introduced_at": (today - timedelta(days=30)).isoformat(),
        "recent_answers": [[(today - timedelta(days=1)).isoformat(), True]],
    }


async def test_areas_without_a_legend_end_with_the_last_group(
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await seed_student_record(
        student_id,
        {
            "word_schedule": {
                "gehen": {"partizip_ii": _answered_yesterday()},
                "das Gemälde": {"art_meaning": _answered_yesterday()},
            }
        },
    )

    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=False)
    )

    blocks = _levels_blocks(requests[0].text).split("\n\n")
    assert len(blocks) == 2
    assert blocks[1].startswith("<b>Лексика &lt;A&amp;B&gt;</b>\nИскусство: ")
    assert "\n" not in blocks[1].removeprefix("<b>Лексика &lt;A&amp;B&gt;</b>\n")


async def test_keeps_a_started_group_of_an_opt_in_area_after_deselecting(
    state: FSMContext,
    feed_message: FeedMessage,
    seed_student_record: SeedStudentRecord,
    student_id: StudentID,
) -> None:
    await state.update_data(topic_groups=["verbs"])
    await seed_student_record(
        student_id,
        {"word_schedule": {"das Gemälde": {"art_meaning": _answered_yesterday()}}},
    )

    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=True)
    )

    assert "<b>Лексика &lt;A&amp;B&gt;</b>\nИскусство:" in requests[0].text


async def test_shows_the_groups_of_a_selected_opt_in_area(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(topic_areas=["vocabulary"])

    requests = await feed_message(
        "/progress", course=_course_with_vocabulary(opt_in=True)
    )

    assert "<b>Лексика &lt;A&amp;B&gt;</b>\nИскусство:" in requests[0].text


async def test_an_area_of_hidden_scores_leaves_one_area_without_a_heading(
    feed_message: FeedMessage,
) -> None:
    course = _course_with_vocabulary(opt_in=False)
    course = replace(
        course,
        topic_groups={
            **course.topic_groups,
            "art": replace(course.topic_groups["art"], hide_score=True),
        },
    )

    requests = await feed_message("/progress", course=course)

    assert _levels_blocks(requests[0].text) == (
        f"{RU.progress_levels_title}\n"
        f"Формы глаголов: {NOT_STARTED}\n"
        f"<i>{NOT_STARTED} — {RU.progress_not_started}</i>"
    )
