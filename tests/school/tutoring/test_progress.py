from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course, Exercise, TopicGroup
from wiederholen.school.tutoring import GroupLevel, LevelProgress, StudentRecord, Tutor


def _entry(repetition_interval: int) -> dict:
    today = datetime.now(UTC).date()
    return {
        "repetition_interval": repetition_interval,
        "due_date": (today + timedelta(days=repetition_interval)).isoformat(),
        "introduced_at": (today - timedelta(days=30)).isoformat(),
    }


def _course(exercises: list[Exercise], **groups: set[str]) -> Course:
    return Course(
        exercises,
        topic_groups={
            group_id: TopicGroup(
                title={"ru": group_id, "en": group_id}, topics=frozenset(topics)
            )
            for group_id, topics in groups.items()
        },
    )


def _verbs(levels: dict[str, list[str]]) -> list[Exercise]:
    return [
        make_exercise(word=word, topic="partizip_ii", level=level)
        for word, level in levels.items()
    ]


def test_progress_does_not_persist_entries_for_unscheduled_topics() -> None:
    exercise = make_exercise(word="warten")
    student_record: dict = {}

    Tutor(Course([exercise]), student_record).progress()

    assert student_record == {}


def test_a_group_without_a_started_pair_isnt_shown() -> None:
    exercises = _verbs({"gehen": ["A1"]})

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), {}).progress()

    assert progress.group_levels == ()


def test_a_group_without_levels_isnt_shown() -> None:
    exercise = make_exercise(word="gehen", topic="partizip_ii")
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(8)}}}

    progress = Tutor(_course([exercise], verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == ()


def test_a_started_group_shows_the_share_of_known_pairs_of_its_lowest_level() -> None:
    exercises = _verbs({"gehen": ["A1"], "sehen": ["A1"], "fahren": ["A2"]})
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(4)},
            "sehen": {"partizip_ii": _entry(2)},
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == (
        GroupLevel(
            group_id="verbs",
            reached_level=None,
            next_level=LevelProgress(level="A1", known_share=0.5),
        ),
    )


def test_a_level_is_reached_when_70_percent_of_its_pairs_are_known() -> None:
    a1_words = [f"a1_{i}" for i in range(10)]
    exercises = _verbs({word: ["A1"] for word in a1_words} | {"fahren": ["A2"]})
    record = {
        "word_schedule": {word: {"partizip_ii": _entry(4)} for word in a1_words[:7]}
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == (
        GroupLevel(
            group_id="verbs",
            reached_level="A1",
            next_level=LevelProgress(level="A2", known_share=0.0),
        ),
    )


def test_a_higher_level_isnt_reached_before_the_lower_one() -> None:
    exercises = _verbs({"gehen": ["A1"], "sehen": ["A1"], "fahren": ["A2"]})
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(0)},
            "fahren": {"partizip_ii": _entry(8)},
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].reached_level is None
    assert progress.group_levels[0].next_level == LevelProgress(
        level="A1", known_share=0.0
    )


def test_a_pair_between_two_levels_belongs_to_the_higher_one() -> None:
    exercises = _verbs({"gehen": ["A1"], "fahren": ["A2", "B1"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(4)}}}

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].reached_level == "A1"
    assert progress.group_levels[0].next_level == LevelProgress(
        level="B1", known_share=0.0
    )


def test_a_group_with_every_level_reached_has_no_next_level() -> None:
    exercises = _verbs({"gehen": ["A1"], "fahren": ["A2"]})
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(4)},
            "fahren": {"partizip_ii": _entry(16)},
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == (
        GroupLevel(group_id="verbs", reached_level="A2", next_level=None),
    )


def test_a_pair_that_a_link_scheduled_doesnt_start_a_group() -> None:
    exercises = _verbs({"gehen": ["A1"]})
    today = datetime.now(UTC).date().isoformat()
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": {"repetition_interval": 0, "due_date": today}}
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == ()


def test_groups_come_in_the_order_of_the_course() -> None:
    verb = make_exercise(word="gehen", topic="partizip_ii", level=["A1"])
    noun = make_exercise(word="Haus", topic="genus", answer="das", level=["A1"])
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(1)},
            "Haus": {"genus": _entry(1)},
        }
    }
    course = _course([verb, noun], nouns={"genus"}, verbs={"partizip_ii"})

    progress = Tutor(course, record).progress()

    assert [level.group_id for level in progress.group_levels] == ["nouns", "verbs"]


def test_a_group_counts_the_pairs_of_all_its_topics() -> None:
    exercises = [
        make_exercise(word="gehen", topic="partizip_ii", level=["A1"]),
        make_exercise(word="gehen", topic="praeteritum", level=["A1"]),
    ]
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(4)}}}

    progress = Tutor(
        _course(exercises, verbs={"partizip_ii", "praeteritum"}), record
    ).progress()

    assert progress.group_levels[0].next_level == LevelProgress(
        level="A1", known_share=0.5
    )


