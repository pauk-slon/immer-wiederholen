from typing import Final, assert_never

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
from wiederholen.bot.l10n import (
    LOCALES,
    format_duration,
    get_language,
    radio_option,
)
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    forget_buttoned_message,
    remember_buttoned_message,
)
from wiederholen.bot.reminder_settings import (
    REMIND_AFTER_HOURS_OPTIONS,
    REMINDERS_OFF,
    SNOOZE_INTERVAL,
    SNOOZE_REMINDER,
    get_remind_after_hours,
)
from wiederholen.school import (
    Course,
    Language,
    SnoozeResult,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
)

router = Router()

SET_REMIND_AFTER_PREFIX: Final = "__remind_after__:"


def _make_reminder_buttons(selected: int, language: Language) -> InlineKeyboardMarkup:
    locale = LOCALES[language]

    def button(text: str, hours: int) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=radio_option(text, hours == selected),
            callback_data=f"{SET_REMIND_AFTER_PREFIX}{hours}",
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                button(
                    locale.btn_remind_after.format(
                        hours=format_duration(hours, "hours", language)
                    ),
                    hours,
                )
                for hours in REMIND_AFTER_HOURS_OPTIONS
            ],
            [button(locale.btn_reminders_off, REMINDERS_OFF)],
        ]
    )


@router.message(Command("reminders"))
async def command_reminders(
    message: Message, state: FSMContext, course: Course
) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    data = await state.get_data()
    language = get_language(data, course)
    sent = await message.answer(
        LOCALES[language].reminders_prompt,
        reply_markup=_make_reminder_buttons(get_remind_after_hours(data), language),
    )
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data.startswith(SET_REMIND_AFTER_PREFIX))
async def handle_set_remind_after(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    assert callback.data is not None
    await state.update_data(
        remind_after_hours=int(callback.data.removeprefix(SET_REMIND_AFTER_PREFIX))
    )
    data = await state.get_data()
    language = get_language(data, course)
    locale = LOCALES[language]
    # Read back through get_remind_after_hours() so a stale or forged
    # callback value is reported as whatever the setting actually resolves to.
    hours = get_remind_after_hours(data)
    summary = (
        locale.reminders_off
        if hours == REMINDERS_OFF
        else locale.reminders_set.format(
            hours=format_duration(hours, "hours", language)
        )
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            summary, reply_markup=make_next_button(locale.btn_continue)
        )
        await remember_buttoned_message(state, callback.message)
    await callback.answer()


@router.callback_query(F.data == SNOOZE_REMINDER)
async def handle_snooze_reminder(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    locale = LOCALES[get_language(await state.get_data(), course)]
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(callback.from_user.id)
    )
    async with student_record_book.check_out(student_id) as student_record:
        result = Tutor(course, student_record).snooze(SNOOZE_INTERVAL)
        match result:
            case SnoozeResult.started:
                reply = locale.reminder_snoozed
                next_label = locale.btn_start_now
            case SnoozeResult.not_started:
                reply = locale.reminder_snooze_not_started
                # The learner practiced after the reminder
                next_label = locale.btn_continue
            case SnoozeResult.already_started:
                # The first tap replied, or failed before it could
                reply = None
                next_label = None
            case _:
                assert_never(result)
        if not isinstance(callback.message, Message):
            # Telegram no longer gives an old message, so the reply is a toast
            await callback.answer(reply)
            return
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
        await forget_buttoned_message(state)
        if reply is not None and next_label is not None:
            sent = await callback.message.answer(
                reply, reply_markup=make_next_button(next_label)
            )
            await remember_buttoned_message(state, sent)
        await callback.answer()
