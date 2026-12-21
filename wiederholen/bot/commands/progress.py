import html

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import LOCALES, format_streak_lines, get_language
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

NOT_STARTED = "🆕"
FEW_ANSWERS = "⏳"
SCORE_HIDDEN = "➖"


def _format_group_level(
    group_level: GroupLevel, course: Course, language: Language
) -> str:
    title = html.escape(
        LOCALES[language].progress_other_topics
        if group_level.group_id is None
        else course.topic_groups[group_level.group_id].title[language]
    )
    if not group_level.is_started:
        return f"{title}: {NOT_STARTED}"
    if group_level.is_score_hidden:
        return f"{title}: {SCORE_HIDDEN}"
    if group_level.level is None:
        return f"{title}: {FEW_ANSWERS}"
    return f"{title}: {round(group_level.level * 100)}"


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
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(message.chat.id)
    )
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(course, student_record)
        progress = tutor.progress()
        streak = tutor.streak()
    blocks = [locale.progress_title]
    if progress.group_levels:
        legend = []
        if any(not group_level.is_started for group_level in progress.group_levels):
            legend.append(f"<i>{NOT_STARTED} — {locale.progress_not_started}</i>")
        if any(
            group_level.is_started
            and group_level.level is None
            and not group_level.is_score_hidden
            for group_level in progress.group_levels
        ):
            legend.append(f"<i>{FEW_ANSWERS} — {locale.progress_few_answers}</i>")
        if any(
            group_level.is_started and group_level.is_score_hidden
            for group_level in progress.group_levels
        ):
            legend.append(f"<i>{SCORE_HIDDEN} — {locale.progress_score_hidden}</i>")
        blocks.append(
            "\n".join(
                [
                    locale.progress_levels_title,
                    *(
                        _format_group_level(group_level, course, language)
                        for group_level in progress.group_levels
                    ),
                    *legend,
                ]
            )
        )
    today = locale.progress_today.format(
        answered_count=progress.answered_today,
        correct_today=progress.correct_today,
    )
    blocks.append(
        "\n".join([today, *format_streak_lines(streak, language, locale.streak_text)])
    )
    sent = await message.answer(
        "\n\n".join(blocks),
        parse_mode="HTML",
        reply_markup=make_next_button(locale.btn_continue),
    )
    await remember_buttoned_message(state, sent)
