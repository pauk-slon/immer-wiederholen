from typing import Final

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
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
    remember_buttoned_message,
)
from wiederholen.school import LANGUAGES, Language

router = Router()

SET_LANGUAGE_PREFIX: Final = "__language__:"


def _make_language_buttons(selected: Language) -> InlineKeyboardMarkup:
    # Each name is in its own language, so that a learner who doesn't read
    # the current one still finds the right button
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=radio_option(LANGUAGE_NAMES[language], language == selected),
                    callback_data=f"{SET_LANGUAGE_PREFIX}{language}",
                )
                for language in LANGUAGE_NAMES
            ]
        ]
    )


@router.message(Command("language"))
async def command_language(message: Message, state: FSMContext) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    language = get_language(await state.get_data())
    sent = await message.answer(
        LOCALES[language].language_prompt,
        reply_markup=_make_language_buttons(language),
    )
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data.startswith(SET_LANGUAGE_PREFIX))
async def handle_set_language(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None
    language = callback.data.removeprefix(SET_LANGUAGE_PREFIX)
    if language not in LANGUAGES:
        await callback.answer()
        return
    await choose_language(state, language)
    locale = LOCALES[language]
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                locale.language_set,
                reply_markup=make_next_button(locale.btn_continue),
            )
        except TelegramBadRequest as error:
            # A second tap on the same menu, before the first edit reached
            # the client, asks for the same text again
            if "message is not modified" not in error.message:
                raise
        else:
            await remember_buttoned_message(state, callback.message)
    await callback.answer()
