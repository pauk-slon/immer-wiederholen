import random
from collections import Counter
from collections.abc import Mapping

import pytest

from wiederholen.school.tutoring.selection import SelectablePairs


def _fresh(*words: str) -> SelectablePairs:
    return SelectablePairs(
        due_introduced=set(),
        due_not_introduced=set(),
        not_scheduled={(word, "partizip_ii") for word in words},
    )


def _pick_counts(
    pairs: SelectablePairs,
    budget: int,
    word_levels: Mapping[str, float],
    runs: int = 7000,
) -> Counter[str | None]:
    picks: Counter[str | None] = Counter()
    for seed in range(runs):
        random.seed(seed)
        picks[pairs.select_word(set(), budget, None, word_levels)] += 1
    return picks


def test_a_limit_of_one_takes_words_in_the_ratio_of_their_weights() -> None:
    # The weight halves with each half level above the base: 1, 0.5, 0.25,
    # and 1 for a word without a level
    pairs = _fresh("gehen", "fahren", "graben", "machen")
    word_levels = {"gehen": 1, "fahren": 1.5, "graben": 2}

    picks = _pick_counts(pairs, 1, word_levels)

    total_weight = 1 + 0.5 + 0.25 + 1
    for word, weight in [
        ("gehen", 1),
        ("fahren", 0.5),
        ("graben", 0.25),
        ("machen", 1),
    ]:
        assert picks[word] / 7000 == pytest.approx(weight / total_weight, abs=0.02)


def test_the_base_is_the_lowest_level_of_the_fresh_words() -> None:
    # Once the A1 words are met, the A2 words have the weight 1
    pairs = _fresh("graben", "wider")
    word_levels = {"graben": 2, "wider": 3}

    picks = _pick_counts(pairs, 1, word_levels)

    assert picks["graben"] / 7000 == pytest.approx(0.8, abs=0.02)


def test_a_larger_limit_takes_a_lower_level_at_least_as_often() -> None:
    # The pick is an equal choice among the taken words, so it follows how
    # often each word is in the sample
    words = [f"word{i}" for i in range(5)]
    word_levels = {word: 1 + index * 0.5 for index, word in enumerate(words)}

    picks = _pick_counts(_fresh(*words), 2, word_levels, runs=10000)

    counts = [picks[word] for word in words]
    assert counts == sorted(counts, reverse=True)


def test_a_queued_word_is_taken_whatever_its_level() -> None:
    pairs = SelectablePairs(
        due_introduced=set(),
        due_not_introduced={("wider", "preposition_meaning")},
        not_scheduled={("für", "preposition_meaning"), ("mit", "preposition_meaning")},
    )
    word_levels = {"wider": 5, "für": 1, "mit": 1}

    for seed in range(200):
        random.seed(seed)
        assert pairs.select_word(set(), 1, None, word_levels) == "wider"


def test_without_levels_the_sample_is_equal(monkeypatch: pytest.MonkeyPatch) -> None:
    # The same random calls as before levels, so the same seed gives the
    # same choices
    pairs = _fresh(*(f"word{i}" for i in range(30)))
    sample_sizes: list[int] = []
    original_sample = random.sample

    def recording_sample(population: list[str], k: int) -> list[str]:
        sample_sizes.append(k)
        return original_sample(population, k)

    def no_random() -> float:
        raise AssertionError("the weighted sample must not run")

    monkeypatch.setattr(random, "sample", recording_sample)
    monkeypatch.setattr(random, "random", no_random)

    assert pairs.select_word(set(), 7, None, {}) is not None
    assert sample_sizes == [7]


def _due(*pairs: tuple[str, str]) -> SelectablePairs:
    return SelectablePairs(
        due_introduced=set(pairs), due_not_introduced=set(), not_scheduled=set()
    )


def test_a_word_is_picked_in_the_ratio_of_its_due_pairs() -> None:
    pairs = _due(
        ("sprechen", "praeteritum"),
        ("sprechen", "praeteritum_meaning"),
        ("sprechen", "partizip_ii"),
        ("warten", "government"),
    )

    picks = Counter()
    for seed in range(4000):
        random.seed(seed)
        picks[pairs.select_word({"sprechen", "warten"}, 0, None, {})] += 1

    assert picks["sprechen"] / 4000 == pytest.approx(0.75, abs=0.03)


