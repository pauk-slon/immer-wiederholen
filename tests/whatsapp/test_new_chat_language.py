import pytest

from tests.plugins.curriculum import make_exercise
from wiederholen.school import Course
from wiederholen.whatsapp.new_chat_language import get_new_chat_language

_COURSE = Course(
    [make_exercise()], languages=("ru", "en", "tr", "ar"), default_language="en"
)


@pytest.mark.parametrize(
    ("wa_id", "language"),
    [
        ("79161234567", "ru"),
        ("77011234567", "ru"),
        ("905321234567", "tr"),
        ("201001234567", "ar"),
        ("971501234567", "ar"),
        ("972501234567", "en"),
        ("380501234567", "en"),
        ("4915112345678", "en"),
        ("15551234567", "en"),
    ],
)
def test_a_new_chat_gets_the_language_of_its_country(wa_id: str, language: str) -> None:
    assert get_new_chat_language(wa_id, _COURSE) == language


def test_a_language_the_course_lacks_falls_back_to_the_default() -> None:
    course = Course([make_exercise()], languages=("ru", "en"), default_language="en")

    assert get_new_chat_language("905321234567", course) == "en"
