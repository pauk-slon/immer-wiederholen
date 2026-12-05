from typing import Final

from aiogram.fsm.context import FSMContext

from wiederholen.school import Language

# True once the learner chose a language, so the bot offers no other one
LANGUAGE_SETTLED: Final = "language_settled"


async def choose_language(state: FSMContext, language: Language) -> None:
    await state.update_data({"language": language, LANGUAGE_SETTLED: True})
