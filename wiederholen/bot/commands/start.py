from datetime import UTC, datetime
from typing import Final

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from opentelemetry import trace

from wiederholen.bot.commands.topics import describe_selected_groups
from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import (
    LOCALES,
    NEW_CHAT_LANGUAGE,
    get_language,
)
from wiederholen.bot.language_settings import (
    choose_language,
    get_app_language,
    get_language_to_offer,
)
from wiederholen.bot.onboarding import record_onboarding
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    remember_buttoned_message,
)
from wiederholen.bot.topic_selection import get_selected_groups, to_stored_selection
from wiederholen.school import LANGUAGES, Course, Language

router = Router()

OFFERED_LANGUAGE_PREFIX: Final = "__start_language__:"


def _parse_payload(
    payload: str | None, course: Course
) -> tuple[Language, list[str]] | None:
    # "ru" or "ru-verb_government-prepositions": the language, then topic
    # groups. Group ids have no "-". A group that the course doesn't have is
    # skipped, so a broken link gives a usual start
    if payload is None:
        return None
    language, *group_ids = payload.split("-")
    if language not in LANGUAGES:
        return None
    return language, [
        group_id for group_id in course.topic_groups if group_id in group_ids
    ]


def _make_greeting_text(
    language: Language,
    groups: list[str],
    course: Course,
    greeting: dict[Language, str] | None,
) -> str:
    locale = LOCALES[language]
    text = greeting[language] if greeting else locale.start
    if groups:
        text += (
            f"\n\n{describe_selected_groups(course, groups, language)}"
            f"\n{locale.topics_change_hint}"
        )
    return text


def _add_language_offer(
    markup: InlineKeyboardMarkup, offered: Language
) -> InlineKeyboardMarkup:
    # No style, because the step is optional
    button = InlineKeyboardButton(
        text=LOCALES[offered].btn_language_offer,
        callback_data=f"{OFFERED_LANGUAGE_PREFIX}{offered}",
    )
    return InlineKeyboardMarkup(inline_keyboard=[*markup.inline_keyboard, [button]])


@router.message(Command("start"))
async def command_start(
    message: Message,
    state: FSMContext,
    command: CommandObject,
    course: Course,
    greeting: dict[Language, str] | None = None,
) -> None:
    # A "start the bot" link can carry a language and topic groups as the
    # deep-link payload (t.me/<bot>?start=en-nouns), which Telegram delivers
    # as this command's args. The landing site links to the bot this way, so
    # that a learner continues with the topics of the page (#345).
    # The payload only sets up a new chat, one the bot stores nothing about
    # yet. It never changes the settings of a learner who already uses the
    # bot, because a learner can tap a link on a page in another
    # language (#282, ADR 0029). A missing "language" key isn't enough to
    # tell: a learner who never ran /language uses the default without
    # storing it. A new chat without a link gets the language of the
    # learner's Telegram app. A link in another language gets an offer of
    # the app language (docs/bot.md, "The language of a new chat").
    data = await state.get_data()
    span = trace.get_current_span()
    span.set_attribute("telegram.start.new_chat", not data)
    parsed = None if data else _parse_payload(command.args, course)
    offered = None
    if data:
        language, groups = get_language(data), []
    else:
        if parsed is None:
            app_language = get_app_language(message.from_user)
            language, groups = app_language or NEW_CHAT_LANGUAGE, []
        else:
            language, groups = parsed
            span.set_attribute("telegram.start.language", language)
            offered = get_language_to_offer(message.from_user, language)
        new_chat_data = {
            "language": language,
            **record_onboarding(datetime.now(UTC)),
        }
        if groups:
            new_chat_data["topic_groups"] = to_stored_selection(groups, course)
            # Only ids that the course has, never text from the link itself
            span.set_attribute("telegram.start.topic_groups", groups)
        await state.update_data(new_chat_data)
    await clear_stale_buttons(message.bot, message.chat.id, state)
    locale = LOCALES[language]
    text = _make_greeting_text(language, groups, course, greeting)
    markup = make_next_button(locale.btn_continue if data else locale.btn_start)
    if offered is not None:
        span.set_attribute("telegram.start.language_offer", offered)
        text += f"\n\n{LOCALES[offered].language_offer}"
        markup = _add_language_offer(markup, offered)
    sent = await message.answer(text, reply_markup=markup)
    await remember_buttoned_message(state, sent)


@router.callback_query(F.data.startswith(OFFERED_LANGUAGE_PREFIX))
async def handle_offered_language(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    greeting: dict[Language, str] | None = None,
) -> None:
    # The greeting again, in the new language, so that the learner doesn't
    # lose it
    assert callback.data is not None
    language = callback.data.removeprefix(OFFERED_LANGUAGE_PREFIX)
    if language not in LANGUAGES:
        await callback.answer()
        return
    await choose_language(state, language)
    if isinstance(callback.message, Message):
        groups = get_selected_groups(await state.get_data(), course)
        try:
            await callback.message.edit_text(
                _make_greeting_text(language, groups, course, greeting),
                reply_markup=make_next_button(LOCALES[language].btn_start),
            )
        except TelegramBadRequest as error:
            # A second tap, before the first edit reached the client
            if "message is not modified" not in error.message:
                raise
        else:
            await remember_buttoned_message(state, callback.message)
    await callback.answer()
