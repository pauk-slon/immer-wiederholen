from wiederholen.bot.lesson_settings import DEFAULT_LESSON_SIZE, get_lesson_size


def test_uses_the_default_when_never_chosen() -> None:
    assert get_lesson_size({}) == DEFAULT_LESSON_SIZE


def test_returns_the_chosen_size() -> None:
    assert get_lesson_size({"lesson_size": 7}) == 7


def test_falls_back_to_the_default_for_an_unoffered_value() -> None:
    assert get_lesson_size({"lesson_size": 10}) == DEFAULT_LESSON_SIZE
