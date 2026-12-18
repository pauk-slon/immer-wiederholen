from collections.abc import Sequence
from typing import Final

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import LANGUAGE_NAMES, LOCALES, get_language, radio_option
from wiederholen.bot.language_settings import choose_language
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    edit_buttoned_message,
    remember_buttoned_message,
)
from wiederholen.school import Course, Language

router = Router()

SET_LANGUAGE_PREFIX: Final = "__language__:"


def _make_language_buttons(
    selected: Language, languages: Sequence[Language]
) -> InlineKeyboardMarkup:
    # Each name is in its own language, so that a learner who doesn't read
    # the current one still finds the right button. Only the languages of the
    # course, in its order
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=radio_option(LANGUAGE_NAMES[language], language == selected),
                    callback_data=f"{SET_LANGUAGE_PREFIX}{language}",
                )
                for language in languages
            ]
        ]
    )


@router.message(Command("language"))
async def command_language(message: Message, state: FSMContext, course: Course) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    language = get_language(await state.get_data(), course.languages)
    sent = await message.answer(
        LOCALES[language].language_prompt,
        reply_markup=_make_language_buttons(language, course.languages),
    )
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data.startswith(SET_LANGUAGE_PREFIX))
async def handle_set_language(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    assert callback.data is not None
    language = callback.data.removeprefix(SET_LANGUAGE_PREFIX)
    if language not in course.languages:
        await callback.answer()
        return
    await choose_language(state, language)
    locale = LOCALES[language]
    if isinstance(callback.message, Message):
        await edit_buttoned_message(
            callback.message,
            state,
            locale.language_set,
            make_next_button(locale.btn_continue),
        )
    await callback.answer()
