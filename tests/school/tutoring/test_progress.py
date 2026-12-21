from datetime import UTC, datetime, timedelta
from typing import Final

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Area, Course, Exercise, TopicGroup
from wiederholen.school.tutoring import GroupLevel, StudentRecord, Tutor

_AREAS = {"grammar": Area(title={"ru": "Грамматика", "en": "Grammar"})}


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
        areas=_AREAS,
        topic_groups={
            group_id: TopicGroup(
                title={"ru": group_id, "en": group_id},
                topics=frozenset(topics),
                area="grammar",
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

    Tutor(Course([exercise]), student_record).progress(selected_groups=())

    assert student_record == {}


def test_a_group_without_an_answered_pair_isnt_started() -> None:
    exercises = _verbs({"gehen": ["A1"]})

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), {}).progress(
        selected_groups=()
    )

    assert progress.group_levels == (
        GroupLevel(group_id="verbs", is_started=False, level=None),
    )


def test_a_group_that_hides_its_score_isnt_shown() -> None:
    verb = make_exercise(word="gehen", topic="partizip_ii", level=["A1"])
    noun = make_exercise(word="Haus", topic="genus", answer="das", level=["A1"])
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(1)}}}
    course = Course(
        [verb, noun],
        areas=_AREAS,
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "verbs", "en": "verbs"},
                topics=frozenset({"partizip_ii"}),
                hide_score=True,
                area="grammar",
            ),
            "nouns": TopicGroup(
                title={"ru": "nouns", "en": "nouns"},
                topics=frozenset({"genus"}),
                area="grammar",
            ),
        },
    )

    progress = Tutor(course, record).progress(selected_groups=())

    assert progress.group_levels == (
        GroupLevel(group_id="nouns", is_started=False, level=None),
    )


def _course_with_vocabulary(exercises: list[Exercise]) -> Course:
    return Course(
        exercises,
        areas={
            **_AREAS,
            "vocabulary": Area(
                title={"ru": "Лексика", "en": "Vocabulary"}, opt_in=True
            ),
        },
        topic_groups={
            "verbs": TopicGroup(
                title={"ru": "verbs", "en": "verbs"},
                topics=frozenset({"partizip_ii"}),
                area="grammar",
            ),
            "art": TopicGroup(
                title={"ru": "art", "en": "art"},
                topics=frozenset({"art_meaning"}),
                area="vocabulary",
            ),
        },
    )


_VOCABULARY_EXERCISES: Final = [
    make_exercise(word="gehen", topic="partizip_ii", level=["A1"]),
    make_exercise(word="das Gemälde", topic="art_meaning", level=["A2"]),
]


def test_a_group_of_an_opt_in_area_isnt_shown_untouched() -> None:
    progress = Tutor(_course_with_vocabulary(_VOCABULARY_EXERCISES), {}).progress(
        selected_groups=()
    )

    assert [level.group_id for level in progress.group_levels] == ["verbs"]


def test_a_selected_group_of_an_opt_in_area_is_shown() -> None:
    progress = Tutor(_course_with_vocabulary(_VOCABULARY_EXERCISES), {}).progress(
        selected_groups=["art"]
    )

    assert [level.group_id for level in progress.group_levels] == ["verbs", "art"]


def test_a_started_group_of_an_opt_in_area_is_shown_unselected() -> None:
    record = {"word_schedule": {"das Gemälde": {"art_meaning": _entry(1)}}}

    progress = Tutor(_course_with_vocabulary(_VOCABULARY_EXERCISES), record).progress(
        selected_groups=()
    )

    assert [level.group_id for level in progress.group_levels] == ["verbs", "art"]


def test_a_group_without_levels_isnt_shown() -> None:
    exercise = make_exercise(word="gehen", topic="partizip_ii")
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(8)}}}

    progress = Tutor(_course([exercise], verbs={"partizip_ii"}), record).progress(
        selected_groups=()
    )

    assert progress.group_levels == ()


def _history(*answers: tuple[int, bool]) -> list:
    # (days ago, is_correct), the oldest first
    today = datetime.now(UTC).date()
    return [
        [(today - timedelta(days=days_ago)).isoformat(), is_correct]
        for days_ago, is_correct in answers
    ]


def _group_level(
    entry_by_word: dict[str, dict], levels: dict[str, list[str]]
) -> float | None:
    # Pairs without answers, so the group needs GROUP_LEVEL_MIN_PAIRS
    spare = {f"spare{i}": ["A1"] for i in range(2 * Tutor.GROUP_LEVEL_MIN_PAIRS)}
    exercises = _verbs(spare | levels)
    record = {
        "word_schedule": {
            word: {"partizip_ii": entry} for word, entry in entry_by_word.items()
        }
    }
    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress(
        selected_groups=()
    )
    return progress.group_levels[0].level


