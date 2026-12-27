import random
from collections import Counter
from datetime import UTC, date, datetime, timedelta

import pytest

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course, Exercise
from wiederholen.school.tutoring import RecallMode, RecentAnswer, StudentRecord, Tutor


def _tomorrow() -> str:
    return (datetime.now(UTC).date() + timedelta(days=1)).isoformat()


def _next(tutor: Tutor) -> Exercise:
    exercise = tutor.next_exercise()
    assert exercise is not None
    return exercise


def test_next_exercise_only_picks_due_topics() -> None:
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (today + timedelta(days=20)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)
    assert _next(tutor).word == "hoffen"


def test_next_exercise_returns_none_when_nothing_is_due_or_available() -> None:
    # Both pairs already have an entry, neither due today — nothing to
    # serve (an earlier "borrow from upcoming review" fallback was tried
    # and reverted; see git history).
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (today + timedelta(days=29)).isoformat(),
                },
            },
            "hoffen": {
                "government": {
                    "repetition_interval": 5,
                    "due_date": (today + timedelta(days=8)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)

    exercise = tutor.next_exercise()

    assert exercise is None


def test_next_exercise_returns_none_when_the_whole_course_is_gated() -> None:
    # A gated topic with no entry and no source to unlock it never becomes
    # available.
    exercise = make_exercise(word="mit", topic="preposition_meaning")
    gated_topics = frozenset({"preposition_meaning"})
    tutor = Tutor(Course([exercise], gated_topics=gated_topics), {})

    exercise_ = tutor.next_exercise()

    assert exercise_ is None


def test_new_topic_is_always_due() -> None:
    exercise = make_exercise(word="warten")
    tutor = Tutor(Course([exercise]), {})
    assert _next(tutor).word == "warten"


def test_next_exercise_does_not_persist_entries_for_unscheduled_topics() -> None:
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 5,
                    "due_date": (
                        datetime.now(UTC).date() + timedelta(days=20)
                    ).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)

    tutor.next_exercise()

    assert "government" not in state["word_schedule"].get("hoffen", {})


def test_correct_answer_doubles_interval() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 4,
                    "due_date": (today - timedelta(days=11)).isoformat(),
                    "introduced_at": (today - timedelta(days=11)).isoformat(),
                },
            },
        }
    }
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 8
    assert entry["due_date"] == (today + timedelta(days=8)).isoformat()


def test_correct_answer_on_new_topic_sets_interval_to_zero() -> None:
    # Not 1 (max(0 * 2, 1)) — a genuinely never-scheduled pair has no
    # previous interval to double from at all. Landing on 0 means the
    # *second* answer is the one that doubles to a real 1, instead of
    # skipping straight to 2 and leaving tomorrow's schedule empty for a
    # learner who answers again the very next day (see
    # test_second_correct_answer_doubles_from_zero_to_one below, and
    # test_correct_answer_doubles_interval for the general case).
    exercise = make_exercise(word="warten", answer="auf")
    state: dict = {}
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 0


def test_second_correct_answer_doubles_from_zero_to_one() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 0,
                    "due_date": today.isoformat(),
                    "introduced_at": today.isoformat(),
                },
            },
        }
    }
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 1
    assert entry["due_date"] == (today + timedelta(days=1)).isoformat()


def test_correct_answer_on_new_topic_is_still_due_today() -> None:
    # A pair's very first answer is a same-day "learning step" regardless of
    # correctness — real spacing (repetition_interval-based due dates) only starts
    # from the second answer onward (see test_correct_answer_doubles_interval).
    exercise = make_exercise(word="warten", answer="auf")
    state: dict = {}
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["due_date"] == datetime.now(UTC).date().isoformat()


def test_correct_answer_caps_interval_at_max() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 50,
                    "due_date": (today - timedelta(days=11)).isoformat(),
                    "introduced_at": (today - timedelta(days=11)).isoformat(),
                },
            },
        }
    }
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 60
    assert entry["due_date"] == (today + timedelta(days=60)).isoformat()


def test_wrong_answer_resets_interval_to_zero_and_is_due_today() -> None:
    # Not 1 — a wrong answer wipes out progress the same way a never-tested
    # pair has none, so the *next* correct answer doubles to a real 1
    # instead of skipping straight to 2 (see
    # test_correct_answer_on_new_topic_sets_interval_to_zero above).
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (today - timedelta(days=11)).isoformat(),
                },
            },
        }
    }
    Tutor(Course([exercise]), state).check_answer(exercise, "für")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 0
    assert entry["due_date"] == today.isoformat()


def test_check_answer_records_last_answered_question() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    student_record: dict = {}

    Tutor(Course([exercise]), student_record).check_answer(exercise, "auf")

    assert student_record["last_exercise"]["question"] == exercise.question


def test_check_answer_records_last_answered_at() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    student_record: dict = {}

    Tutor(Course([exercise]), student_record).check_answer(exercise, "auf")

    assert "answered_at" in student_record["last_exercise"]


@pytest.mark.parametrize(
    "malformed_entry",
    [
        "not a dict",
        {"repetition_interval": 30},
        {"due_date": "2026-07-01"},
        {"repetition_interval": "30", "due_date": "2026-07-01"},
        {"repetition_interval": 30, "due_date": 20260701},
        {"repetition_interval": 30, "due_date": "not a date"},
    ],
)
def test_malformed_schedule_entry_is_treated_as_unscheduled(malformed_entry) -> None:
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    state = {
        "word_schedule": {
            "warten": {"government": malformed_entry},
            "hoffen": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (
                        datetime.now(UTC).date() + timedelta(days=20)
                    ).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)
    assert _next(tutor).word == "warten"


def test_malformed_topic_key_is_ignored() -> None:
    # A topic-level key that isn't a string (e.g. corrupted data) is
    # skipped, not treated as a real topic.
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                123: {
                    "repetition_interval": 1,
                    "due_date": today.isoformat(),
                    "introduced_at": today.isoformat(),
                },
                "government": {
                    "repetition_interval": 1,
                    "due_date": today.isoformat(),
                    "introduced_at": today.isoformat(),
                },
            },
        }
    }

    assert list(StudentRecord(state).iter_scheduled_pairs()) == [
        ("warten", "government")
    ]


def test_malformed_word_schedule_is_treated_as_unscheduled() -> None:
    # The word-level container itself (not just a leaf entry) can be malformed.
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    state = {
        "word_schedule": {
            "warten": "not a dict",
            "hoffen": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (
                        datetime.now(UTC).date() + timedelta(days=20)
                    ).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)
    assert _next(tutor).word == "warten"


def test_malformed_word_schedule_is_overwritten_on_check_answer() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state: dict = {"word_schedule": {}}
    state["word_schedule"]["warten"] = "not a dict"
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]  # ty: ignore[invalid-argument-type]
    assert entry["repetition_interval"] == 0
    assert entry["due_date"] == today.isoformat()


