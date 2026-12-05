from datetime import UTC, datetime

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, User
from opentelemetry import trace

from wiederholen.bot.commands.topics import describe_selected_groups
from wiederholen.bot.commands.wiederholen import make_next_button
from wiederholen.bot.l10n import (
    LOCALES,
    NEW_CHAT_LANGUAGE,
    get_language,
)
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    remember_buttoned_message,
)
from wiederholen.bot.topic_selection import to_stored_selection
from wiederholen.school import LANGUAGES, Course, Language

router = Router()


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


def _new_chat_language(user: User | None) -> Language:
    # Only the part before the first "-", so that the rest of the tag, such as
    # "-br" in "pt-br", can't turn a known language into an unknown one
    code = user.language_code if user is not None else None
    primary = (code or "").split("-")[0].lower()
    return primary if primary in LANGUAGES else NEW_CHAT_LANGUAGE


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
    # learner's Telegram app (docs/bot.md, "The language of a new chat").
    data = await state.get_data()
    span = trace.get_current_span()
    span.set_attribute("telegram.start.new_chat", not data)
    parsed = None if data else _parse_payload(command.args, course)
    if data:
        language, groups = get_language(data), []
    else:
        if parsed is None:
            language, groups = _new_chat_language(message.from_user), []
        else:
            language, groups = parsed
            span.set_attribute("telegram.start.language", language)
        # The first /start of a chat is its onboarding (docs/bot.md, "The
        # language of a new chat")
        new_chat_data = {
            "language": language,
            "boarded_at": datetime.now(UTC).isoformat(),
        }
        if groups:
            new_chat_data["topic_groups"] = to_stored_selection(groups, course)
            # Only ids that the course has, never text from the link itself
            span.set_attribute("telegram.start.topic_groups", groups)
        await state.update_data(new_chat_data)
    await clear_stale_buttons(message.bot, message.chat.id, state)
    locale = LOCALES[language]
    text = greeting[language] if greeting else locale.start
    if groups:
        text += (
            f"\n\n{describe_selected_groups(course, groups, language)}"
            f"\n{locale.topics_change_hint}"
        )
    sent = await message.answer(
        text,
        reply_markup=make_next_button(
            locale.btn_continue if data else locale.btn_start
        ),
    )
    await remember_buttoned_message(state, sent)
