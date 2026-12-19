import math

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
from wiederholen.school import (
    Course,
    GroupLevel,
    Language,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
)

router = Router()

_LEVEL_BAR_SIZE = 5


def _format_group_level(
    group_level: GroupLevel, course: Course, language: Language
) -> str:
    title = (
        LOCALES[language].progress_other_topics
        if group_level.group_id is None
        else course.topic_groups[group_level.group_id].title[language]
    )
    if group_level.next_level is None:
        return f"{title}: {group_level.reached_level} ✅"
    # Only whole segments, so the bar never shows more than the learner knows
    filled = math.floor(group_level.next_level.known_share * _LEVEL_BAR_SIZE)
    bar = "▰" * filled + "▱" * (_LEVEL_BAR_SIZE - filled)
    reached_level = group_level.reached_level
    progress = f"{bar} → {group_level.next_level.level}"
    return (
        f"{title}: {reached_level} {progress}"
        if reached_level
        else f"{title}: {progress}"
    )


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
    language = get_language(data, course)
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
        answered_today=format_count(progress.answered_today, "exercises", language),
        answered_count=progress.answered_today,
        correct_today=progress.correct_today,
    )
    if progress.group_levels:
        text += "\n\n" + "\n".join(
            [
                locale.progress_levels_title,
                *(
                    _format_group_level(group_level, course, language)
                    for group_level in progress.group_levels
                ),
            ]
        )
    sent = await message.answer(
        append_streak_line(text, streak, language, locale.streak_text),
        reply_markup=make_next_button(locale.btn_continue),
    )
    await remember_buttoned_message(state, sent)