def test_exercises_selected_evenly_across_words() -> None:
    # "helfen" has two YAML entries for one word (e.g. two recall variants),
    # "warten" has one. A fixed seed makes the pick counts reproducible: if
    # selection weren't word-first, "helfen" would come up roughly twice as
    # often as "warten" instead of about equally often.
    single = make_exercise(word="warten")
    duplicate_1 = make_exercise(word="helfen")
    duplicate_2 = make_exercise(word="helfen")
    tutor = Tutor(Course([single, duplicate_1, duplicate_2]), {})

    random.seed(1234)
    picks = Counter(_next(tutor).word for _ in range(2000))

    assert 0.8 < picks["warten"] / picks["helfen"] < 1.25


def test_a_due_word_is_not_swamped_by_a_large_fresh_word_pool() -> None:
    # The fresh-word candidate pool per pick is bounded by the remaining
    # daily budget (NEW_WORDS_PER_DAY), not by how large the course is — so
    # a due word's chances of being picked stay roughly 1-in-(budget+1), not
    # diluted down to 1-in-(course size) by hundreds of untouched words.
    review = make_exercise(word="warten")
    fresh_words = [make_exercise(word=f"fresh{i}") for i in range(100)]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 1,
                    "due_date": today.isoformat(),
                    "introduced_at": (today - timedelta(days=1)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course([review, *fresh_words]), state)

    random.seed(1234)
    picks = Counter(_next(tutor).word == "warten" for _ in range(3000))

    observed_review_share = picks[True] / 3000
    expected_review_share = 1 / (Tutor.NEW_WORDS_PER_DAY + 1)
    assert abs(observed_review_share - expected_review_share) < 0.03


def test_fresh_words_with_a_lower_level_come_first_most_of_the_time() -> None:
    # The word level is the lowest level of its new pairs: "sein" is A1
    # through partizip_ii, though it is B1 in konjunktiv_ii
    a1_words = [
        make_exercise(word=f"a1_{i}", topic="partizip_ii", level=["A1"])
        for i in range(20)
    ]
    sein = [
        make_exercise(word="sein", topic="partizip_ii", level=["A1"]),
        make_exercise(word="sein", topic="konjunktiv_ii", level=["B1"]),
    ]
    b1_words = [
        make_exercise(word=f"b1_{i}", topic="partizip_ii", level=["B1"])
        for i in range(20)
    ]
    tutor = Tutor(Course([*a1_words, *sein, *b1_words]), {})

    random.seed(1234)
    words = [_next(tutor).word for _ in range(2000)]

    b1_share = sum(word.startswith("b1_") for word in words) / len(words)
    assert b1_share < 0.1
    a1_share_per_word = (1 - b1_share) / 21
    assert words.count("sein") / len(words) > a1_share_per_word / 2


def test_queued_words_take_priority_and_can_exhaust_the_entire_budget() -> None:
    # Words with an expedited-but-never-answered entry (e.g. via a
    # chain/gate) fill the daily budget before any genuinely untouched word
    # gets a chance — here they exactly fill it, leaving nothing for fresh.
    queued_words = [
        make_exercise(word=f"queued{i}", topic="government")
        for i in range(Tutor.NEW_WORDS_PER_DAY)
    ]
    fresh_words = [make_exercise(word=f"fresh{i}") for i in range(20)]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            f"queued{i}": {
                "government": {"repetition_interval": 0, "due_date": today.isoformat()},
            }
            for i in range(Tutor.NEW_WORDS_PER_DAY)
        }
    }
    tutor = Tutor(Course([*queued_words, *fresh_words]), state)

    words = {_next(tutor).word for _ in range(200)}

    assert words == {f"queued{i}" for i in range(Tutor.NEW_WORDS_PER_DAY)}


def test_topic_selection_prefers_due_over_new_within_the_same_word() -> None:
    government = make_exercise(word="sprechen", topic="government", answer="auf")
    partizip = make_exercise(word="sprechen", topic="partizip_ii", answer="gesprochen")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "sprechen": {
                "government": {
                    "repetition_interval": 4,
                    "due_date": (today - timedelta(days=1)).isoformat(),
                    "introduced_at": (today - timedelta(days=10)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course([government, partizip]), state)

    topics = {_next(tutor).topic for _ in range(50)}

    assert topics == {"government"}


def test_a_word_with_an_untouched_topic_is_free_even_if_its_other_topic_is_not_due() -> (
    None
):
    government = make_exercise(word="warten", topic="government", answer="auf")
    verb_case = make_exercise(word="warten", topic="verb_case", answer="dem Freund")
    fresh_words = [make_exercise(word=f"fresh{i}") for i in range(20)]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 10,
                    "due_date": (today + timedelta(days=9)).isoformat(),
                    "introduced_at": (today - timedelta(days=1)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course([government, verb_case, *fresh_words]), state)

    results = [_next(tutor) for _ in range(400)]

    # Reachable at all despite its other topic not being due (not gated
    # behind the fresh-word budget), and only the actually-eligible topic
    # (government isn't due) is ever shown for it.
    warten_topics = {ex.topic for ex in results if ex.word == "warten"}
    assert warten_topics == {"verb_case"}


def test_next_exercise_avoids_repeating_the_last_topic_when_word_repeat_is_forced() -> (
    None
):
    government = make_exercise(word="sprechen", topic="government", answer="auf")
    partizip = make_exercise(word="sprechen", topic="partizip_ii", answer="gesprochen")
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "sprechen": {
                "government": {
                    "repetition_interval": 4,
                    "due_date": (today - timedelta(days=1)).isoformat(),
                    "introduced_at": (today - timedelta(days=10)).isoformat(),
                },
                "partizip_ii": {
                    "repetition_interval": 2,
                    "due_date": (today - timedelta(days=1)).isoformat(),
                    "introduced_at": (today - timedelta(days=5)).isoformat(),
                },
            },
        },
        "last_exercise": {
            "question": government.question,
            "word": "sprechen",
            "topic": "government",
            "answered_at": datetime.now(UTC).isoformat(),
            "is_recall_optional": False,
        },
    }
    tutor = Tutor(Course([government, partizip]), state)

    assert _next(tutor).topic == "partizip_ii"


def test_next_exercise_avoids_repeating_last_answered_question() -> None:
    mit = Exercise(
        word="sprechen",
        topic="government",
        question="Ich spreche ___ meiner Mutter.",
        answer=["mit"],
        distractors=["über", "an", "für"],
        explanation={"ru": "x", "en": "y"},
    )
    ueber = Exercise(
        word="sprechen",
        topic="government",
        question="Wir sprechen ___ das Problem.",
        answer=["über"],
        distractors=["mit", "an", "für"],
        explanation={"ru": "x", "en": "y"},
    )
    state = {"last_exercise": {"question": mit.question}}
    tutor = Tutor(Course([mit, ueber]), state)

    result = _next(tutor)

    assert result.question == ueber.question


