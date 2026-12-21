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
from wiederholen.bot.topic_selection import get_selected_groups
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


def _get_mark(group_level: GroupLevel) -> str | None:
    if not group_level.is_started:
        return NOT_STARTED
    if group_level.level is None:
        return FEW_ANSWERS
    return None


def _format_group_level(
    group_level: GroupLevel, course: Course, language: Language
) -> str:
    title = html.escape(course.topic_groups[group_level.group_id].title[language])
    if (mark := _get_mark(group_level)) is not None:
        return f"{title}: {mark}"
    assert group_level.level is not None
    return f"{title}: {round(group_level.level * 100)}"


def _format_areas(
    group_levels: tuple[GroupLevel, ...], course: Course, language: Language
) -> list[str]:
    by_area: dict[str, list[GroupLevel]] = {}
    for group_level in group_levels:
        area_id = course.topic_groups[group_level.group_id].area
        by_area.setdefault(area_id, []).append(group_level)
    # A heading only tells areas apart
    if len(by_area) == 1:
        return [
            "\n".join(
                _format_group_level(group_level, course, language)
                for group_level in group_levels
            )
        ]
    return [
        "\n".join(
            [
                f"<b>{html.escape(area.title[language])}</b>",
                *(
                    _format_group_level(group_level, course, language)
                    for group_level in by_area[area_id]
                ),
            ]
        )
        for area_id, area in course.areas.items()
        if area_id in by_area
    ]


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
        progress = tutor.progress(selected_groups=get_selected_groups(data, course))
        streak = tutor.streak()
    blocks = [locale.progress_title]
    if progress.group_levels:
        marks = {_get_mark(group_level) for group_level in progress.group_levels}
        legend = [
            f"<i>{mark} — {text}</i>"
            for mark, text in (
                (NOT_STARTED, locale.progress_not_started),
                (FEW_ANSWERS, locale.progress_few_answers),
            )
            if mark in marks
        ]
        first, *others = _format_areas(progress.group_levels, course, language)
        if others:
            # Blank lines keep the areas apart, and the legend apart from the
            # last area
            legend_blocks = ["\n".join(legend)] if legend else []
            blocks.extend(
                [f"{locale.progress_levels_title}\n{first}", *others, *legend_blocks]
            )
        else:
            blocks.append("\n".join([locale.progress_levels_title, first, *legend]))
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
