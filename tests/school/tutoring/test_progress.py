from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course, Exercise, TopicGroup
from wiederholen.school.tutoring import GroupLevel, StudentRecord, Tutor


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


def test_a_group_without_an_answered_pair_isnt_started() -> None:
    exercises = _verbs({"gehen": ["A1"]})

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), {}).progress()

    assert progress.group_levels == (
        GroupLevel(group_id="verbs", is_started=False, level=None),
    )


def test_a_group_without_levels_isnt_shown() -> None:
    exercise = make_exercise(word="gehen", topic="partizip_ii")
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(8)}}}

    progress = Tutor(_course([exercise], verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels == ()


def _days(*results: bool) -> list:
    # One answer a day, the oldest first, the last one yesterday
    today = datetime.now(UTC).date()
    return [
        [(today - timedelta(days=len(results) - i)).isoformat(), is_correct]
        for i, is_correct in enumerate(results)
    ]


def _answered(
    entry_by_word: dict[str, dict], levels: dict[str, list[str]]
) -> float | None:
    # Pairs without answers, so the minimum of results doesn't depend on the
    # number of pairs
    spare = {f"spare{i}": ["A1"] for i in range(Tutor.GROUP_LEVEL_MIN_RESULTS)}
    exercises = _verbs(spare | levels)
    record = {
        "word_schedule": {
            word: {"partizip_ii": entry} for word, entry in entry_by_word.items()
        }
    }
    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()
    return progress.group_levels[0].level


def _level(results_by_level: dict[tuple[str, ...], list[bool]]) -> float | None:
    # Spreads the results over pairs of 5 days each, so no history is full. A
    # level without results gets one pair that wasn't answered
    entry_by_word: dict[str, dict] = {}
    levels: dict[str, list[str]] = {}
    for level, results in results_by_level.items():
        levels["_".join(level)] = list(level)
        for start in range(0, len(results), 5):
            word = f"{'_'.join(level)}_{start}"
            levels[word] = list(level)
            entry_by_word[word] = {
                **_entry(0),
                "recent_answers": _days(*results[start : start + 5]),
            }
    return _answered(entry_by_word, levels)


def _enough_right_days() -> list[bool]:
    return [True] * Tutor.GROUP_LEVEL_MIN_RESULTS


def test_a_group_with_few_results_has_no_level() -> None:
    results = [True] * (Tutor.GROUP_LEVEL_MIN_RESULTS - 1)

    assert _level({("A1",): results, ("B1",): []}) is None


def test_a_group_has_a_level_with_enough_results() -> None:
    assert _level({("A1",): _enough_right_days(), ("B1",): []}) is not None


def test_right_answers_on_every_level_give_a_high_level() -> None:
    results = [True] * 20

    level = _level({("A1",): results, ("A2",): results, ("B1",): results})

    assert level is not None and level > 0.8


def test_wrong_answers_on_every_level_give_a_low_level() -> None:
    results = [False] * 20

    level = _level({("A1",): results, ("A2",): results, ("B1",): results})

    assert level is not None and level < 0.2


def test_the_same_share_of_right_answers_on_harder_pairs_gives_a_higher_level() -> None:
    three_of_four = [True, True, True, False] * 10
    easy = _level({("A1",): three_of_four, ("B1",): []})
    hard = _level({("A1",): [], ("B1",): three_of_four})

    assert easy is not None and hard is not None
    assert hard > easy


def test_right_answers_on_the_easiest_level_dont_fill_the_bar() -> None:
    level = _level({("A1",): _enough_right_days(), ("A2",): [], ("B1",): []})

    assert level is not None and level <= 1 / 3


def test_wrong_answers_on_the_hardest_level_lower_the_level() -> None:
    results = [False] * Tutor.GROUP_LEVEL_MIN_RESULTS

    level = _level({("A1",): [], ("A2",): [], ("B1",): results})

    assert level is not None and level < 0.5


def test_one_more_result_on_an_easy_level_doesnt_drop_the_level() -> None:
    def small_group_level(a1_days: int) -> float | None:
        exercises = _verbs({"gehen": ["A1"], "sehen": ["A2"], "fahren": ["B1"]})
        histories = {
            "gehen": _days(*[True] * a1_days),
            "sehen": _days(True),
            "fahren": _days(True, True, True, True),
        }
        record = {
            "word_schedule": {
                word: {"partizip_ii": {**_entry(0), "recent_answers": history}}
                for word, history in histories.items()
            }
        }
        progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()
        return progress.group_levels[0].level

    before, after = small_group_level(4), small_group_level(5)

    assert before is not None and after is not None
    assert after >= before


def test_a_group_of_one_level_has_a_level() -> None:
    level = _level({("A1",): _enough_right_days()})

    assert level is not None and level > 0.5


def test_a_pair_between_two_levels_is_harder_than_the_lower_one() -> None:
    results = [True, False] * 20
    lower = _level({("A1",): results, ("A1", "A2"): [], ("B1",): []})
    between = _level({("A1",): [], ("A1", "A2"): results, ("B1",): []})

    assert lower is not None and between is not None
    assert between > lower


def test_a_pair_that_a_link_scheduled_doesnt_start_a_group() -> None:
    exercises = _verbs({"gehen": ["A1"]})
    today = datetime.now(UTC).date().isoformat()
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": {"repetition_interval": 0, "due_date": today}}
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert not progress.group_levels[0].is_started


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

    assert progress.group_levels == (
        GroupLevel(group_id="nouns", is_started=True, level=None),
        GroupLevel(group_id="verbs", is_started=True, level=None),
    )


def test_a_group_counts_the_results_of_all_its_topics() -> None:
    half = Tutor.GROUP_LEVEL_MIN_RESULTS // 2
    history = _days(*[True] * 5)
    exercises = [
        make_exercise(word=f"verb{i}", topic=topic, level=["A1"])
        for i in range(half // 5)
        for topic in ("partizip_ii", "praeteritum")
    ]
    record = {
        "word_schedule": {
            f"verb{i}": {
                topic: {**_entry(0), "recent_answers": history}
                for topic in ("partizip_ii", "praeteritum")
            }
            for i in range(half // 5)
        }
    }

    progress = Tutor(
        _course(exercises, verbs={"partizip_ii", "praeteritum"}), record
    ).progress()

    assert progress.group_levels[0].level is not None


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

    assert [level.group_id for level in progress.group_levels] == ["verbs", None]


def test_a_course_without_groups_is_one_group() -> None:
    exercises = _verbs({"gehen": ["A1"], "fahren": ["A2"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(4)}}}

    progress = Tutor(Course(exercises), record).progress()

    assert progress.group_levels == (
        GroupLevel(group_id=None, is_started=True, level=None),
    )


def _level_of_one_history(
    history: list,
    other_results: int = Tutor.GROUP_LEVEL_MIN_RESULTS - 1,
    **entry: object,
) -> float | None:
    # The pair with the history comes with right results on other pairs, by
    # default one less than a level needs, so the history decides
    filler = [True] * other_results
    entry_by_word: dict[str, dict] = {}
    levels: dict[str, list[str]] = {"gehen": ["A1"], "fahren": ["B1"]}
    for start in range(0, len(filler), 5):
        word = f"filler_{start}"
        levels[word] = ["A1"]
        entry_by_word[word] = {
            **_entry(0),
            "recent_answers": _days(*filler[start : start + 5]),
        }
    entry_by_word["gehen"] = {**_entry(0), **entry, "recent_answers": history}
    return _answered(entry_by_word, levels)


def _history(*answers: tuple[int, bool]) -> list:
    # (days ago, is_correct), the oldest first
    today = datetime.now(UTC).date()
    return [
        [(today - timedelta(days=days_ago)).isoformat(), is_correct]
        for days_ago, is_correct in answers
    ]


def test_a_day_with_several_answers_is_one_result() -> None:
    history = _history((1, True), (1, True))

    level = _level_of_one_history(
        history, other_results=Tutor.GROUP_LEVEL_MIN_RESULTS - 2
    )

    assert level is None


def test_a_right_retry_doesnt_make_up_for_a_mistake() -> None:
    with_retry = _level_of_one_history(_history((1, False), (1, True)))
    wrong = _level_of_one_history(_history((1, False)))

    assert with_retry == wrong


def test_a_mistake_after_a_right_answer_on_the_same_day_counts() -> None:
    right_then_wrong = _level_of_one_history(_history((0, True), (0, False)))
    wrong = _level_of_one_history(_history((0, False)))

    assert right_then_wrong == wrong


def test_the_day_of_the_first_meeting_doesnt_count() -> None:
    today = datetime.now(UTC).date()

    level = _level_of_one_history(
        _history((2, False)), introduced_at=(today - timedelta(days=2)).isoformat()
    )

    assert level is None


def test_a_full_history_ignores_its_oldest_day() -> None:
    # The oldest day may have lost an answer
    history = _history(*((days_ago, True) for days_ago in range(8, 0, -1)))
    assert len(history) == StudentRecord.RECENT_ANSWERS_KEPT

    level = _level_of_one_history(
        history, other_results=Tutor.GROUP_LEVEL_MIN_RESULTS - 8
    )

    assert level is None


def test_a_small_group_needs_fewer_results() -> None:
    exercises = _verbs({"gehen": ["A1"], "sehen": ["A2"]})
    record = {
        "word_schedule": {
            word: {
                "partizip_ii": {**_entry(0), "recent_answers": _days(True, True, True)}
            }
            for word in ("gehen", "sehen")
        }
    }

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].level is not None


def test_a_long_interval_counts_as_right_days_without_a_history() -> None:
    # Interval 8 means right answers on 3 days in a row: 1 to 2, 2 to 4, 4 to 8
    exercises = _verbs({"gehen": ["A1"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(8)}}}

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress()

    assert progress.group_levels[0].level is not None


def test_an_interval_adds_only_the_right_days_its_history_lacks() -> None:
    history = _history((2, True), (1, True))

    level = _level_of_one_history(
        history, other_results=Tutor.GROUP_LEVEL_MIN_RESULTS - 3
    )
    with_interval = _level_of_one_history(
        history,
        other_results=Tutor.GROUP_LEVEL_MIN_RESULTS - 3,
        repetition_interval=8,
    )

    assert level is None
    assert with_interval is not None


def test_one_result_on_a_harder_level_doesnt_move_the_level_much() -> None:
    a1 = _enough_right_days()
    without = _level({("A1",): a1, ("A2",): [], ("B1",): []})
    with_one = _level({("A1",): a1, ("A2",): [], ("B1",): [True]})

    assert without is not None and with_one is not None
    assert with_one - without < 0.1