def test_next_exercise_repeats_question_when_no_other_variant_is_available() -> None:
    # Both partizip_ii entries for one word render the same question text and
    # differ only in recall — excluding by question leaves no alternative, so
    # the repeat is unavoidable rather than something to filter out.
    duplicate_1 = make_exercise(word="helfen")
    duplicate_2 = make_exercise(word="helfen")
    state = {"last_exercise": {"question": duplicate_1.question}}
    tutor = Tutor(Course([duplicate_1, duplicate_2]), state)

    result = _next(tutor)

    assert result.question == duplicate_1.question


def test_next_exercise_avoids_repeating_the_last_answered_pair() -> None:
    # warten becomes due again today right after being answered (same-day
    # first review), which could otherwise dominate REVIEW_WEIGHT-weighted
    # selection and get picked again as literally the next exercise.
    warten = make_exercise(word="warten", answer="auf")
    hoffen = make_exercise(word="hoffen", answer="auf")
    tutor = Tutor(Course([warten, hoffen]), {})

    tutor.check_answer(warten, "auf")

    assert _next(tutor).word == "hoffen"


def test_next_exercise_repeats_the_last_pair_when_nothing_else_is_due() -> None:
    exercise = make_exercise(word="warten", answer="auf")
    tutor = Tutor(Course([exercise]), {})

    tutor.check_answer(exercise, "auf")

    assert _next(tutor).word == "warten"


def test_next_exercise_prefers_a_different_word_over_a_different_topic_of_the_same_word() -> (
    None
):
    # sprechen has two independently-scheduled topics; warten is an unrelated
    # word. After answering sprechen/government, both sprechen/partizip_ii
    # (same word, different topic) and warten/government (different word)
    # are eligible — a different word should win over a different topic of
    # the same word, not just any non-matching pair.
    government = make_exercise(word="sprechen", topic="government", answer="auf")
    partizip = make_exercise(word="sprechen", topic="partizip_ii", answer="gesprochen")
    warten = make_exercise(word="warten", answer="auf")
    tutor = Tutor(Course([government, partizip, warten]), {})

    tutor.check_answer(government, "auf")

    assert _next(tutor).word == "warten"


def test_next_exercise_pair_exclusion_tolerates_a_last_exercise_without_word_or_topic() -> (
    None
):
    # Simulates a last_exercise recorded before word/topic were added to it —
    # pair-level exclusion should just no-op, not raise.
    warten = make_exercise(word="warten", answer="auf")
    hoffen = make_exercise(word="hoffen", answer="auf")
    state = {
        "last_exercise": {
            "question": "some old question",
            "answered_at": datetime.now(UTC).isoformat(),
            "is_recall_optional": False,
        }
    }
    tutor = Tutor(Course([warten, hoffen]), state)

    words = {_next(tutor).word for _ in range(50)}

    assert words == {"warten", "hoffen"}


def test_same_word_different_topics_are_scheduled_independently() -> None:
    government = make_exercise(word="sprechen", topic="government", answer="auf")
    partizip = make_exercise(word="sprechen", topic="partizip_ii", answer="gesprochen")
    state: dict = {}
    tutor = Tutor(Course([government, partizip]), state)

    tutor.check_answer(government, "auf")

    assert "government" in state["word_schedule"]["sprechen"]
    assert "partizip_ii" not in state["word_schedule"]["sprechen"]


def test_schedule_entry_with_unknown_extra_key_is_still_respected() -> None:
    exercises = [make_exercise(word="warten"), make_exercise(word="hoffen")]
    today = datetime.now(UTC).date()
    state = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (today + timedelta(days=20)).isoformat(),
                    "extra": "field",
                },
            },
            "hoffen": {
                "government": {
                    "repetition_interval": 5,
                    "due_date": (today - timedelta(days=11)).isoformat(),
                },
            },
        }
    }
    tutor = Tutor(Course(exercises), state)
    assert _next(tutor).word == "hoffen"


