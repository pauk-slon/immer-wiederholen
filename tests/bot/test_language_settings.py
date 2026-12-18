from datetime import UTC, datetime, timedelta

import pytest
from aiogram.types import User

from wiederholen.bot.language_settings import (
    get_delayed_language_offer,
    get_language_to_offer,
    get_new_chat_language,
)
from wiederholen.school import Course, Language


def _user(language_code: str | None) -> User:
    return User(id=1, is_bot=False, first_name="Anna", language_code=language_code)


@pytest.mark.parametrize(
    "language_code,language,expected",
    [
        ("ru", "en", "ru"),
        ("ru-RU", "en", "ru"),
        ("en", "ru", "en"),
        ("ru", "ru", None),
        ("de", "en", None),
        (None, "en", None),
    ],
)
def test_offers_the_app_language_when_it_differs(
    language_code: str | None, language: Language, expected: Language | None
) -> None:
    assert (
        get_language_to_offer(_user(language_code), language, ("ru", "en")) == expected
    )


def test_offers_nothing_without_a_user() -> None:
    assert get_language_to_offer(None, "en", ("ru", "en")) is None


def test_offers_no_language_that_the_course_doesnt_have() -> None:
    assert get_language_to_offer(_user("ru"), "en", ("en",)) is None


@pytest.mark.parametrize(
    "language_code,languages,default_language,expected",
    [
        ("ru", ("ru", "en"), "en", "ru"),
        ("de", ("ru", "en"), "en", "en"),
        (None, ("ru", "en"), "ru", "ru"),
        ("en", ("ru",), "ru", "ru"),
    ],
)
def test_a_new_chat_gets_the_app_language_or_the_default_one(
    language_code: str | None,
    languages: tuple[Language, ...],
    default_language: Language,
    expected: Language,
) -> None:
    course = Course([], languages=languages, default_language=default_language)

    assert get_new_chat_language(_user(language_code), course) == expected


def test_delayed_offer_counts_from_boarded_at() -> None:
    now = datetime.now(UTC)
    data = {"language": "ru", "boarded_at": (now - timedelta(days=3)).isoformat()}

    course = Course([])

    assert get_delayed_language_offer(data, _user("en"), now, course) == "en"
    assert (
        get_delayed_language_offer(
            data, _user("en"), now - timedelta(seconds=1), course
        )
        is None
    )