def test_a_word_without_due_pairs_has_the_weight_of_one_due_pair() -> None:
    # A new topic of a known word has no due date, so it doesn't make its
    # word come earlier than a new word
    pairs = SelectablePairs(
        due_introduced={("warten", "government")},
        due_not_introduced=set(),
        not_scheduled={("sprechen", "praeteritum"), ("sprechen", "partizip_ii")},
    )

    picks = Counter()
    for seed in range(4000):
        random.seed(seed)
        picks[pairs.select_word({"sprechen", "warten"}, 0, None, {})] += 1

    assert picks["sprechen"] / 4000 == pytest.approx(0.5, abs=0.03)


def test_a_word_of_the_lesson_is_picked_only_if_no_other_word_is_left() -> None:
    pairs = _due(
        ("sprechen", "praeteritum"),
        ("sprechen", "partizip_ii"),
        ("warten", "government"),
    )
    introduced = {"sprechen", "warten"}

    for seed in range(200):
        random.seed(seed)
        assert (
            pairs.select_word(introduced, 0, None, {}, lesson_words={"sprechen"})
            == "warten"
        )
        assert (
            pairs.select_word(
                introduced, 0, None, {}, lesson_words={"sprechen", "warten"}
            )
            is not None
        )


def _topic_counts(
    pairs: SelectablePairs,
    word: str,
    pair_levels: Mapping[tuple[str, str], float],
    runs: int = 4000,
) -> Counter[str]:
    picks: Counter[str] = Counter()
    for seed in range(runs):
        random.seed(seed)
        picks[pairs.select_topic(word, None, pair_levels)] += 1
    return picks


def test_a_new_topic_is_picked_in_the_ratio_of_its_level_weight() -> None:
    # An easy topic brings its word, and the word shouldn't bring a hard
    # topic as often as the easy one: 1, 0.25, and 1 without a level
    pairs = SelectablePairs(
        due_introduced=set(),
        due_not_introduced=set(),
        not_scheduled={
            ("sprechen", "partizip_ii"),
            ("sprechen", "praeteritum"),
            ("sprechen", "konjunktiv_ii"),
        },
    )
    pair_levels = {("sprechen", "partizip_ii"): 1, ("sprechen", "praeteritum"): 2}

    picks = _topic_counts(pairs, "sprechen", pair_levels)

    total_weight = 1 + 0.25 + 1
    assert picks["partizip_ii"] / 4000 == pytest.approx(1 / total_weight, abs=0.03)
    assert picks["praeteritum"] / 4000 == pytest.approx(0.25 / total_weight, abs=0.03)
    assert picks["konjunktiv_ii"] / 4000 == pytest.approx(1 / total_weight, abs=0.03)


def test_a_due_topic_is_picked_whatever_its_level() -> None:
    pairs = SelectablePairs(
        due_introduced={("sprechen", "praeteritum"), ("sprechen", "partizip_ii")},
        due_not_introduced=set(),
        not_scheduled={("sprechen", "konjunktiv_ii")},
    )
    pair_levels = {
        ("sprechen", "praeteritum"): 4,
        ("sprechen", "partizip_ii"): 1,
        ("sprechen", "konjunktiv_ii"): 1,
    }

    picks = _topic_counts(pairs, "sprechen", pair_levels)

    assert picks["konjunktiv_ii"] == 0
    assert picks["praeteritum"] / 4000 == pytest.approx(0.5, abs=0.03)


def test_a_topic_that_a_link_queued_keeps_the_weight_of_the_easiest_topic() -> None:
    # A link made praeteritum due, so its level doesn't hold it back
    pairs = SelectablePairs(
        due_introduced=set(),
        due_not_introduced={("sprechen", "praeteritum")},
        not_scheduled={("sprechen", "partizip_ii"), ("sprechen", "konjunktiv_ii")},
    )
    pair_levels = {
        ("sprechen", "praeteritum"): 3,
        ("sprechen", "partizip_ii"): 1,
        ("sprechen", "konjunktiv_ii"): 3,
    }

    picks = _topic_counts(pairs, "sprechen", pair_levels)

    total_weight = 1 + 1 + 1 / 16
    assert picks["praeteritum"] / 4000 == pytest.approx(1 / total_weight, abs=0.03)
    assert picks["konjunktiv_ii"] / 4000 == pytest.approx(
        1 / 16 / total_weight, abs=0.02
    )


def test_without_topic_levels_the_topic_choice_is_equal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # One equal choice, as before levels
    pairs = SelectablePairs(
        due_introduced=set(),
        due_not_introduced=set(),
        not_scheduled={("sprechen", "partizip_ii"), ("sprechen", "praeteritum")},
    )

    def no_weighted_choice(*args: object, **kwargs: object) -> None:
        raise AssertionError("the weighted choice must not run")

    monkeypatch.setattr(random, "choices", no_weighted_choice)

    assert pairs.select_topic("sprechen", None, {}) in {"partizip_ii", "praeteritum"}