_CONFIRMED = {
    **_entry(4),
    "recent_answers": _history((9, True), (5, True), (1, True)),
}
_GUESSED = {**_entry(0), "recent_answers": _history((0, True))}
_WRONG = {**_entry(0), "recent_answers": _history((1, False))}


def _level(results_by_level: dict[tuple[str, ...], list[bool]]) -> float | None:
    # One pair for each result, answered yesterday, a right one confirmed. A
    # level without results gets one pair that wasn't answered
    entry_by_word: dict[str, dict] = {}
    levels: dict[str, list[str]] = {}
    for level, results in results_by_level.items():
        name = "_".join(level)
        levels[name] = list(level)
        for i, is_correct in enumerate(results):
            levels[f"{name}_{i}"] = list(level)
            entry_by_word[f"{name}_{i}"] = {
                **_entry(4 if is_correct else 0),
                "recent_answers": _history(
                    (9, is_correct), (5, is_correct), (1, is_correct)
                ),
            }
    return _group_level(entry_by_word, levels)


def test_a_group_with_too_few_answered_pairs_has_no_level() -> None:
    results = [True] * (Tutor.GROUP_LEVEL_MIN_PAIRS - 1)

    assert _level({("A1",): results, ("B1",): []}) is None


def test_a_group_has_a_level_with_enough_answered_pairs() -> None:
    results = [True] * Tutor.GROUP_LEVEL_MIN_PAIRS

    assert _level({("A1",): results, ("B1",): []}) is not None


def test_a_small_group_needs_half_of_its_pairs() -> None:
    exercises = _verbs({f"verb{i}": ["A1"] for i in range(8)})

    def level_with(answered: int) -> float | None:
        record = {
            "word_schedule": {
                f"verb{i}": {"partizip_ii": _entry(2)} for i in range(answered)
            }
        }
        progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress(
            selected_groups=()
        )
        return progress.group_levels[0].level

    assert level_with(3) is None
    assert level_with(4) is not None


def test_right_answers_on_every_level_give_a_high_level() -> None:
    results = [True] * 10

    level = _level({("A1",): results, ("A2",): results, ("B1",): results})

    assert level is not None and level > 0.8


def test_wrong_answers_on_every_level_give_a_low_level() -> None:
    results = [False] * 10

    level = _level({("A1",): results, ("A2",): results, ("B1",): results})

    assert level is not None and level < 0.2


def test_the_same_share_of_right_answers_on_harder_pairs_gives_a_higher_level() -> None:
    three_of_four = [True, True, True, False] * 3
    easy = _level({("A1",): three_of_four, ("B1",): []})
    hard = _level({("A1",): [], ("B1",): three_of_four})

    assert easy is not None and hard is not None
    assert hard > easy


def test_right_answers_on_the_easiest_level_dont_fill_the_bar() -> None:
    level = _level({("A1",): [True] * 10, ("A2",): [], ("B1",): []})

    assert level is not None and level <= 1 / 3


def test_wrong_answers_on_the_hardest_level_lower_the_level() -> None:
    level = _level({("A1",): [], ("A2",): [], ("B1",): [False] * 10})

    assert level is not None and level < 0.5


def test_a_pair_between_two_levels_is_harder_than_the_lower_one() -> None:
    results = [True, False] * 5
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

    progress = Tutor(_course(exercises, verbs={"partizip_ii"}), record).progress(
        selected_groups=()
    )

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

    progress = Tutor(course, record).progress(selected_groups=())

    assert progress.group_levels == (
        GroupLevel(group_id="nouns", is_started=True, level=None),
        GroupLevel(group_id="verbs", is_started=True, level=None),
    )


def test_a_group_counts_the_pairs_of_all_its_topics() -> None:
    topics = ("partizip_ii", "praeteritum")
    exercises = [
        make_exercise(word=f"verb{i}", topic=topic, level=["A1"])
        for i in range(Tutor.GROUP_LEVEL_MIN_PAIRS)
        for topic in topics
    ]
    known = {**_entry(0), "recent_answers": _history((1, True))}
    words = range(Tutor.GROUP_LEVEL_MIN_PAIRS)
    record = {"word_schedule": {f"verb{i}": {topics[i % 2]: known} for i in words}}

    progress = Tutor(_course(exercises, verbs=set(topics)), record).progress(
        selected_groups=()
    )

    assert progress.group_levels[0].level is not None


