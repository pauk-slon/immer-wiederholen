from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course, Exercise, TopicGroup
from wiederholen.school.tutoring import GroupLevel, LevelProgress, Tutor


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