@pytest.mark.parametrize(
    "malformed_entry",
    [
        "not a dict",
        {"repetition_interval": 30},
        {"repetition_interval": "30", "due_date": "2026-07-01"},
        {"repetition_interval": 30, "due_date": "not a date"},
    ],
)
def test_malformed_schedule_entry_is_overwritten_on_check_answer(
    malformed_entry,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    today = datetime.now(UTC).date()
    state = {"word_schedule": {"warten": {"government": malformed_entry}}}
    Tutor(Course([exercise]), state).check_answer(exercise, "auf")
    entry = state["word_schedule"]["warten"]["government"]
    assert entry["repetition_interval"] == 0
    assert entry["due_date"] == today.isoformat()


class TestRecentAnswers:
    def test_keeps_the_day_and_the_result_of_each_answer(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        for answer in ["auf", "für"]:
            tutor.check_answer(exercise, answer)

        today = datetime.now(UTC).date()
        assert StudentRecord(state).get_recent_answers("warten", "government") == [
            RecentAnswer(day=today, is_correct=True),
            RecentAnswer(day=today, is_correct=False),
        ]

    def test_keeps_only_the_last_answers(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        tutor.check_answer(exercise, "für")
        for _ in range(StudentRecord.RECENT_ANSWERS_KEPT):
            tutor.check_answer(exercise, "auf")

        recent_answers = StudentRecord(state).get_recent_answers("warten", "government")
        assert len(recent_answers) == StudentRecord.RECENT_ANSWERS_KEPT
        assert all(answer.is_correct for answer in recent_answers)

    def test_an_entry_without_a_history_starts_one_and_drops_the_old_counters(
        self,
    ) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 8,
                        "due_date": datetime.now(UTC).date().isoformat(),
                        "introduced_at": "2026-01-01",
                        "answers": 3,
                        "mistakes": 1,
                    },
                },
            }
        }

        Tutor(Course([exercise]), state).check_answer(exercise, "für")

        entry = state["word_schedule"]["warten"]["government"]
        assert entry["recent_answers"] == [
            [datetime.now(UTC).date().isoformat(), False]
        ]
        assert "answers" not in entry
        assert "mistakes" not in entry

    @pytest.mark.parametrize(
        "malformed_history",
        ["not a list", [["not a date", True]], [["2026-12-19", "yes"]], [42]],
    )
    def test_a_malformed_history_keeps_the_schedule(self, malformed_history) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 8,
                        "due_date": datetime.now(UTC).date().isoformat(),
                        "introduced_at": "2026-01-01",
                        "recent_answers": malformed_history,
                    },
                },
            }
        }
        record = StudentRecord(state)

        assert record.get_repetition_interval("warten", "government") == 8
        assert record.get_recent_answers("warten", "government") == []

        Tutor(Course([exercise]), state).check_answer(exercise, "auf")

        assert (
            StudentRecord(state).get_repetition_interval("warten", "government") == 16
        )

    def test_a_linked_pair_has_no_history(self) -> None:
        partizip = make_exercise(word="singen", topic="partizip_ii", answer="gesungen")
        wortstellung = make_exercise(
            word="singen", topic="perfekt_wortstellung", answer="gesungen"
        )
        state: dict = {}
        course = Course(
            [partizip, wortstellung],
            word_chained_topics={"partizip_ii": ["perfekt_wortstellung"]},
        )

        Tutor(course, state).check_answer(partizip, "gesungen")

        record = StudentRecord(state)
        assert record.get_repetition_interval("singen", "perfekt_wortstellung") == 0
        assert record.get_recent_answers("singen", "perfekt_wortstellung") == []

    def test_a_reset_clears_the_history(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        Tutor(Course([exercise]), state).check_answer(exercise, "für")

        StudentRecord.reset_progress(state)

        assert StudentRecord(state).get_recent_answers("warten", "government") == []


class TestChainedTopics:
    def test_does_not_advance_an_already_progressing_chained_topic(self) -> None:
        # A dependent with its own earned schedule (already answered at least
        # once) must not be yanked back to today just because the source was
        # answered again — that would erase progress the dependent made on its
        # own, and for a *mutual* chain (see below) would loop forever.
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        today = datetime.now(UTC).date()
        state = {
            "word_schedule": {
                "mit": {
                    "preposition_meaning": {
                        "repetition_interval": 8,
                        "due_date": (today + timedelta(days=8)).isoformat(),
                    },
                },
            }
        }
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["due_date"] == (today + timedelta(days=8)).isoformat()
        assert entry["repetition_interval"] == 8

    def test_creates_a_never_scheduled_dependent_regardless_of_answer_correctness(
        self,
    ) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        state: dict = {}
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(case_exercise, "wrong answer")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["due_date"] == _tomorrow()

    def test_does_not_push_back_an_already_due_chained_topic(self) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        today = datetime.now(UTC).date()
        overdue_date = today - timedelta(days=3)
        state = {
            "word_schedule": {
                "mit": {
                    "preposition_meaning": {
                        "repetition_interval": 8,
                        "due_date": overdue_date.isoformat(),
                    },
                },
            }
        }
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["due_date"] == overdue_date.isoformat()

    def test_creates_a_due_tomorrow_entry_for_a_never_scheduled_chained_topic(
        self,
    ) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        state: dict = {}
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry == {"repetition_interval": 0, "due_date": _tomorrow()}

    def test_a_chained_topic_is_not_offered_on_the_day_of_the_link(self) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics={"preposition_case": ["preposition_meaning"]},
            ),
            {},
        )

        # The first answer makes preposition_case due again today, and the
        # second one moves it to tomorrow
        tutor.check_answer(case_exercise, "Freund")
        tutor.check_answer(case_exercise, "Freund")

        assert tutor.next_exercise() is None

    def test_ignores_chained_topic_with_no_exercises(self) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        state: dict = {}
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course([case_exercise], word_chained_topics=chained_topics),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        assert "preposition_meaning" not in state.get("word_schedule", {}).get(
            "mit", {}
        )

    def test_ignores_unrelated_topic(self) -> None:
        government_exercise = make_exercise(
            word="warten", topic="government", answer="auf"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        today = datetime.now(UTC).date()
        state = {
            "word_schedule": {
                "mit": {
                    "preposition_meaning": {
                        "repetition_interval": 8,
                        "due_date": (today + timedelta(days=8)).isoformat(),
                    },
                },
            }
        }
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [government_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(government_exercise, "auf")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["due_date"] == (today + timedelta(days=8)).isoformat()

    def test_mutual_chains_without_gating_does_not_deadlock(self) -> None:
        partizip_exercise = make_exercise(
            word="sprechen", topic="partizip_ii", answer="gesprochen"
        )
        preteritum_exercise = make_exercise(
            word="sprechen", topic="preteritum", answer="sprach"
        )
        chained_topics = {
            "partizip_ii": ["preteritum"],
            "preteritum": ["partizip_ii"],
        }
        tutor = Tutor(
            Course(
                [partizip_exercise, preteritum_exercise],
                word_chained_topics=chained_topics,
            ),
            {},
        )

        # remaining_today collapses both pairs to one word-budget slot (see
        # #119), so it can't distinguish "both available" from "only one" —
        # check next_exercise() selection directly instead, which is what
        # this test actually guards against (neither topic ending up
        # permanently locked/unreachable).
        topics = {_next(tutor).topic for _ in range(50)}

        assert topics == {"partizip_ii", "preteritum"}


class TestAnswerChainedTopics:
    def test_does_not_advance_an_already_progressing_answer_chained_topic(
        self,
    ) -> None:
        government_exercise = make_exercise(
            word="warten", topic="government", answer="auf"
        )
        meaning_exercise = make_exercise(word="auf", topic="preposition_meaning")
        today = datetime.now(UTC).date()
        state = {
            "word_schedule": {
                "auf": {
                    "preposition_meaning": {
                        "repetition_interval": 8,
                        "due_date": (today + timedelta(days=8)).isoformat(),
                    },
                },
            }
        }
        answer_chained_topics = {"government": ["preposition_meaning"]}
        tutor = Tutor(
            Course(
                [government_exercise, meaning_exercise],
                answer_chained_topics=answer_chained_topics,
            ),
            state,
        )

        tutor.check_answer(government_exercise, "auf")

        entry = state["word_schedule"]["auf"]["preposition_meaning"]
        assert entry["due_date"] == (today + timedelta(days=8)).isoformat()
        assert entry["repetition_interval"] == 8

    def test_creates_a_due_tomorrow_entry_for_a_never_scheduled_answer_chained_topic(
        self,
    ) -> None:
        government_exercise = make_exercise(
            word="warten", topic="government", answer="auf"
        )
        meaning_exercise = make_exercise(word="auf", topic="preposition_meaning")
        case_exercise = make_exercise(word="auf", topic="preposition_case")
        answer_chained_topics = {
            "government": ["preposition_meaning", "preposition_case"],
        }
        state: dict = {}
        tutor = Tutor(
            Course(
                [government_exercise, meaning_exercise, case_exercise],
                answer_chained_topics=answer_chained_topics,
            ),
            state,
        )

        tutor.check_answer(government_exercise, "auf")

        tomorrow = _tomorrow()
        assert (
            state["word_schedule"]["auf"]["preposition_meaning"]["due_date"] == tomorrow
        )
        assert state["word_schedule"]["auf"]["preposition_case"]["due_date"] == tomorrow

    def test_chains_by_the_first_of_several_answers(self) -> None:
        government_exercise = make_exercise(
            word="warten", topic="government", answer=["auf", "an"], distractors=[]
        )
        auf_exercise = make_exercise(word="auf", topic="preposition_meaning")
        an_exercise = make_exercise(word="an", topic="preposition_meaning")
        state: dict = {}
        tutor = Tutor(
            Course(
                [government_exercise, auf_exercise, an_exercise],
                answer_chained_topics={"government": ["preposition_meaning"]},
            ),
            state,
        )

        tutor.check_answer(government_exercise, "an")

        assert "preposition_meaning" in state["word_schedule"]["auf"]
        assert "an" not in state["word_schedule"]

    def test_does_not_link_by_word_when_only_chained_by_answer(self) -> None:
        government_exercise = make_exercise(
            word="warten", topic="government", answer="auf"
        )
        meaning_exercise = make_exercise(word="warten", topic="preposition_meaning")
        answer_chained_topics = {"government": ["preposition_meaning"]}
        state: dict = {}
        tutor = Tutor(
            Course(
                [government_exercise, meaning_exercise],
                answer_chained_topics=answer_chained_topics,
            ),
            state,
        )

        tutor.check_answer(government_exercise, "auf")

        assert "preposition_meaning" not in state.get("word_schedule", {}).get(
            "warten", {}
        )


class TestChainedTopicGating:
    def test_never_answered_parent_locks_the_chained_topic(self) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        gated_topics = frozenset({"preposition_meaning"})
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
                gated_topics=gated_topics,
            ),
            {},
        )

        assert _next(tutor).topic == "preposition_case"

    def test_answering_the_parent_unlocks_the_chained_topic(self) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        gated_topics = frozenset({"preposition_meaning"})
        course = Course(
            [case_exercise, meaning_exercise],
            word_chained_topics=chained_topics,
            gated_topics=gated_topics,
        )
        state: dict = {}
        Tutor(course, state).check_answer(case_exercise, "Freund")

        # A real entry, due tomorrow, is what "unlocked" means
        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["due_date"] == _tomorrow()

    def test_locked_topic_is_excluded_even_when_it_would_otherwise_tie_for_due(
        self,
    ) -> None:
        # Both keys start unscheduled (date.min fallback), so without gating they'd
        # tie for "due today" and next_exercise() could randomly pick either. Gating
        # must exclude the never-unlocked child regardless of that tie.
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        gated_topics = frozenset({"preposition_meaning"})
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise],
                word_chained_topics=chained_topics,
                gated_topics=gated_topics,
            ),
            {},
        )

        for _ in range(50):
            assert _next(tutor).topic == "preposition_case"

    def test_unrelated_topic_is_never_locked(self) -> None:
        government_exercise = make_exercise(word="warten", topic="government")
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        gated_topics = frozenset({"preposition_meaning"})
        tutor = Tutor(
            Course(
                [government_exercise],
                word_chained_topics=chained_topics,
                gated_topics=gated_topics,
            ),
            {},
        )

        assert _next(tutor).word == "warten"


