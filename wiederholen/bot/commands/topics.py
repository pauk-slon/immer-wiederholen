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

from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import LOCALES, Locale, checkbox_option, get_language
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    remember_buttoned_message,
)
from wiederholen.bot.topic_selection import (
    get_area_groups,
    included_groups,
    to_stored_selection,
)
from wiederholen.school import Course, Language

router = Router()

TOGGLE_TOPIC_GROUP_PREFIX: Final = "__topic_group__:"
TOGGLE_TOPIC_AREA_PREFIX: Final = "__topic_area__:"
TOPICS_DONE: Final = "__topics_done__"
# The button that the area buttons replaced. An old /topics message can
# still have it
OLD_SELECT_ALL: Final = "__topic_groups_all__"
# Marks the button of an area, which the column of centered buttons would
# otherwise show as one more group
AREA_MARK: Final = "📚"


def _make_area_text(
    course: Course, area_id: str, included: list[str], language: Language
) -> str:
    groups = get_area_groups(course, area_id)
    checked = sum(group_id in included for group_id in groups)
    title = course.areas[area_id].title[language]
    # The count comes right after the title, because Telegram cuts a long
    # button at its end
    text = (
        f"{title} · {checked}/{len(groups)}"
        if 0 < checked < len(groups)
        else LOCALES[language].btn_topics_area.format(title=title)
    )
    return checkbox_option(f"{AREA_MARK} {text}", checked == len(groups))


def _make_topic_buttons(
    course: Course, included: list[str], language: Language, locale: Locale
) -> InlineKeyboardMarkup:
    # A check shows what the exercises come from
    rows: list[list[InlineKeyboardButton]] = []
    for area_id in course.areas:
        rows.append(
            [
                InlineKeyboardButton(
                    text=_make_area_text(course, area_id, included, language),
                    callback_data=f"{TOGGLE_TOPIC_AREA_PREFIX}{area_id}",
                )
            ]
        )
        rows.extend(
            [
                InlineKeyboardButton(
                    text=checkbox_option(
                        course.topic_groups[group_id].title[language],
                        group_id in included,
                    ),
                    callback_data=f"{TOGGLE_TOPIC_GROUP_PREFIX}{group_id}",
                )
            ]
            for group_id in get_area_groups(course, area_id)
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=locale.btn_topics_done,
                callback_data=TOPICS_DONE,
                style=RECOMMENDED,
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def describe_selected_groups(
    course: Course, selected: list[str], language: Language
) -> str:
    locale = LOCALES[language]
    parts: list[str] = []
    for area_id, area in course.areas.items():
        groups = get_area_groups(course, area_id)
        if set(groups) <= set(selected):
            parts.append(locale.topics_selected_area.format(title=area.title[language]))
        else:
            parts.extend(
                course.topic_groups[group_id].title[language]
                for group_id in groups
                if group_id in selected
            )
    return locale.topics_selected.format(topics=", ".join(parts))


async def _store_selection(
    state: FSMContext, groups: list[str], course: Course
) -> None:
    stored = to_stored_selection(groups, course)
    await state.update_data(
        topic_areas=stored.topic_areas, topic_groups=stored.topic_groups
    )


async def _show_selection(
    callback: CallbackQuery, course: Course, included: list[str], language: Language
) -> None:
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(
            reply_markup=_make_topic_buttons(
                course, included, language, LOCALES[language]
            )
        )
    await callback.answer()


@router.message(Command("topics"))
async def command_topics(message: Message, state: FSMContext, course: Course) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    data = await state.get_data()
    language = get_language(data, course)
    locale = LOCALES[language]
    if not course.topic_groups:
        await message.answer(locale.topics_unavailable)
        return
    sent = await message.answer(
        locale.topics_prompt,
        reply_markup=_make_topic_buttons(
            course, included_groups(data, course), language, locale
        ),
    )
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data.startswith(TOGGLE_TOPIC_GROUP_PREFIX))
async def handle_toggle_topic_group(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    assert callback.data is not None
    group_id = callback.data.removeprefix(TOGGLE_TOPIC_GROUP_PREFIX)
    data = await state.get_data()
    language = get_language(data, course)
    if group_id not in course.topic_groups:
        await callback.answer()
        return
    included = included_groups(data, course)
    if group_id in included:
        if len(included) == 1:
            # The selection would become the empty selection again
            await callback.answer(LOCALES[language].topics_keep_one)
            return
        included.remove(group_id)
    else:
        included.append(group_id)
    await _store_selection(state, included, course)
    await _show_selection(callback, course, included, language)


@router.callback_query(F.data.startswith(TOGGLE_TOPIC_AREA_PREFIX))
async def handle_toggle_topic_area(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    assert callback.data is not None
    area_id = callback.data.removeprefix(TOGGLE_TOPIC_AREA_PREFIX)
    data = await state.get_data()
    language = get_language(data, course)
    if area_id not in course.areas:
        await callback.answer()
        return
    area_groups = get_area_groups(course, area_id)
    included = included_groups(data, course)
    if set(area_groups) <= set(included):
        included = [group_id for group_id in included if group_id not in area_groups]
        if not included:
            locale = LOCALES[language]
            await callback.answer(
                locale.topics_keep_one_area
                if len(course.areas) > 1
                else locale.topics_keep_one
            )
            return
    else:
        included = [
            group_id
            for group_id in course.topic_groups
            if group_id in included or group_id in area_groups
        ]
    await _store_selection(state, included, course)
    await _show_selection(callback, course, included, language)


@router.callback_query(F.data == OLD_SELECT_ALL)
async def handle_old_select_all(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    # Shows the current buttons, so that the tap gets a reply
    data = await state.get_data()
    await _show_selection(
        callback, course, included_groups(data, course), get_language(data, course)
    )


@router.callback_query(F.data == TOPICS_DONE)
async def handle_topics_done(
    callback: CallbackQuery, state: FSMContext, course: Course
) -> None:
    data = await state.get_data()
    language = get_language(data, course)
    locale = LOCALES[language]
    included = included_groups(data, course)
    summary = (
        locale.topics_all_selected
        if set(included) == set(course.topic_groups)
        else describe_selected_groups(course, included, language)
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            summary, reply_markup=make_next_button(locale.btn_continue)
        )
        await remember_buttoned_message(state, callback.message)
    await callback.answer()
