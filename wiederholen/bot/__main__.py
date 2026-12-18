import asyncio
import logging

from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import BotCommand

from wiederholen.tracing import configure_tracing, instrument_redis

from . import dispatcher
from .bootstrap import (
    check_lesson_recall_config,
    load_anthropic_client,
    load_bot_course_and_storage,
    load_bot_info,
    load_cue_store,
    load_feature_flags,
    load_greeting,
)
from .l10n import LOCALES
from .language_settings import get_new_chat_language

logger = logging.getLogger(__name__)


async def main() -> None:
    configure_tracing()
    instrument_redis()
    bot, course, storage, student_record_book, student_identity_store = (
        load_bot_course_and_storage()
    )
    feature_flags = load_feature_flags()
    anthropic_client = load_anthropic_client()
    check_lesson_recall_config(feature_flags, anthropic_client, course)
    bot_info_by_language = load_bot_info(course.languages)
    greeting = load_greeting(course.languages)
    cue_store = load_cue_store()
    dispatcher.fsm.storage = storage
    # Only the languages of the course. language_code=None sets the default
    # for every other app language, the one /start gives such a new chat
    targets = [(code, code) for code in course.languages] + [
        (None, get_new_chat_language(None, course))
    ]
    for language_code, language in targets:
        locale = LOCALES[language]
        try:
            if bot_info_by_language and (
                bot_info := bot_info_by_language.get(language)
            ):
                await bot.set_my_name(bot_info.name, language_code=language_code)
                await bot.set_my_description(
                    bot_info.description, language_code=language_code
                )
                await bot.set_my_short_description(
                    bot_info.short_description, language_code=language_code
                )
            await bot.set_my_commands(
                [
                    BotCommand(command="start", description=locale.cmd_start),
                    BotCommand(
                        command="wiederholen",
                        description=locale.cmd_wiederholen,
                    ),
                    BotCommand(command="progress", description=locale.cmd_progress),
                    BotCommand(command="topics", description=locale.cmd_topics),
                    BotCommand(command="lesson", description=locale.cmd_lesson),
                    BotCommand(command="reminders", description=locale.cmd_reminders),
                    BotCommand(command="language", description=locale.cmd_language),
                    BotCommand(command="reset", description=locale.cmd_reset),
                ],
                language_code=language_code,
            )
        except TelegramRetryAfter as e:
            logger.warning(
                "Rate limited setting bot info, skipping: retry in %ds",
                e.retry_after,
            )
    await dispatcher.start_polling(
        bot,
        course=course,
        student_record_book=student_record_book,
        student_identity_store=student_identity_store,
        feature_flags=feature_flags,
        anthropic_client=anthropic_client,
        cue_store=cue_store,
        greeting=greeting,
    )


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())