def _daily_target_answered(today: date) -> dict:
    # Past the target the limit on new words no longer grows by itself
    answered = Tutor.DAILY_ANSWERS_TARGET
    return {"date": today.isoformat(), "answered": answered, "correct": answered}


def _introduced_today_schedule(count: int, today: date) -> dict:
    return {
        f"introduced{i}": {
            "government": {
                "repetition_interval": 1,
                "due_date": (today + timedelta(days=30)).isoformat(),
                "introduced_at": today.isoformat(),
            },
        }
        for i in range(count)
    }


class TestWordsIntroducedToday:
    def test_counts_words_introduced_today(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        student_record: dict = {}
        tutor = Tutor(Course([exercise]), student_record)

        tutor.check_answer(exercise, "auf")

        assert len(StudentRecord(student_record).get_words_introduced_today()) == 1

    def test_counts_distinct_words_not_pairs(self) -> None:
        government = make_exercise(word="sprechen", topic="government", answer="auf")
        partizip = make_exercise(
            word="sprechen", topic="partizip_ii", answer="gesprochen"
        )
        student_record: dict = {}
        tutor = Tutor(Course([government, partizip]), student_record)

        tutor.check_answer(government, "auf")
        tutor.check_answer(partizip, "gesprochen")

        assert len(StudentRecord(student_record).get_words_introduced_today()) == 1

    def test_excludes_a_queued_but_never_answered_word(self) -> None:
        today = datetime.now(UTC).date()
        student_record = {
            "word_schedule": {
                "mit": {
                    "preposition_meaning": {
                        "repetition_interval": 0,
                        "due_date": today.isoformat(),
                    },
                },
            }
        }

        assert len(StudentRecord(student_record).get_words_introduced_today()) == 0

    def test_excludes_a_word_already_introduced_earlier(self) -> None:
        government = make_exercise(word="sprechen", topic="government", answer="auf")
        partizip = make_exercise(
            word="sprechen", topic="partizip_ii", answer="gesprochen"
        )
        today = datetime.now(UTC).date()
        student_record = {
            "word_schedule": {
                "sprechen": {
                    "government": {
                        "repetition_interval": 4,
                        "due_date": today.isoformat(),
                        "introduced_at": (today - timedelta(days=3)).isoformat(),
                    },
                },
            }
        }
        tutor = Tutor(Course([government, partizip]), student_record)

        tutor.check_answer(partizip, "gesprochen")

        assert len(StudentRecord(student_record).get_words_introduced_today()) == 0


class TestNewWordDailyCap:
    def test_returns_none_when_cap_reached_and_nothing_else_due(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
            "today_answers": _daily_target_answered(today),
        }
        tutor = Tutor(Course(exercises), state)

        exercise = tutor.next_exercise()

        assert exercise is None

    def test_still_returns_a_due_review_when_cap_reached(self) -> None:
        today = datetime.now(UTC).date()
        new_exercise = make_exercise(word="warten")
        review_exercise = make_exercise(word="hoffen")
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": {
                **_introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
                "hoffen": {
                    "government": {
                        "repetition_interval": 1,
                        "due_date": today.isoformat(),
                        "introduced_at": (today - timedelta(days=5)).isoformat(),
                    },
                },
            }
        }
        tutor = Tutor(Course([new_exercise, review_exercise, *capped_exercises]), state)

        assert _next(tutor).word == "hoffen"

    def test_still_offers_new_topics_below_the_cap(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}")
            for i in range(Tutor.NEW_WORDS_PER_DAY - 1)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(
                Tutor.NEW_WORDS_PER_DAY - 1, today
            ),
        }
        tutor = Tutor(Course(exercises), state)

        assert _next(tutor).word == "warten"

    def test_a_multi_topic_word_only_uses_one_slot_of_the_cap(self) -> None:
        # The cap counts distinct words, not (word, topic) pairs — sprechen's
        # second topic shouldn't need a slot of its own.
        government = make_exercise(word="sprechen", topic="government", answer="auf")
        partizip = make_exercise(
            word="sprechen", topic="partizip_ii", answer="gesprochen"
        )
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}")
            for i in range(Tutor.NEW_WORDS_PER_DAY - 1)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(
                Tutor.NEW_WORDS_PER_DAY - 1, today
            ),
        }
        tutor = Tutor(Course([government, partizip, *capped_exercises]), state)

        tutor.check_answer(government, "auf")

        assert _next(tutor).word == "sprechen"

    def test_a_stale_introduced_at_from_a_previous_day_does_not_count_toward_the_cap(
        self,
    ) -> None:
        today = datetime.now(UTC).date()
        yesterday = today - timedelta(days=1)
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(
                Tutor.NEW_WORDS_PER_DAY, yesterday
            )
        }
        tutor = Tutor(Course(exercises), state)

        assert _next(tutor).word == "warten"

    def test_check_answer_sets_introduced_at_for_a_brand_new_pair(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        today = datetime.now(UTC).date()
        state: dict = {}

        Tutor(Course([exercise]), state).check_answer(exercise, "auf")

        entry = state["word_schedule"]["warten"]["government"]
        assert entry["introduced_at"] == today.isoformat()

    def test_check_answer_sets_introduced_at_even_on_a_wrong_answer(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        today = datetime.now(UTC).date()
        state: dict = {}

        Tutor(Course([exercise]), state).check_answer(exercise, "wrong")

        entry = state["word_schedule"]["warten"]["government"]
        assert entry["introduced_at"] == today.isoformat()

    def test_check_answer_does_not_overwrite_an_existing_introduced_at(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        today = datetime.now(UTC).date()
        original = (today - timedelta(days=10)).isoformat()
        state = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 4,
                        "due_date": today.isoformat(),
                        "introduced_at": original,
                    },
                },
            },
        }

        Tutor(Course([exercise]), state).check_answer(exercise, "auf")

        assert (
            state["word_schedule"]["warten"]["government"]["introduced_at"] == original
        )

    def test_entry_without_introduced_at_is_treated_as_new_regardless_of_repetition_interval(
        self,
    ) -> None:
        # record_mark() checks introduced_at directly, not repetition_interval as
        # an indirect proxy — a schedule entry with real repetition_interval but
        # no introduced_at is treated as new, and gets introduced_at
        # stamped on its next answer like any other new pair.
        exercise = make_exercise(word="warten", answer="auf")
        today = datetime.now(UTC).date()
        state = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 30,
                        "due_date": today.isoformat(),
                    },
                },
            },
        }

        Tutor(Course([exercise]), state).check_answer(exercise, "auf")

        assert (
            state["word_schedule"]["warten"]["government"]["introduced_at"]
            == today.isoformat()
        )

    def test_reset_progress_clears_introduced_at_along_with_the_schedule(self) -> None:
        data = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 1,
                        "due_date": "2026-01-01",
                        "introduced_at": "2026-01-01",
                    },
                },
            },
        }

        StudentRecord.reset_progress(data)

        assert (
            StudentRecord(data).get_repetition_interval("warten", "government") is None
        )

    def test_reset_progress_clears_todays_answer_stats(self) -> None:
        today = datetime.now(UTC).date().isoformat()
        data = {
            "today_answers": {"date": today, "answered": 5, "correct": 4},
        }

        StudentRecord.reset_progress(data)

        assert StudentRecord(data).get_answer_stats_today() == (0, 0)

    def test_linked_pair_is_not_stamped_as_introduced_until_answered(
        self,
    ) -> None:
        # _schedule_linked_pair() creates a schedule entry to unlock/advance a chained
        # topic, but that's not the same as the learner having seen it.
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        state: dict = {}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise], word_chained_topics=chained_topics
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        assert (
            "introduced_at" not in state["word_schedule"]["mit"]["preposition_meaning"]
        )

    def test_linked_pair_for_the_same_word_is_offered_despite_the_cap(
        self,
    ) -> None:
        # The cap is per word, not per (word, topic) pair: "mit" already used its
        # one slot for the day via case_exercise, so its chained dependent isn't
        # a *new* word and must still be offered even once the cap is otherwise
        # exhausted by unrelated words.
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}")
            for i in range(Tutor.NEW_WORDS_PER_DAY - 1)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(
                Tutor.NEW_WORDS_PER_DAY - 1, today
            ),
        }
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise, *capped_exercises],
                word_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")

        assert _next(tutor).word == "mit"

    def test_linked_pair_for_a_different_word_still_respects_the_cap(
        self,
    ) -> None:
        # chains_by_answer keys the dependent by the source's *answer*, which can
        # be an entirely different word than the source — that dependent is
        # genuinely new and must not bypass an already-exhausted daily cap just
        # because some other word happened to trigger it.
        source_exercise = make_exercise(word="etwas", topic="government", answer="mit")
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"government": ["preposition_meaning"]}
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
        }
        tutor = Tutor(
            Course(
                [source_exercise, meaning_exercise, *capped_exercises],
                answer_chained_topics=chained_topics,
            ),
            state,
        )

        tutor.check_answer(source_exercise, "mit")

        # The source itself is due again today too (same-day first review),
        # but the dependent it expedited must not leak through despite
        # that — only the source ever comes back, never the dependent.
        words = {_next(tutor).word for _ in range(50)}
        assert words == {"etwas"}

    def test_linked_pair_gets_introduced_at_only_once_actually_answered(
        self,
    ) -> None:
        case_exercise = make_exercise(
            word="mit", topic="preposition_case", answer="Freund"
        )
        meaning_exercise = make_exercise(
            word="mit", topic="preposition_meaning", answer="mit"
        )
        chained_topics = {"preposition_case": ["preposition_meaning"]}
        today = datetime.now(UTC).date()
        state: dict = {}
        tutor = Tutor(
            Course(
                [case_exercise, meaning_exercise], word_chained_topics=chained_topics
            ),
            state,
        )

        tutor.check_answer(case_exercise, "Freund")
        tutor.check_answer(meaning_exercise, "mit")

        entry = state["word_schedule"]["mit"]["preposition_meaning"]
        assert entry["introduced_at"] == today.isoformat()


