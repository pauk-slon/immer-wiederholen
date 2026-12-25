from wiederholen.bot.lesson_settings import (
    DEFAULT_LESSON_SIZE,
    FIRST_LESSON_SIZE,
    get_first_lesson_size,
    get_lesson_size,
)


def test_uses_the_default_when_never_chosen() -> None:
    assert get_lesson_size({}) == DEFAULT_LESSON_SIZE


def test_returns_the_chosen_size() -> None:
    assert get_lesson_size({"lesson_size": 7}) == 7


def test_falls_back_to_the_default_for_an_unoffered_value() -> None:
    assert get_lesson_size({"lesson_size": 10}) == DEFAULT_LESSON_SIZE


def test_the_first_lesson_is_the_shortest_option_when_never_chosen() -> None:
    assert get_first_lesson_size({}) == FIRST_LESSON_SIZE


def test_a_chosen_size_leaves_no_first_lesson_size() -> None:
    assert get_first_lesson_size({"lesson_size": 7}) is None


def test_an_option_no_longer_offered_gives_the_first_lesson_size() -> None:
    assert get_first_lesson_size({"lesson_size": 10}) == FIRST_LESSON_SIZE
