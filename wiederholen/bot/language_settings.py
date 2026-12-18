from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Final

from aiogram.fsm.context import FSMContext
from aiogram.types import User

from wiederholen.bot.l10n import NEW_CHAT_LANGUAGE, find_language, get_language
from wiederholen.bot.onboarding import get_boarded_at
from wiederholen.school import Course, Language

# True once the learner chose a language or got the delayed offer, so the
# bot offers no other one
LANGUAGE_SETTLED: Final = "language_settled"
# Late enough after the offer in /start, early enough before a learner who
# can't read the language leaves (#438)
DELAYED_OFFER_AFTER: Final = timedelta(days=3)


async def choose_language(state: FSMContext, language: Language) -> None:
    await state.update_data({"language": language, LANGUAGE_SETTLED: True})


def get_app_language(
    user: User | None, languages: Sequence[Language]
) -> Language | None:
    # Only the part before the first "-", so that the rest of the tag, such as
    # "-br" in "pt-br", can't turn a known language into an unknown one
    code = user.language_code if user is not None else None
    return find_language((code or "").split("-")[0].lower(), languages)


def get_new_chat_language(user: User | None, course: Course) -> Language:
    if (app_language := get_app_language(user, course.languages)) is not None:
        return app_language
    if NEW_CHAT_LANGUAGE in course.languages:
        return NEW_CHAT_LANGUAGE
    return course.default_language


def get_language_to_offer(
    user: User | None, language: Language, languages: Sequence[Language]
) -> Language | None:
    app_language = get_app_language(user, languages)
    return app_language if app_language != language else None


def get_delayed_language_offer(
    state_data: dict[str, Any],
    user: User | None,
    now: datetime,
    course: Course,
) -> Language | None:
    # An older chat has no boarded_at and gets no offer
    boarded_at = get_boarded_at(state_data)
    if (
        boarded_at is None
        or now - boarded_at < DELAYED_OFFER_AFTER
        or state_data.get(LANGUAGE_SETTLED)
    ):
        return None
    return get_language_to_offer(
        user, get_language(state_data, course), course.languages
    )