class TestNewWordsOverLimit:
    def test_new_words_wait_when_the_limit_is_used_up(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
            "today_answers": _daily_target_answered(today),
        }
        tutor = Tutor(Course([*capped_exercises, make_exercise(word="warten")]), state)

        assert tutor.has_new_words_over_limit()

    def test_no_new_words_wait_while_the_limit_can_still_grow(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
        }
        tutor = Tutor(Course([*capped_exercises, make_exercise(word="warten")]), state)

        assert not tutor.has_new_words_over_limit()

    def test_no_new_words_wait_when_all_are_introduced(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
        }
        tutor = Tutor(Course(capped_exercises), state)

        assert not tutor.has_new_words_over_limit()

    def test_no_new_words_wait_below_the_limit(self) -> None:
        tutor = Tutor(Course([make_exercise(word="warten")]), {})

        assert not tutor.has_new_words_over_limit()


class TestNewWordBudget:
    def test_grant_lifts_the_cap_for_a_genuinely_new_word(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
            "today_answers": _daily_target_answered(today),
        }
        tutor = Tutor(Course(exercises), state)
        exercise = tutor.next_exercise()
        assert exercise is None

        tutor.grant_new_word_budget()

        assert _next(tutor).word == "warten"

    def test_grant_stacks_across_multiple_calls(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}")
            for i in range(Tutor.NEW_WORDS_PER_DAY + Tutor.NEW_WORD_BUDGET_GRANT)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(
                Tutor.NEW_WORDS_PER_DAY + Tutor.NEW_WORD_BUDGET_GRANT, today
            ),
            "today_answers": _daily_target_answered(today),
            "new_words_granted_until": {
                "date": today.isoformat(),
                "count": Tutor.NEW_WORDS_PER_DAY + Tutor.NEW_WORD_BUDGET_GRANT,
            },
        }
        tutor = Tutor(Course(exercises), state)
        exercise = tutor.next_exercise()
        assert exercise is None

        tutor.grant_new_word_budget()

        assert _next(tutor).word == "warten"

    def test_grant_from_a_previous_day_does_not_carry_over(self) -> None:
        today = datetime.now(UTC).date()
        yesterday = today - timedelta(days=1)
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        exercises = [*capped_exercises, make_exercise(word="warten")]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
            "new_words_granted_until": {"date": yesterday.isoformat(), "count": 10},
            "today_answers": _daily_target_answered(today),
        }
        tutor = Tutor(Course(exercises), state)

        exercise = tutor.next_exercise()
        assert exercise is None

    def test_grant_is_a_noop_when_no_new_words_are_left(self) -> None:
        today = datetime.now(UTC).date()
        capped_exercises = [
            make_exercise(word=f"introduced{i}") for i in range(Tutor.NEW_WORDS_PER_DAY)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
        }
        tutor = Tutor(Course(capped_exercises), state)

        tutor.grant_new_word_budget()

        assert "new_words_granted_until" not in state

    def test_grant_is_a_noop_when_the_cap_is_not_currently_reached(self) -> None:
        exercise = make_exercise(word="warten")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        tutor.grant_new_word_budget()

        assert "new_words_granted_until" not in state

    def test_grant_ignores_a_stale_click_after_the_cap_has_reset_for_a_new_day(
        self,
    ) -> None:
        # A "study more" button left over from a previous day's message is
        # still clickable in Telegram — clicking it after the cap has already
        # reset for today must not silently raise today's cap.
        exercise = make_exercise(word="warten")
        yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        state = {"new_words_granted_until": {"date": yesterday, "count": 10}}
        tutor = Tutor(Course([exercise]), state)

        tutor.grant_new_word_budget()

        assert state["new_words_granted_until"] == {"date": yesterday, "count": 10}


