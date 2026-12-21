import hashlib
from typing import Final, Literal

import pytest

from tests.plugins.curriculum import make_exercise
from wiederholen.school import Language
from wiederholen.school.curriculum import (
    Area,
    Course,
    Exercise,
    TopicGroup,
    shuffle_word_bank,
)


def test_restricted_to_keeps_only_exercises_for_the_given_topics() -> None:
    government = make_exercise(word="warten", topic="government")
    partizip = make_exercise(word="sprechen", topic="partizip_ii")
    course = Course([government, partizip])

    restricted = course.restricted_to(["government"])

    assert restricted.exercises == [government]


def test_restricted_to_accepts_several_topics() -> None:
    government = make_exercise(word="warten", topic="government")
    partizip = make_exercise(word="sprechen", topic="partizip_ii")
    praeteritum = make_exercise(word="sprechen", topic="praeteritum")
    course = Course([government, partizip, praeteritum])

    restricted = course.restricted_to(["partizip_ii", "praeteritum"])

    assert list(restricted.exercises) == [partizip, praeteritum]


def test_restricted_to_leaves_chains_gates_and_instructions_untouched() -> None:
    government = make_exercise(word="warten", topic="government")
    meaning = make_exercise(word="auf", topic="preposition_meaning")
    course = Course(
        [government, meaning],
        answer_chained_topics={"government": ["preposition_meaning"]},
        gated_topics=frozenset({"preposition_meaning"}),
        topic_instructions={"preposition_meaning": {"ru": "x", "en": "y"}},
        cue_generatable_topics=frozenset({"government"}),
        primary_answer_only_topics=frozenset({"government"}),
    )

    restricted = course.restricted_to(["government"])

    # Excluded here, but not stripped from the config maps — a chain to it
    # simply never finds an exercise to expedite (see restricted_to()'s own
    # docstring-equivalent comment), the same as any other dependent topic
    # with no exercises.
    assert restricted.answer_chained_topics == {"government": ["preposition_meaning"]}
    assert restricted.gated_topics == frozenset({"preposition_meaning"})
    assert restricted.topic_instructions == {
        "preposition_meaning": {"ru": "x", "en": "y"}
    }
    assert restricted.cue_generatable_topics == frozenset({"government"})
    assert restricted.primary_answer_only_topics == frozenset({"government"})


def test_primary_answer_is_the_first_answer() -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"])

    assert exercise.primary_answer == "Städte"


def test_shown_answers_are_every_answer_by_default() -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"])
    course = Course([exercise])

    assert course.shown_answers(exercise) == ["Städte", "die Städte"]
    assert course.shown_answer_text(exercise) == "Städte / die Städte"


def test_shown_answers_are_only_the_primary_answer_with_the_setting() -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))

    assert course.shown_answers(exercise) == ["Städte"]
    assert course.shown_answer_text(exercise) == "Städte"


def test_cue_key_is_deterministic_for_the_same_question() -> None:
    exercise = make_exercise(word="warten")
    other = make_exercise(word="warten")

    assert exercise.cue_key == other.cue_key


def test_cue_key_differs_for_a_different_question() -> None:
    a = make_exercise(word="warten")
    b = make_exercise(word="sprechen")

    assert a.cue_key != b.cue_key


def test_cue_key_without_a_scene_is_the_hash_of_the_question() -> None:
    exercise = make_exercise(cue=False)

    assert exercise.cue_key == hashlib.sha256(exercise.question.encode()).hexdigest()


def test_cue_key_changes_with_the_scene() -> None:
    without_scene = make_exercise()
    with_scene = make_exercise(cue="a man waiting at a bus stop")
    other_scene = make_exercise(cue="a man looking at his watch")

    assert len({without_scene.cue_key, with_scene.cue_key, other_scene.cue_key}) == 3


@pytest.mark.parametrize("cue", [True, "", "  ", 1])
def test_cue_must_be_a_scene_or_false(cue: object) -> None:
    with pytest.raises(ValueError, match="cue must be a scene or false"):
        Exercise.from_dict({**make_exercise().to_dict(), "cue": cue})


@pytest.mark.parametrize("cue", ["a man waiting at a bus stop", False])
def test_cue_roundtrips_through_to_dict_and_from_dict(
    cue: str | Literal[False],
) -> None:
    exercise = make_exercise(cue=cue)

    assert Exercise.from_dict(exercise.to_dict()) == exercise


def test_to_dict_leaves_out_an_unset_cue() -> None:
    # So content_key stays the same, and an older version reads the dict
    assert "cue" not in make_exercise().to_dict()


def test_content_key_changes_with_the_cue() -> None:
    assert make_exercise().content_key != make_exercise(cue=False).content_key


def test_to_dict_leaves_out_the_level() -> None:
    # A stored copy is read by a version before the field too
    assert "level" not in make_exercise(level=["A1"]).to_dict()


def test_content_key_doesnt_change_with_the_level() -> None:
    # So the lessons that started before the course got levels keep their
    # exercises
    assert make_exercise(level=["A2", "B1"]).content_key == make_exercise().content_key