def test_topics_outside_every_group_arent_shown() -> None:
    verb = make_exercise(word="gehen", topic="partizip_ii", level=["A1"])
    noun = make_exercise(word="Haus", topic="genus", answer="das", level=["A1"])
    record = {
        "word_schedule": {
            "gehen": {"partizip_ii": _entry(4)},
            "Haus": {"genus": _entry(1)},
        }
    }

    progress = Tutor(_course([verb, noun], verbs={"partizip_ii"}), record).progress(
        selected_groups=()
    )

    assert [level.group_id for level in progress.group_levels] == ["verbs"]


def test_a_course_without_groups_has_no_levels() -> None:
    exercises = _verbs({"gehen": ["A1"], "fahren": ["A2"]})
    record = {"word_schedule": {"gehen": {"partizip_ii": _entry(1)}}}

    progress = Tutor(Course(exercises), record).progress(selected_groups=())

    assert progress.group_levels == ()


def _level_of_one_pair(entry: dict) -> float | None:
    # The pair comes with one known pair too few on other pairs, so its state
    # decides whether the group has a level, and which level
    entry_by_word: dict[str, dict] = {
        f"filler{i}": {**_entry(0), "recent_answers": _history((1, True))}
        for i in range(Tutor.GROUP_LEVEL_MIN_PAIRS - 1)
    }
    entry_by_word["gehen"] = entry
    levels = {word: ["A1"] for word in entry_by_word} | {"fahren": ["B1"]}
    return _group_level(entry_by_word, levels)


def _with_history(*answers: tuple[int, bool], **entry: object) -> dict:
    return {**_entry(0), **entry, "recent_answers": _history(*answers)}


def test_a_pair_counts_by_its_last_day() -> None:
    wrong = _level_of_one_pair(_with_history((0, False)))
    right = _level_of_one_pair(_with_history((0, True)))

    assert wrong is not None and right is not None
    assert _level_of_one_pair(_with_history((3, True), (0, False))) == wrong
    assert _level_of_one_pair(_with_history((3, False), (0, True))) == right


def test_a_right_retry_doesnt_make_up_for_a_mistake() -> None:
    with_retry = _level_of_one_pair(_with_history((0, False), (0, True)))

    assert with_retry == _level_of_one_pair(_with_history((0, False)))


def test_the_day_of_the_first_meeting_counts() -> None:
    today = datetime.now(UTC).date()
    entry = _with_history((0, True), introduced_at=today.isoformat())

    assert _level_of_one_pair(entry) is not None


def test_a_full_history_of_one_day_counts_as_wrong() -> None:
    answers = [(0, True)] * StudentRecord.RECENT_ANSWERS_KEPT

    level = _level_of_one_pair(_with_history(*answers))

    assert level == _level_of_one_pair(_with_history((0, False)))


def test_without_a_history_an_interval_of_2_or_more_is_known() -> None:
    right = _level_of_one_pair(_with_history((1, True)))

    assert _level_of_one_pair(_entry(2)) == right
    assert _level_of_one_pair(_entry(60)) == right


def test_without_a_history_an_interval_below_2_tells_nothing() -> None:
    assert _level_of_one_pair(_entry(0)) is None
    assert _level_of_one_pair(_entry(1)) is None


def test_a_small_group_without_mistakes_reaches_a_high_level() -> None:
    levels = {"gehen": ["A1"], "sehen": ["A2"], "fahren": ["B1"], "laufen": ["B2"]}
    entry_by_word = {word: _CONFIRMED for word in levels}

    progress = Tutor(
        _course(_verbs(levels), verbs={"partizip_ii"}),
        {"word_schedule": {w: {"partizip_ii": e} for w, e in entry_by_word.items()}},
    ).progress(selected_groups=())

    level = progress.group_levels[0].level
    assert level is not None and level > 0.75


def test_a_single_pair_of_the_hardest_level_can_open_it() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["A2"]}

    without = _group_level(a1_pairs, levels)
    with_a2 = _group_level(a1_pairs | {"fahren": _CONFIRMED}, levels)

    assert without is not None and with_a2 is not None
    assert with_a2 > without + 0.1


def test_a_harder_pair_not_met_yet_doesnt_lower_the_upper_limit() -> None:
    entry_by_word = {f"a1_{i}": _CONFIRMED for i in range(5)} | {
        f"b1_{i}": _CONFIRMED for i in range(3)
    }
    levels = {word: [word[:2].upper()] for word in entry_by_word} | {"laufen": ["B2"]}

    level = _group_level(entry_by_word, levels)

    # Capped at A1, the level would be (1.5 - 0.5) / (4.5 - 0.5) = 0.25 at most
    assert level is not None and level > 0.4