def _due_reviews(words: list[str], today: date) -> dict:
    return {
        word: {
            "government": {
                "repetition_interval": 1,
                "due_date": today.isoformat(),
                "introduced_at": (today - timedelta(days=5)).isoformat(),
            },
        }
        for word in words
    }


class TestNewWordLimitExtension:
    @staticmethod
    def _capped_exercises(count: int = Tutor.NEW_WORDS_PER_DAY) -> list[Exercise]:
        return [make_exercise(word=f"introduced{i}") for i in range(count)]

    @staticmethod
    def _lesson_words(tutor: Tutor, lesson: dict) -> list[str]:
        words = [_next(tutor).word]
        while lesson["exercise_keys"]:
            words.append(_next(tutor).word)
        return words

    def test_nothing_to_repeat_fills_the_lesson_with_new_words(self) -> None:
        today = datetime.now(UTC).date()
        fresh = [make_exercise(word=f"fresh{i}") for i in range(10)]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today)
        }
        lesson: dict = {}
        tutor = Tutor(
            Course([*self._capped_exercises(), *fresh]),
            state,
            lesson=lesson,
            lesson_size=3,
        )

        words = self._lesson_words(tutor, lesson)

        assert len(words) == 3
        assert all(word.startswith("fresh") for word in words)

    def test_the_extension_is_not_stored(self) -> None:
        # A lesson that the learner leaves keeps nothing for later lessons
        today = datetime.now(UTC).date()
        fresh = [make_exercise(word=f"fresh{i}") for i in range(10)]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today)
        }
        tutor = Tutor(Course([*self._capped_exercises(), *fresh]), state, lesson_size=3)

        _next(tutor)

        assert "new_words_granted_until" not in state

    def test_a_new_word_fills_its_other_topics_first(self) -> None:
        today = datetime.now(UTC).date()
        fresh = [
            make_exercise(word=f"fresh{i}", topic=f"topic{j}")
            for i in range(10)
            for j in range(3)
        ]
        state = {
            "word_schedule": _introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today)
        }
        lesson: dict = {}
        tutor = Tutor(
            Course([*self._capped_exercises(), *fresh]),
            state,
            lesson=lesson,
            lesson_size=5,
        )

        words = self._lesson_words(tutor, lesson)

        assert len(words) == 5
        assert len(set(words)) == 2

    def test_due_reviews_come_before_extended_new_words(self) -> None:
        today = datetime.now(UTC).date()
        reviews = ["review0", "review1"]
        fresh = [
            make_exercise(word=f"fresh{i}", topic=f"topic{j}")
            for i in range(10)
            for j in range(3)
        ]
        course = Course(
            [
                *self._capped_exercises(),
                *(make_exercise(word=word) for word in reviews),
                *fresh,
            ]
        )
        for _ in range(20):
            state = {
                "word_schedule": {
                    **_introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
                    **_due_reviews(reviews, today),
                }
            }
            lesson: dict = {}
            tutor = Tutor(course, state, lesson=lesson, lesson_size=5)

            words = self._lesson_words(tutor, lesson)

            assert words[:2] == reviews or words[:2] == reviews[::-1]
            assert len(words) == 5

    def test_due_reviews_that_fill_the_lesson_keep_the_limit(self) -> None:
        today = datetime.now(UTC).date()
        reviews = ["review0", "review1", "review2"]
        state = {
            "word_schedule": {
                **_introduced_today_schedule(Tutor.NEW_WORDS_PER_DAY, today),
                **_due_reviews(reviews, today),
            }
        }
        course = Course(
            [
                *self._capped_exercises(),
                *(make_exercise(word=word) for word in reviews),
                make_exercise(word="warten"),
            ]
        )
        lesson: dict = {}
        tutor = Tutor(course, state, lesson=lesson, lesson_size=3)

        assert sorted(self._lesson_words(tutor, lesson)) == reviews

    def test_the_limit_grows_at_most_to_the_maximum(self) -> None:
        today = datetime.now(UTC).date()
        count = Tutor.EXTENDED_NEW_WORDS_PER_DAY_MAX - 1
        state = {"word_schedule": _introduced_today_schedule(count, today)}
        fresh = [make_exercise(word=f"fresh{i}") for i in range(10)]
        lesson: dict = {}
        tutor = Tutor(
            Course([*self._capped_exercises(count), *fresh]),
            state,
            lesson=lesson,
            lesson_size=3,
        )

        _next(tutor)

        assert lesson["size"] == 1

    def test_a_grant_adds_words_over_the_words_started_today(self) -> None:
        # Lesson recall mistakes and the extension can start more words than
        # the limit allows
        today = datetime.now(UTC).date()
        count = Tutor.EXTENDED_NEW_WORDS_PER_DAY_MAX
        state = {"word_schedule": _introduced_today_schedule(count, today)}
        course = Course([*self._capped_exercises(count), make_exercise(word="warten")])
        tutor = Tutor(course, state)
        assert tutor.next_exercise() is None

        tutor.grant_new_word_budget()

        assert _next(tutor).word == "warten"
        assert state["new_words_granted_until"]["count"] == (
            count + Tutor.NEW_WORD_BUDGET_GRANT
        )

    def test_a_grant_opens_no_words_in_another_topic_group(self) -> None:
        today = datetime.now(UTC).date()
        count = Tutor.EXTENDED_NEW_WORDS_PER_DAY_MAX
        state = {
            "word_schedule": _introduced_today_schedule(count, today),
            "today_answers": _daily_target_answered(today),
        }
        group_a = Course([*self._capped_exercises(count), make_exercise(word="warten")])
        Tutor(group_a, state).grant_new_word_budget()
        group_b = Course(
            [make_exercise(word=f"other{i}", topic="partizip_ii") for i in range(15)]
        )
        lesson: dict = {}
        tutor = Tutor(group_b, state, lesson=lesson, lesson_size=10)

        _next(tutor)

        assert lesson["size"] == Tutor.NEW_WORDS_PER_DAY