def test_a_stored_copy_equals_the_exercise_with_a_level() -> None:
    exercise = make_exercise(level=["A1"])

    assert Exercise.from_dict(exercise.to_dict()) == exercise


@pytest.mark.parametrize(
    ("level", "level_key"),
    [(None, None), (["A1"], 1), (["C2"], 6), (["A2", "B1"], 2.5)],
)
def test_level_key(level: list[str] | None, level_key: float | None) -> None:
    exercise = make_exercise() if level is None else make_exercise(level=level)

    assert exercise.level_key == level_key


def test_pair_levels_take_the_lowest_level_of_a_pair() -> None:
    course = Course(
        [
            make_exercise(word="gegenüber", topic="meaning", level=["B1"]),
            make_exercise(word="gegenüber", topic="meaning", level=["A2"]),
            make_exercise(word="gegenüber", topic="government", level=["B1", "B2"]),
            make_exercise(word="wider", topic="meaning"),
        ]
    )

    assert course.pair_levels == {
        ("gegenüber", "meaning"): 2,
        ("gegenüber", "government"): 3.5,
    }


def test_shuffle_word_bank_returns_a_permutation_of_the_input() -> None:
    word_bank = ["sie", "wohnt", "in Hamburg"]

    shuffled = shuffle_word_bank(word_bank, ["sie wohnt in Hamburg"])

    assert sorted(shuffled) == sorted(word_bank)


def test_shuffle_word_bank_never_returns_the_original_order() -> None:
    word_bank = ["sie", "wohnt", "in Hamburg"]

    for _ in range(50):
        assert shuffle_word_bank(word_bank, ["sie wohnt in Hamburg"]) != word_bank


def test_shuffle_word_bank_returns_a_single_chunk_unchanged() -> None:
    # No other permutation exists to prefer — reshuffling would otherwise
    # loop forever comparing a one-element list against itself.
    assert shuffle_word_bank(["Hallo"], ["Hallo"]) == ["Hallo"]


def test_shuffle_word_bank_never_returns_the_order_of_another_answer() -> None:
    word_bank = ["Am Montag", "gehe", "ich"]
    answers = ["Am Montag gehe ich", "Ich gehe am Montag"]

    for _ in range(50):
        assert shuffle_word_bank(word_bank, answers) not in (
            ["Am Montag", "gehe", "ich"],
            ["ich", "gehe", "Am Montag"],
        )


@pytest.mark.parametrize(
    ("word_bank", "answers"),
    [
        (["heute", "nicht"], ["heute nicht", "nicht heute"]),
        # Both orders are the same answer without case
        (["Ja", "ja"], ["Ja ja"]),
    ],
)
def test_shuffle_word_bank_stops_when_every_order_is_an_answer(
    word_bank: list[str], answers: list[str]
) -> None:
    assert sorted(shuffle_word_bank(word_bank, answers)) == sorted(word_bank)


def test_grammar_classes_defaults_to_none() -> None:
    assert make_exercise().grammar_classes is None


def test_grammar_classes_must_not_be_empty_if_set() -> None:
    with pytest.raises(ValueError, match="grammar_classes"):
        make_exercise(grammar_classes=[])


def test_grammar_classes_roundtrips_through_to_dict_and_from_dict() -> None:
    exercise = make_exercise(grammar_classes=["e-a-o", "i-a-o"])

    assert Exercise.from_dict(exercise.to_dict()) == exercise


def test_exercise_built_with_a_string_answer_raises() -> None:
    with pytest.raises(ValueError, match="must be a string or a list of strings"):
        Exercise(
            word="ja",
            topic="answers",
            question="Bist du da?",
            answer="ja",  # ty: ignore[invalid-argument-type]
            distractors=[],
            explanation={"ru": "да", "en": "yes"},
        )


_TITLE: Final[dict[Language, str]] = {"ru": "Тема", "en": "Topic"}
_VERB = make_exercise(word="gehen", topic="a")
_ART = make_exercise(word="das Gemälde", topic="b")


def _course_with_an_opt_in_area() -> Course:
    return Course(
        [_VERB, _ART],
        areas={
            "grammar": Area(title=_TITLE),
            "vocabulary": Area(title=_TITLE, opt_in=True),
        },
        topic_groups={
            "verbs": TopicGroup(_TITLE, frozenset({"a"}), area="grammar"),
            "art": TopicGroup(_TITLE, frozenset({"b"}), area="vocabulary"),
        },
    )


def test_the_empty_selection_has_the_exercises_of_its_topic_groups() -> None:
    course = _course_with_an_opt_in_area()

    assert course.empty_selection.exercises == [_VERB]
    assert course.empty_selection is course.empty_selection


def test_the_empty_selection_without_opt_in_is_the_course() -> None:
    course = Course([make_exercise()])

    assert course.empty_selection is course


def test_restricted_to_groups_keeps_the_exercises_of_the_groups() -> None:
    course = _course_with_an_opt_in_area()

    assert course.restricted_to_groups(["art"]).exercises == [_ART]


def test_restricted_to_every_group_is_the_course() -> None:
    course = _course_with_an_opt_in_area()

    assert course.restricted_to_groups(["art", "verbs"]) is course
