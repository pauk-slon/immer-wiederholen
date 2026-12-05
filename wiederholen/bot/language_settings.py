from typing import Final

from aiogram.fsm.context import FSMContext
from aiogram.types import User

from wiederholen.school import LANGUAGES, Language

# True once the learner chose a language, so the bot offers no other one
LANGUAGE_SETTLED: Final = "language_settled"


async def choose_language(state: FSMContext, language: Language) -> None:
    await state.update_data({"language": language, LANGUAGE_SETTLED: True})


def get_app_language(user: User | None) -> Language | None:
    # Only the part before the first "-", so that the rest of the tag, such as
    # "-br" in "pt-br", can't turn a known language into an unknown one
    code = user.language_code if user is not None else None
    primary = (code or "").split("-")[0].lower()
    return primary if primary in LANGUAGES else None


def get_language_to_offer(user: User | None, language: Language) -> Language | None:
    app_language = get_app_language(user)
    return app_language if app_language != language else None