class TestTodayAnswers:
    def test_check_answer_counts_a_correct_answer(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        tutor.check_answer(exercise, "auf")

        assert tutor.progress(selected_groups=()).answered_today == 1
        assert tutor.progress(selected_groups=()).correct_today == 1

    def test_check_answer_counts_a_wrong_answer_as_answered_but_not_correct(
        self,
    ) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        tutor.check_answer(exercise, "für")

        assert tutor.progress(selected_groups=()).answered_today == 1
        assert tutor.progress(selected_groups=()).correct_today == 0

    def test_check_answer_accumulates_across_multiple_answers(self) -> None:
        exercise = make_exercise(word="warten", answer="auf")
        state: dict = {}
        tutor = Tutor(Course([exercise]), state)

        tutor.check_answer(exercise, "auf")
        tutor.check_answer(exercise, "für")
        tutor.check_answer(exercise, "auf")

        assert tutor.progress(selected_groups=()).answered_today == 3
        assert tutor.progress(selected_groups=()).correct_today == 2

    def test_today_answers_from_a_previous_day_do_not_carry_over(self) -> None:
        exercise = make_exercise(word="warten")
        yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        state = {"today_answers": {"date": yesterday, "answered": 5, "correct": 4}}

        progress = Tutor(Course([exercise]), state).progress(selected_groups=())

        assert progress.answered_today == 0
        assert progress.correct_today == 0

    def test_today_answers_are_zero_before_anything_is_answered(self) -> None:
        exercise = make_exercise(word="warten")

        progress = Tutor(Course([exercise]), {}).progress(selected_groups=())

        assert progress.answered_today == 0
        assert progress.correct_today == 0


class TestRequestRecallInterval:
    def test_halves_the_interval_after_a_correct_answer(self) -> None:
        exercise = make_exercise(recalls=True)
        today = datetime.now(UTC).date()
        student_record = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 8,
                        "due_date": today.isoformat(),
                    },
                },
            }
        }
        tutor = Tutor(Course([exercise]), student_record)
        tutor.check_answer(exercise, exercise.answer[0])

        tutor.request_recall(exercise)

        entry = student_record["word_schedule"]["warten"]["government"]
        assert entry["repetition_interval"] == 8
        assert entry["due_date"] == (today + timedelta(days=8)).isoformat()

    def test_only_halves_once_per_episode(self) -> None:
        exercise = make_exercise(recalls=True)
        today = datetime.now(UTC).date()
        student_record = {
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 8,
                        "due_date": today.isoformat(),
                    },
                },
            }
        }
        tutor = Tutor(Course([exercise]), student_record)
        tutor.check_answer(exercise, exercise.answer[0])

        tutor.request_recall(exercise)
        tutor.request_recall(exercise)

        entry = student_record["word_schedule"]["warten"]["government"]
        assert entry["repetition_interval"] == 8

    def test_a_recall_after_an_answer_to_another_exercise_keeps_the_interval(
        self,
    ) -> None:
        # The bot showed a recall for warten after a wrong answer. Then the
        # web app recorded a right answer to denken, and the learner tapped
        # "Try again" in the bot
        warten = make_exercise(word="warten", recalls=True)
        denken = make_exercise(word="denken", recalls=True)
        student_record: dict = {}
        tutor = Tutor(Course([warten, denken]), student_record)
        tutor.check_answer(warten, "an")
        tutor.request_recall(warten)
        tutor.check_answer(denken, denken.answer[0])
        last_exercise = dict(student_record["last_exercise"])

        tutor.request_recall(warten)

        entry = student_record["word_schedule"]["warten"]["government"]
        assert entry["repetition_interval"] == 0
        assert student_record["last_exercise"] == last_exercise

    def test_a_recall_after_the_same_question_in_another_topic_keeps_the_interval(
        self,
    ) -> None:
        # A bare verb is the question in two topics
        partizip = make_exercise(
            word="machen", topic="partizip_ii", question="machen", recalls=True
        )
        praeteritum = make_exercise(
            word="machen", topic="praeteritum", question="machen", recalls=True
        )
        student_record: dict = {}
        tutor = Tutor(Course([partizip, praeteritum]), student_record)
        tutor.check_answer(partizip, "an")
        tutor.request_recall(partizip)
        tutor.check_answer(praeteritum, praeteritum.answer[0])

        tutor.request_recall(partizip)

        entry = student_record["word_schedule"]["machen"]["partizip_ii"]
        assert entry["repetition_interval"] == 0

    def test_an_optional_recall_after_a_wrong_first_answer_keeps_the_pair_today(
        self,
    ) -> None:
        exercise = make_exercise(recalls=True)
        student_record: dict = {}
        tutor = Tutor(Course([exercise]), student_record)
        assert tutor.check_answer(exercise, "an").recall == RecallMode.optional

        tutor.request_recall(exercise)

        entry = student_record["word_schedule"]["warten"]["government"]
        assert entry["repetition_interval"] == 0
        assert entry["due_date"] == datetime.now(UTC).date().isoformat()

    def test_does_not_halve_when_last_mark_is_required(self) -> None:
        exercise = make_exercise(recalls=True)
        today = datetime.now(UTC).date()
        student_record = {
            "last_exercise": {
                "question": exercise.question,
                "word": exercise.word,
                "topic": exercise.topic,
                "is_recall_optional": False,
            },
            "word_schedule": {
                "warten": {
                    "government": {
                        "repetition_interval": 8,
                        "due_date": today.isoformat(),
                    },
                },
            },
        }
        tutor = Tutor(Course([exercise]), student_record)

        tutor.request_recall(exercise)

        entry = student_record["word_schedule"]["warten"]["government"]
        assert entry["repetition_interval"] == 8
