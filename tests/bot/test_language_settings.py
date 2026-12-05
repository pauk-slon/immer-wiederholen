import pytest
from aiogram.types import User

from wiederholen.bot.language_settings import get_language_to_offer
from wiederholen.school import Language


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
    assert get_language_to_offer(_user(language_code), language) == expected


def test_offers_nothing_without_a_user() -> None:
    assert get_language_to_offer(None, "en") is None