def test_topics_outside_every_group_come_last_as_one_group() -> None:
    verb = make_exercise(word="gehen", topic="partizip_ii", level=["A1"])
    noun = make_exercise(word="Haus", topic="genus", answer="das", level=["A1"])
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(4)},
            "Haus": {"genus": _entry(1)},
        }
    }

    progress = Tutor(_course([verb, noun], verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == (
        GroupLevel(group_id="verbs", reached_level="A1", next_level=None),
        GroupLevel(
            group_id=None,
            reached_level=None,
            next_level=LevelProgress(level="A1", known_share=0.0),
        ),
    )


def test_a_course_without_groups_is_one_group() -> None:
    exercises = _verbs({"gehen": ["A1"], "fahren": ["A2"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(4)}}}

    progress = Tutor(Course(exercises), record).progress()

    assert progress.group_levels == (
        GroupLevel(
            group_id=None,
            reached_level="A1",
            next_level=LevelProgress(level="A2", known_share=0.0),
        ),
    )


def _history(*answers: tuple[int, bool]) -> list:
    # (days ago, is_correct), the oldest first
    today = datetime.now(UTC).date()
    return [
        [(today - timedelta(days=days_ago)).isoformat(), is_correct]
        for days_ago, is_correct in answers
    ]


def _known_share(*histories: list) -> float:
    exercises = _verbs({f"verb{i}": ["A1"] for i in range(len(histories))})
    record = {
        "word_schedule": {
            f"verb{i}": {"partizip_ii": {**_entry(0), "recent_answers": history}}
            for i, history in enumerate(histories)
        }
    }
    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()
    next_level = progress.group_levels[0].next_level
    return 1.0 if next_level is None else next_level.known_share


def test_a_pair_with_right_answers_on_three_days_is_known() -> None:
    assert _known_share(_history((5, True), (3, True), (1, True))) == 1.0


def test_a_pair_with_right_answers_on_fewer_than_three_days_isnt_known() -> None:
    assert _known_share(_history((3, True), (3, True), (1, True))) == 0.0


def test_a_pair_whose_last_answer_is_wrong_isnt_known() -> None:
    history = _history((6, True), (5, True), (4, True), (3, True), (1, False))
    assert _known_share(history) == 0.0


def test_a_pair_stays_known_after_one_slip_and_a_right_answer() -> None:
    history = _history(
        (9, True), (8, True), (6, True), (5, True), (3, True), (2, False), (1, True)
    )
    assert _known_share(history) == 1.0


def test_a_pair_with_less_than_75_percent_right_answers_isnt_known() -> None:
    history = _history((6, True), (5, False), (4, True), (3, False), (1, True))
    assert _known_share(history) == 0.0


def test_a_short_history_falls_back_to_the_interval() -> None:
    exercises = _verbs({"gehen": ["A1"], "sehen": ["A1"]})
    record = {
        "word_schedule": {
            "gehen": {
                "partizip_ii": {**_entry(8), "recent_answers": _history((1, True))}
            },
            "sehen": {
                "partizip_ii": {**_entry(2), "recent_answers": _history((1, True))}
            },
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].next_level == LevelProgress(
        level="A1", known_share=0.5
    )


def test_a_right_retry_on_the_day_of_a_mistake_doesnt_count() -> None:
    history = _history(
        (6, True),
        (5, True),
        (4, True),
        (3, True),
        (2, False),
        (2, True),
        (1, False),
        (1, True),
    )
    assert _known_share(history) == 0.0


def test_a_history_of_fewer_than_three_days_falls_back_to_the_interval() -> None:
    exercises = _verbs({"gehen": ["A1"]})
    history = _history((1, True), (1, True), (0, True))
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": {**_entry(8), "recent_answers": history}}
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].next_level is None


def _known_with(entry: dict) -> bool:
    exercises = _verbs({"gehen": ["A1"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": entry}}}
    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()
    return progress.group_levels[0].next_level is None


def test_a_pair_at_the_known_interval_stays_known_with_early_mistakes() -> None:
    history = _history(
        (9, False), (9, True), (8, False), (8, True), (6, True), (4, True), (1, True)
    )
    assert _known_with({**_entry(8), "recent_answers": history})


def test_todays_mistake_isnt_forgiven_by_its_own_retry() -> None:
    history = _history((5, True), (4, True), (3, True), (0, False), (0, True))
    assert not _known_with({**_entry(1), "recent_answers": history})


def test_a_wrong_first_meeting_doesnt_count() -> None:
    today = datetime.now(UTC).date()
    history = _history(
        (9, False), (9, True), (8, True), (6, True), (2, False), (2, True), (1, True)
    )
    entry = {
        **_entry(1),
        "introduced_at": (today - timedelta(days=9)).isoformat(),
        "recent_answers": history,
    }
    assert _known_with(entry)


def test_a_full_history_ignores_its_oldest_day() -> None:
    # The oldest day kept only its retry, which would count as a right day
    # and make the pair known
    history = _history(
        (8, True),
        (6, False),
        (6, True),
        (5, True),
        (5, True),
        (1, True),
        (1, True),
        (1, True),
    )
    assert len(history) == StudentRecord.RECENT_ANSWERS_KEPT
    assert not _known_with({**_entry(1), "recent_answers": history})


def test_a_mistake_after_a_right_answer_on_the_same_day_counts() -> None:
    history = _history((5, True), (3, True), (1, True), (0, True), (0, False))
    assert not _known_with({**_entry(0), "recent_answers": history})
