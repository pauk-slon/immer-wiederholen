import asyncio
import logging
from datetime import timedelta
from typing import Final

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.school import (
    Course,
    Language,
    ReminderKind,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
)
from wiederholen.tracing import configure_tracing, default_tracer, instrument_redis

from .bootstrap import load_bot_course_and_storage
from .chat_membership import is_bot_blocked, mark_bot_blocked
from .l10n import LOCALES, Locale, append_streak_line, get_language
from .pending_buttons import clear_stale_buttons, remember_buttoned_message
from .reminder_settings import SNOOZE_INTERVAL, SNOOZE_REMINDER, get_remind_after
from .topic_selection import restrict_to_selected_groups

logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS: Final = 15 * 60
# The snoozed reminder can come one poll interval after the end of the snooze
SNOOZE_MARGIN: Final = SNOOZE_INTERVAL + timedelta(seconds=POLL_INTERVAL_SECONDS)


def _format_reminder(tutor: Tutor, kind: ReminderKind, language: Language) -> str:
    locale = LOCALES[language]
    if kind is ReminderKind.comeback:
        return f"{locale.reminder_comeback_text}\n\n{locale.reminder_turn_off_hint}"
    streak = tutor.streak()
    # "With practice: 0" would read as a reproach
    line = (
        locale.reminder_practice_streak_text
        if streak is not None and streak.practice_days > 0
        else locale.reminder_streak_text
    )
    return append_streak_line(locale.reminder_text, streak, language, line)


def _make_reminder_buttons(locale: Locale, *, can_snooze: bool) -> InlineKeyboardMarkup:
    if not can_snooze:
        start = InlineKeyboardButton(text=locale.btn_start, callback_data=NEXT_EXERCISE)
        return InlineKeyboardMarkup(inline_keyboard=[[start]])
    start = InlineKeyboardButton(
        text=locale.btn_start, callback_data=NEXT_EXERCISE, style=RECOMMENDED
    )
    snooze = InlineKeyboardButton(text=locale.btn_snooze, callback_data=SNOOZE_REMINDER)
    return InlineKeyboardMarkup(inline_keyboard=[[start, snooze]])


async def _remind_chat(
    bot: Bot,
    fsm_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    course: Course,
    chat_id: int,
    student_id: str,
) -> None:
    with default_tracer.start_as_current_span(
        "reminder.check_chat",
        attributes={
            "telegram.chat_id": chat_id,
            "reminder.sent": False,
            "reminder.bot_blocked": False,
        },
    ) as span:
        # language, the /reminders interval and the learner's /topics
        # selection live in aiogram's own FSM data, not the student_record —
        # this is the one point
        # reminder.py still needs a real aiogram storage for (see
        # docs/storage.md). The same FSMContext also backs
        # clear_stale_buttons()/remember_buttoned_message() below —
        # reminder.py has no incoming Message the way a command handler does,
        # but a StorageKey built from bot_id/chat_id/user_id is exactly what
        # FSMContext wraps either way, so the pending_buttons helpers work
        # identically here.
        state = FSMContext(
            storage=fsm_storage,
            key=StorageKey(bot_id=bot.id, chat_id=chat_id, user_id=chat_id),
        )
        data = await state.get_data()
        if is_bot_blocked(data):
            # Already known from a my_chat_member update or an earlier 403 —
            # no point asking Telegram again just to be refused.
            span.set_attribute("reminder.bot_blocked", True)
            return
        if (remind_after := get_remind_after(data)) is None:
            return
        language = get_language(data)
        locale = LOCALES[language]
        # Only what /wiederholen would actually show counts — otherwise a
        # learner who deselected a group would keep being nudged about it.
        course = restrict_to_selected_groups(course, data)
        async with student_record_book.check_out(student_id) as student_record:
            tutor = Tutor(course, student_record)
            if (kind := tutor.due_reminder(remind_after)) is None:
                return
            span.set_attribute("reminder.kind", kind.value)
            try:
                # Clears whatever button group is still attached to an earlier
                # message (e.g. a "Следующее задание" prompt the learner never
                # tapped) before attaching a fresh one here — without this, a
                # reminder used to leave that old button dangling forever, the
                # same problem clear_stale_buttons() already solves for every
                # command entry point (see its own module docstring). Both
                # calls can raise TelegramForbiddenError for the same
                # underlying reason (the chat blocked the bot), so one
                # try/except covers both rather than duplicating the same
                # catch twice.
                await clear_stale_buttons(bot, chat_id, state)
                sent = await bot.send_message(
                    chat_id,
                    _format_reminder(tutor, kind, language),
                    reply_markup=_make_reminder_buttons(
                        locale, can_snooze=tutor.can_snooze(SNOOZE_MARGIN)
                    ),
                )
            except TelegramForbiddenError:
                # Covers learners who blocked the bot before my_chat_member
                # updates were handled (or a missed one): remembered so later
                # sweeps skip them until an unblock update clears it.
                logger.info("Chat %s blocked the bot, skipping", chat_id)
                span.set_attribute("reminder.bot_blocked", True)
                await mark_bot_blocked(state)
                return
            span.set_attribute("reminder.sent", True)
            tutor.record_reminder_sent()
            await remember_buttoned_message(state, sent)
            # No explicit save here — student_record_book.check_out() persists the
            # record_reminder_sent() mutation on exit; the two early returns
            # above left the student_record untouched, so open() writes nothing for
            # them.


async def tick(
    bot: Bot,
    fsm_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    course: Course,
) -> None:
    with default_tracer.start_as_current_span("reminder.tick"):
        async for identifier, student_id in student_identity_store.iter_identifiers(
            "telegram"
        ):
            chat_id = int(identifier)
            try:
                await _remind_chat(
                    bot, fsm_storage, student_record_book, course, chat_id, student_id
                )
            except Exception:
                logger.exception("Failed to process reminder for chat %s", chat_id)


async def run(
    bot: Bot,
    fsm_storage: RedisStorage,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    course: Course,
) -> None:
    while True:
        await tick(
            bot, fsm_storage, student_record_book, student_identity_store, course
        )
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


async def main() -> None:
    configure_tracing()
    instrument_redis()
    bot, course, fsm_storage, student_record_book, student_identity_store = (
        load_bot_course_and_storage()
    )
    await run(bot, fsm_storage, student_record_book, student_identity_store, course)


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())
