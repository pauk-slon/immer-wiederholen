from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import LOCALES, append_streak_line, format_count, get_language
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    remember_buttoned_message,
)
from wiederholen.school import Course, StudentIdentityStore, StudentRecordBook, Tutor

router = Router()


@router.message(Command("progress"))
async def command_progress(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    data = await state.get_data()
    language = get_language(data)
    locale = LOCALES[language]
    # progress() and streak() are read-only (see wiederholen.school.tutoring.session) —
    # open() detects that nothing changed and skips the write on its own.
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(message.chat.id)
    )
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(course, student_record)
        progress = tutor.progress()
        streak = tutor.streak()
    text = locale.progress_text.format(
        remaining_today=format_count(
            progress.remaining_today,
            "exercises",
            language,
        ),
        new_today=format_count(progress.new_today, "words", language),
        learning=format_count(progress.learning, "words", language),
        mastered=format_count(progress.mastered, "words", language),
        answered_today=format_count(
            progress.answered_today,
            "exercises",
            language,
        ),
        answered_count=progress.answered_today,
        correct_today=progress.correct_today,
    )
    sent = await message.answer(
        append_streak_line(
            text, streak, language, locale.streak_text, locale.practice_streak_text
        ),
        reply_markup=make_next_button(locale.btn_continue),
    )
    await remember_buttoned_message(state, sent)
