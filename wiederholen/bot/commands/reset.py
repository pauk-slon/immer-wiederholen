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

from wiederholen.bot.button_styles import DESTRUCTIVE
from wiederholen.bot.commands.wiederholen import end_lesson, make_next_button
from wiederholen.bot.l10n import LOCALES, Locale, get_language
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    remember_buttoned_message,
)
from wiederholen.school import (
    Course,
    StudentIdentityStore,
    StudentRecord,
    StudentRecordBook,
)

router = Router()

RESET_CONFIRM: Final = "__reset_confirm__"
RESET_CANCEL: Final = "__reset_cancel__"


def _make_confirm_buttons(locale: Locale) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=locale.reset_cancel_button, callback_data=RESET_CANCEL
                ),
                InlineKeyboardButton(
                    text=locale.reset_confirm_button,
                    callback_data=RESET_CONFIRM,
                    style=DESTRUCTIVE,
                ),
            ]
        ]
    )


@router.message(Command("reset"))
async def command_reset(message: Message, state: FSMContext, course: Course) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    language = get_language(await state.get_data(), course.languages)
    locale = LOCALES[language]
    sent = await message.answer(
        locale.reset_confirm_prompt,
        reply_markup=_make_confirm_buttons(locale),
    )
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data == RESET_CONFIRM)
async def handle_reset_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    course: Course,
) -> None:
    state_data = await state.get_data()
    language = get_language(state_data, course.languages)
    locale = LOCALES[language]
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(callback.from_user.id)
    )
    async with student_record_book.check_out(student_id) as student_record:
        StudentRecord.reset_progress(student_record)
    message = callback.message if isinstance(callback.message, Message) else None
    await end_lesson(state, state_data, message)
    if message is not None:
        await message.edit_text(
            locale.reset_done, reply_markup=make_next_button(locale.btn_start)
        )
        await remember_buttoned_message(state, message)
    await callback.answer()


@router.callback_query(F.data == RESET_CANCEL)
async def handle_reset_cancel(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    language = get_language(await state.get_data(), course.languages)
    locale = LOCALES[language]
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            locale.reset_cancelled, reply_markup=make_next_button(locale.btn_continue)
        )
        await remember_buttoned_message(state, callback.message)
    await callback.answer()