def test_a_wrong_answer_doesnt_raise_the_upper_limit() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B1"]}

    without = _group_level(a1_pairs, levels)
    with_mistake = _group_level(a1_pairs | {"fahren": _WRONG}, levels)

    assert without is not None and with_mistake is not None
    assert with_mistake <= without


def test_a_guess_on_a_single_hard_pair_doesnt_raise_the_upper_limit() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    without = _group_level(a1_pairs, levels)
    with_guess = _group_level(a1_pairs | {"fahren": _GUESSED}, levels)

    assert without is not None and with_guess is not None
    assert with_guess - without < 0.1


def test_a_harder_single_pair_not_met_yet_doesnt_block_a_single_pair() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {
        "fahren": ["B1"],
        "laufen": ["B2"],
    }

    without = _group_level(a1_pairs, levels)
    with_b1 = _group_level(a1_pairs | {"fahren": _CONFIRMED}, levels)

    assert without is not None and with_b1 is not None
    assert with_b1 > without + 0.1


def test_a_right_retry_doesnt_help_to_confirm_a_pair() -> None:
    # Wrong, a right retry (interval 1), then right the next day (interval 2)
    retried = {
        **_entry(2),
        "recent_answers": _history((1, False), (1, True), (0, True)),
    }
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    without = _group_level(a1_pairs, levels)
    with_retried = _group_level(a1_pairs | {"fahren": retried}, levels)

    assert without is not None and with_retried is not None
    assert with_retried - without < 0.1


def test_a_drill_doesnt_take_the_confirmation_away() -> None:
    # A drill halved the interval from 4 to 2, and the history still has 3
    # right days
    drilled = {**_entry(2), "recent_answers": _CONFIRMED["recent_answers"]}
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    confirmed = _group_level(a1_pairs | {"fahren": _CONFIRMED}, levels)
    after_drill = _group_level(a1_pairs | {"fahren": drilled}, levels)

    assert after_drill == confirmed


def test_without_a_history_an_interval_of_4_confirms_a_pair() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    without = _group_level(a1_pairs, levels)
    with_old_pair = _group_level(a1_pairs | {"fahren": _entry(4)}, levels)

    assert without is not None and with_old_pair is not None
    assert with_old_pair > without + 0.1


def test_a_right_answer_keeps_an_old_pair_confirmed() -> None:
    answered = {**_entry(8), "recent_answers": _history((0, True))}
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    before = _group_level(a1_pairs | {"fahren": _entry(8)}, levels)
    after = _group_level(a1_pairs | {"fahren": answered}, levels)

    assert after == before


def test_a_confirmed_pair_opens_an_easier_level_of_a_single_pair() -> None:
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = (
        {word: ["A1"] for word in a1_pairs}
        | {"between": ["A2", "B1"]}
        | {f"b1_{i}": ["B1"] for i in range(5)}
    )

    without = _group_level(a1_pairs, levels)
    with_b1 = _group_level(a1_pairs | {"b1_0": _CONFIRMED}, levels)

    assert without is not None and with_b1 is not None
    assert with_b1 > without + 0.1


def test_the_oldest_day_of_a_full_history_doesnt_confirm_a_pair() -> None:
    # The first answer of day 3, a mistake, is out of the history
    history = _history(
        (3, True),
        (2, False),
        (2, True),
        (2, False),
        (2, True),
        (2, False),
        (2, True),
        (0, True),
    )
    assert len(history) == StudentRecord.RECENT_ANSWERS_KEPT
    retried = {**_entry(1), "recent_answers": history}
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    without = _group_level(a1_pairs, levels)
    with_retried = _group_level(a1_pairs | {"fahren": retried}, levels)

    assert without is not None and with_retried is not None
    assert with_retried - without < 0.1


def test_the_day_after_the_first_meeting_doesnt_confirm_a_pair() -> None:
    # A right first meeting, a right repeat, and one right answer the next day
    next_day = {
        **_entry(2),
        "recent_answers": _history((1, True), (1, True), (0, True)),
    }
    a1_pairs = {f"a1_{i}": _CONFIRMED for i in range(10)}
    levels = {word: ["A1"] for word in a1_pairs} | {"fahren": ["B2"]}

    without = _group_level(a1_pairs, levels)
    with_next_day = _group_level(a1_pairs | {"fahren": next_day}, levels)

    assert without is not None and with_next_day is not None
    assert with_next_day - without < 0.1
