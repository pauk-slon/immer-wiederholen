import asyncio
import contextlib
import html
import logging
import random
import re
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    User,
    WidgetQuery,
)
from anthropic import AsyncAnthropic
from opentelemetry import trace

from wiederholen.bot import answer_diff, word_order_card
from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.feature_flags import WORD_ORDER_CARDS_FLAG, has_feature
from wiederholen.bot.l10n import (
    LOCALES,
    Locale,
    append_streak_line,
    format_count,
    format_practice_streak_line,
    format_wait,
    get_language,
)
from wiederholen.bot.language_settings import (
    LANGUAGE_SETTLED,
    get_delayed_language_offer,
)
from wiederholen.bot.lesson_recall_limit import (
    STARTED_AT_KEY,
    has_lesson_recall_left,
    seconds_until_lesson_recall,
)
from wiederholen.bot.lesson_settings import get_first_lesson_size, get_lesson_size
from wiederholen.bot.onboarding import BOARDED_AT
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    forget_buttoned_message,
    remember_buttoned_message,
)
from wiederholen.bot.topic_selection import restrict_to_selected_groups
from wiederholen.school import (
    Course,
    CueStore,
    Exercise,
    Language,
    Mark,
    Recall,
    RecallMode,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
    shuffle_word_bank,
)

logger = logging.getLogger(__name__)

router = Router()

NEXT_EXERCISE: Final = "__next__"
RECALL: Final = "__recall__"
STUDY_MORE: Final = "__study_more__"
LESSON_RECALL: Final = "__lesson_recall__"
SKIP_LESSON_RECALL: Final = "__skip_lesson_recall__"

# Telegram's own limit for a photo's caption — well below the 4096 a plain
# text message gets. A question long enough to exceed it (word_bank's own
# parenthetical, description, instruction all appended — see
# _format_question()) falls back to a plain text message instead of a
# truncated caption; see _answer_with_optional_cue().
_PHOTO_CAPTION_LIMIT: Final = 1024

# Telegram doesn't send an empty message
_KEYBOARD_REMOVAL_TEXT: Final = "…"

# False shows the text in parentheses like the rest of the question
EMPHASIZE_TASK_MATERIAL: Final = True
_TASK_MATERIAL: Final = re.compile(r"\(([^()]+)\)")

# A smaller lesson gives too few sentences for the wait of a generation
_MIN_LESSON_RECALL_SIZE: Final = 3


class UserState(StatesGroup):
    answering = State()
    recalling = State()


# Lasting chat state living in FSM data alongside exercise state — it
# must outlive the state.clear() that ends each exercise, or e.g. the
# language silently reverts to the default after one answer.
_LASTING_CHAT_STATE_KEYS: Final = (
    "language",
    LANGUAGE_SETTLED,
    BOARDED_AT,
    "topic_areas",
    "topic_groups",
    "remind_after_hours",
    "lesson_size",
    # Not a setting: the lesson lasts for several exercises (see
    # wiederholen.school.tutoring.lesson)
    "lesson",
    STARTED_AT_KEY,
)


async def clear_exercise_state(state: FSMContext, state_data: dict) -> None:
    await state.clear()
    await state.update_data(
        {key: state_data[key] for key in _LASTING_CHAT_STATE_KEYS if key in state_data}
    )


def _shows_options(state_data: dict) -> bool:
    # A card shows a word bank as tiles, even if the exercise has distractors
    shown_exercise = state_data.get("shown_exercise")
    return (
        shown_exercise is not None
        and bool(Exercise.from_dict(shown_exercise).distractors)
        and state_data.get("shown_card") is None
    )


async def has_open_reply_keyboard(state: FSMContext, state_data: dict) -> bool:
    # The answer options stay open until the learner answers
    return (
        _shows_options(state_data)
        and await state.get_state() == UserState.answering.state
    )


async def end_lesson(
    state: FSMContext, state_data: dict, message: Message | None
) -> None:
    if message is not None and await has_open_reply_keyboard(state, state_data):
        await remove_reply_keyboard(message)
    await clear_exercise_state(
        state, {key: value for key, value in state_data.items() if key != "lesson"}
    )


def _get_options(exercise: Exercise, course: Course) -> list[str]:
    return [*exercise.distractors, *course.shown_answers(exercise)]


def _get_answer_input(
    exercise: Exercise, course: Course, answer_text: str, *, has_options: bool
) -> str:
    # Tells a tap on an option from typed text without recording the text
    if not has_options:
        return "typed"
    if answer_text in _get_options(exercise, course):
        return "option"
    return "typed_over_options"


def _make_reply_keyboard(exercise: Exercise, course: Course) -> ReplyKeyboardMarkup:
    options = _get_options(exercise, course)
    random.shuffle(options)
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=opt)] for opt in options],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def make_next_button(label: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=NEXT_EXERCISE,
                )
            ]
        ]
    )


def _make_study_more_button(locale: Locale) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=locale.btn_study_more,
                    callback_data=STUDY_MORE,
                )
            ]
        ]
    )


async def _send_nothing_due(
    message: Message, state: FSMContext, tutor: Tutor, language: Language
) -> None:
    locale = LOCALES[language]
    # Without new words over the limit, "One more lesson" would bring this
    # message back
    if tutor.has_new_words_over_limit():
        text, markup = locale.daily_limit_text, _make_study_more_button(locale)
    else:
        text, markup = locale.nothing_due_text, None
    sent = await message.answer(
        append_streak_line(text, tutor.streak(), language, locale.streak_text),
        reply_markup=markup,
    )
    if markup is None:
        await forget_buttoned_message(state)
    else:
        await remember_buttoned_message(state, sent)


def _make_recall_buttons(label: str, next_label: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=RECALL)],
            [
                InlineKeyboardButton(
                    text=next_label,
                    callback_data=NEXT_EXERCISE,
                )
            ],
        ]
    )


def _get_lesson_counter(tutor: Tutor) -> list[int] | None:
    # [position, size] for the question's "3/5", only in a lesson of
    # several exercises
    progress = tutor.lesson_progress()
    if progress is None or progress.size < 2:
        return None
    return [progress.position, progress.size]


def _get_finished_lesson(tutor: Tutor, mark: Mark) -> dict | None:
    # Kept as exercise state until the "N more" button comes, which can be
    # after a recall. Only a lesson of several exercises gets a summary
    finished_lesson = mark.finished_lesson
    if finished_lesson is None or finished_lesson.size < 2:
        return None
    streak = tutor.streak() if finished_lesson.extends_streak else None
    return {
        "size": finished_lesson.size,
        "streak_days": streak.days if streak is not None else None,
        "practice_days": streak.practice_days if streak is not None else None,
        "exercise_keys": list(finished_lesson.given_exercise_keys),
        "wrong_exercise_keys": list(finished_lesson.wrong_exercise_keys),
        "first_answer_exercise_keys": list(finished_lesson.first_answer_exercise_keys),
    }


def _lesson_recall_is_on(
    anthropic_client: AsyncAnthropic | None, lesson_size: int | None
) -> bool:
    # check_lesson_recall_config() makes sure that the client has a guide
    return (
        anthropic_client is not None
        and lesson_size is not None
        and lesson_size >= _MIN_LESSON_RECALL_SIZE
    )


def _make_practice_buttons(locale: Locale) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=locale.btn_lesson_recall_start,
                    callback_data=LESSON_RECALL,
                    style=RECOMMENDED,
                )
            ],
            # Below, so that a tap meant for the other button misses it. Some
            # apps ignore the style, and the place still shows the main step
            [
                InlineKeyboardButton(
                    text=locale.btn_recall_skip, callback_data=SKIP_LESSON_RECALL
                )
            ],
        ]
    )


def offers_lesson_recall(
    anthropic_client: AsyncAnthropic | None,
    feature_flags: dict[str, frozenset[int]] | None,
    chat_id: int,
    finished_lesson: dict | None,
    state_data: dict,
) -> bool:
    return (
        finished_lesson is not None
        and bool(finished_lesson.get("exercise_keys"))
        and _lesson_recall_is_on(anthropic_client, finished_lesson["size"])
        and has_lesson_recall_left(feature_flags, chat_id, state_data)
    )


def _lesson_summary_lines(
    finished_lesson: dict | None,
    language: Language,
    seconds_until_practice: float | None,
    *,
    gets_lesson_recall: bool,
) -> list[str]:
    if finished_lesson is None:
        return []
    locale = LOCALES[language]
    lines = []
    if finished_lesson["streak_days"] is not None:
        days = format_count(finished_lesson["streak_days"], "days", language)
        lines.append(locale.streak_text.format(days=days))
        # Before its lesson recall the streak with practice isn't final yet
        practice_line = (
            None
            if gets_lesson_recall
            else format_practice_streak_line(finished_lesson["practice_days"], language)
        )
        if practice_line is not None:
            lines.append(practice_line)
    if seconds_until_practice is not None:
        wait = format_wait(seconds_until_practice, language)
        lines.append(locale.lesson_recall_limit_text.format(wait=wait))
    return lines


async def send_result(
    message: Message,
    result_html: str,
    summary: str | None,
    reply_markup: InlineKeyboardMarkup,
) -> Message:
    if summary is None:
        return await message.answer(
            result_html, reply_markup=reply_markup, parse_mode="HTML"
        )
    await message.answer(result_html, parse_mode="HTML")
    return await message.answer(summary, reply_markup=reply_markup)


async def remove_reply_keyboard(message: Message) -> None:
    # A message with ReplyKeyboardRemove can't get inline buttons later
    assert message.bot is not None
    sent = await message.answer(
        _KEYBOARD_REMOVAL_TEXT,
        reply_markup=ReplyKeyboardRemove(),
        disable_notification=True,
    )
    try:
        await message.bot.delete_message(message.chat.id, sent.message_id)
    except TelegramAPIError:
        # The answer is already recorded, so the result must come anyway.
        # The learner only sees the short message
        logger.warning("Failed to delete the keyboard removal message", exc_info=True)


def _get_next_label(finished_lesson: dict | None, language: Language) -> str:
    # After a lesson, the "Next" button starts the next lesson
    locale = LOCALES[language]
    return locale.cmd_wiederholen if finished_lesson is None else locale.btn_next_lesson


async def _start_recall(
    state: FSMContext,
    language: Language,
    student_record: dict,
    shown_exercise_dict: dict,
    shown_exercise: Exercise,
    bot: Bot,
    chat_id: int,
    course: Course,
    *,
    skip_markup: InlineKeyboardMarkup | None = None,
) -> None:
    # student_record is mutated in place; whichever student_record_book.check_out() the
    # caller opened it under persists it on exit — this function itself
    # never touches the store.
    tutor = Tutor(course, student_record)
    recall = tutor.request_recall(shown_exercise)
    await state.set_state(UserState.recalling)
    await state.update_data(
        shown_exercise=shown_exercise_dict,
        shown_recall=recall.to_dict(),
        recall_is_skippable=skip_markup is not None,
    )
    await _send_recall_prompt(bot, chat_id, state, recall, language, skip_markup)


async def _send_recall_prompt(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    recall: Recall,
    language: Language,
    skip_markup: InlineKeyboardMarkup | None,
) -> None:
    sent = await bot.send_message(
        chat_id,
        _recall_prompt(recall, language, LOCALES[language]),
        reply_markup=skip_markup,
        parse_mode="HTML",
    )
    if skip_markup is not None:
        await remember_buttoned_message(state, sent)


def _make_skip_recall_button(locale: Locale) -> InlineKeyboardMarkup:
    return make_next_button(locale.btn_recall_skip)


def _render_question(question: str) -> str:
    text = html.escape(question)
    if EMPHASIZE_TASK_MATERIAL:
        text = _TASK_MATERIAL.sub(r"(<b>\1</b>)", text)
    return text


def _recall_prompt(recall: Recall, language: Language, locale: Locale) -> str:
    text = locale.recall_prompt.format(recall=_render_question(recall.question))
    hint = recall.hint.get(language) if recall.hint else None
    if hint:
        text += f"\n<i>{html.escape(hint)}</i>"
    return text


def _format_question(
    exercise: Exercise,
    language: Language,
    course: Course,
    *,
    hint_word: str | None = None,
    lesson_counter: list[int] | None = None,
    with_word_bank: bool = True,
) -> str:
    prefix = ""
    if lesson_counter is not None:
        position, size = lesson_counter
        prefix = f"{position}/{size} "
    text = f"{prefix}❓ {_render_question(exercise.question)}"
    # With distractors, the learner picks a whole order from the options
    if exercise.word_bank and with_word_bank and not exercise.distractors:
        # Reconstructs exactly the shape question's own hand-written
        # parenthetical hint used to have (see issue #191) — just shuffled
        # fresh on every render instead of frozen once at authoring time,
        # same as the web widget's own tile UI shuffles its copy.
        chunks = " / ".join(
            html.escape(chunk)
            for chunk in shuffle_word_bank(exercise.word_bank, exercise.answer)
        )
        text += f" ({chunks})"
    if exercise.description:
        text += f"\n💭 {html.escape(exercise.description[language])}"
    instruction = course.topic_instructions.get(exercise.topic, {}).get(language)
    if instruction:
        text += f"\nℹ️ {html.escape(instruction)}"
    if hint_word:
        hint_text = LOCALES[language].grammar_class_hint.format(word=hint_word)
        text += f"\n🔍 <tg-spoiler>{html.escape(hint_text)}</tg-spoiler>"
    return text


def _wrong_mark(locale: Locale, *, is_new: bool) -> str:
    if is_new:
        return locale.learn_mark
    return locale.wrong_mark


def _format_wrong(
    locale: Locale,
    template: str,
    user_text: str,
    answers: list[str],
    *,
    is_new: bool,
    ignore_punctuation: bool = False,
) -> str:
    correction = answer_diff.correct(
        user_text, answers, ignore_punctuation=ignore_punctuation
    )
    if correction.mistake is not None:
        text = locale.wrong_extra_letters.format(
            mistake=correction.mistake, answer=correction.answer
        )
    else:
        text = template.format(answer=correction.answer)
    return f"{_wrong_mark(locale, is_new=is_new)} {text}"


def _show_exercise_kwargs(exercise: Exercise, course: Course) -> dict:
    if exercise.distractors:
        return {"reply_markup": _make_reply_keyboard(exercise, course)}
    return {"reply_markup": ReplyKeyboardRemove()}


async def _answer_with_optional_cue(
    target: Message,
    text: str,
    exercise: Exercise,
    course: Course,
    cue_store: CueStore | None,
    **kwargs,
) -> None:
    # Only for topics the content repo has explicitly opted in via
    # topics.yaml's cue_generation flag (see Course.cue_generatable_topics):
    # whether an exercise's topic even has anything worth illustrating is a
    # decision made once for the topic, not implied by whatever else the
    # exercise happens to carry.
    cue_url = None
    if (
        cue_store is not None
        and exercise.topic in course.cue_generatable_topics
        and exercise.cue is not False
        and len(text) <= _PHOTO_CAPTION_LIMIT
    ):
        try:
            cue_url = await cue_store.get_cue_url(exercise)
        except Exception:
            # Best-effort, same shape as clear_stale_buttons()'s own
            # TelegramBadRequest swallowing: a failed cue lookup degrades
            # to the plain-text question rather than breaking the exercise
            # flow — a learner is never blocked from practicing by an R2
            # hiccup.
            logger.warning(
                "Failed to look up cue for exercise, falling back to text",
                exc_info=True,
            )
    if cue_url is not None:
        await target.answer_photo(cue_url, caption=text, **kwargs)
    else:
        await target.answer(text, **kwargs)


def _uses_cards(feature_flags: dict[str, frozenset[int]] | None, chat_id: int) -> bool:
    return has_feature(feature_flags or {}, WORD_ORDER_CARDS_FLAG, chat_id)


def _card_verdict(locale: Locale, *, is_correct: bool, is_new: bool) -> str:
    if is_correct:
        return f"{locale.correct_mark} {locale.correct}"
    return f"{_wrong_mark(locale, is_new=is_new)} {locale.wrong_order}"


async def _send_word_order_card(
    target: Message,
    exercise: Exercise,
    caption: str,
    locale: Locale,
    *,
    reply_keyboard_open: bool,
) -> dict | None:
    # None if the card can't hold the exercise, so the bot sends text
    assert exercise.word_bank is not None and target.bot is not None
    tiles = shuffle_word_bank(exercise.word_bank, exercise.answer)
    longest_verdict = max(
        (
            _card_verdict(locale, is_correct=is_correct, is_new=is_new)
            for is_correct in (True, False)
            for is_new in (True, False)
        ),
        key=lambda verdict: len(verdict.encode()),
    )
    if len(caption) > _PHOTO_CAPTION_LIMIT or not word_order_card.fits(
        tiles, longest_verdict
    ):
        return None
    if reply_keyboard_open:
        # A tap on an answer option would be a typed answer to the card
        await remove_reply_keyboard(target)
    sent = await target.bot.send_widget(
        chat_id=target.chat.id,
        html=word_order_card.CARD_HTML,
        chat_data=word_order_card.question_data(tiles),
        caption=caption,
        parse_mode="HTML",
        show_caption_above_media=True,
        allow_queries=True,
    )
    return {"message_id": sent.message_id, "tiles": tiles}


async def _send_question(
    target: Message,
    state: FSMContext,
    exercise: Exercise,
    language: Language,
    course: Course,
    cue_store: CueStore | None,
    *,
    hint_word: str | None,
    lesson_counter: list[int] | None,
    feature_flags: dict[str, frozenset[int]] | None,
    card_was_shown: bool,
    reply_keyboard_open: bool = False,
) -> None:
    # A card that the FSM data still holds must not take an answer to this
    # exercise, so card_was_shown makes the bot drop it
    shown_card = None
    # An illustration would need a message of its own above the card
    if (
        exercise.word_bank
        and exercise.topic not in course.cue_generatable_topics
        and _uses_cards(feature_flags, target.chat.id)
    ):
        shown_card = await _send_word_order_card(
            target,
            exercise,
            _format_question(
                exercise,
                language,
                course,
                hint_word=hint_word,
                lesson_counter=lesson_counter,
                with_word_bank=False,
            ),
            LOCALES[language],
            reply_keyboard_open=reply_keyboard_open,
        )
    if shown_card is not None or card_was_shown:
        await state.update_data(shown_card=shown_card)
    if shown_card is not None:
        return
    question_text = _format_question(
        exercise,
        language,
        course,
        hint_word=hint_word,
        lesson_counter=lesson_counter,
    )
    await _answer_with_optional_cue(
        target,
        question_text,
        exercise,
        course,
        cue_store,
        parse_mode="HTML",
        **_show_exercise_kwargs(exercise, course),
    )


async def _get_pending_exercise(
    state: FSMContext, data: dict, course: Course
) -> Exercise | None:
    # The shown exercise if it still waits for an answer. /wiederholen and
    # the "Next" button show it again, not the next one: otherwise a
    # learner could skip every exercise of a lesson and still finish it.
    # Unless /topics has deselected its topic since, which a lesson skips too
    if await state.get_state() != UserState.answering:
        return None
    shown_exercise = Exercise.from_dict(data["shown_exercise"])
    if not any(e.topic == shown_exercise.topic for e in course.exercises):
        return None
    return shown_exercise


async def _send_pending_question(
    target: Message,
    state: FSMContext,
    exercise: Exercise,
    data: dict,
    language: Language,
    course: Course,
    cue_store: CueStore | None,
    feature_flags: dict[str, frozenset[int]] | None,
) -> None:
    await _send_question(
        target,
        state,
        exercise,
        language,
        course,
        cue_store,
        hint_word=data.get("shown_hint_word"),
        lesson_counter=data.get("shown_lesson_counter"),
        feature_flags=feature_flags,
        card_was_shown=data.get("shown_card") is not None,
    )


_TYPING_INTERVAL_SECONDS: Final = 4  # Telegram's own indicator lasts ~5s


@contextlib.asynccontextmanager
async def show_typing_while(bot: Bot, chat_id: int) -> AsyncGenerator[None]:
    # Telegram's "typing..." indicator auto-expires after ~5s (or once a
    # message is sent), and a model call can easily run past that. Refresh
    # it on a loop in the background instead, cancelled once the call
    # finishes either way.
    async def _pulse() -> None:
        while True:
            await bot.send_chat_action(chat_id, "typing")
            await asyncio.sleep(_TYPING_INTERVAL_SECONDS)

    task = asyncio.create_task(_pulse())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@router.message(Command("wiederholen"))
async def command_wiederholen(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    cue_store: CueStore | None = None,
    feature_flags: dict[str, frozenset[int]] | None = None,
) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    data = await state.get_data()
    language = get_language(data, course)
    course = restrict_to_selected_groups(course, data)
    pending_exercise = await _get_pending_exercise(state, data, course)
    if pending_exercise is not None:
        await _send_pending_question(
            message,
            state,
            pending_exercise,
            data,
            language,
            course,
            cue_store,
            feature_flags,
        )
        return
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(message.chat.id)
    )
    lesson = dict(data.get("lesson") or {})
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(
            course,
            student_record,
            lesson=lesson,
            lesson_size=get_lesson_size(data),
            first_lesson_size=get_first_lesson_size(data),
        )
        exercise = tutor.next_exercise()
        if exercise is None:
            await _send_nothing_due(message, state, tutor, language)
            return
        hint_word = tutor.get_hint(exercise)
        lesson_counter = _get_lesson_counter(tutor)
        reply_keyboard_open = await has_open_reply_keyboard(state, data)
        await state.set_state(UserState.answering)
        await state.update_data(
            shown_exercise=exercise.to_dict(),
            shown_hint_word=hint_word,
            shown_lesson_counter=lesson_counter,
            lesson=lesson,
        )
        await _send_question(
            message,
            state,
            exercise,
            language,
            course,
            cue_store,
            hint_word=hint_word,
            lesson_counter=lesson_counter,
            feature_flags=feature_flags,
            card_was_shown=data.get("shown_card") is not None,
            reply_keyboard_open=reply_keyboard_open,
        )


async def _settle_language_offer(state: FSMContext, offered: Language | None) -> None:
    # Only after the delivery, so that an offer that the learner didn't get
    # comes again. Once only, whether the learner takes it or not
    if offered is None:
        return
    await state.update_data({LANGUAGE_SETTLED: True})
    trace.get_current_span().set_attribute("telegram.language_offer", offered)


@dataclass(frozen=True)
class _AnswerReply:
    is_correct: bool
    is_new: bool
    result_html: str
    summary: str | None
    # None before a required recall, which comes right after the result
    reply_markup: InlineKeyboardMarkup | None


# Sends the result and returns the message that got the buttons
type _DeliverReply = Callable[[_AnswerReply], Awaitable[Message | int | None]]


async def _check_answer(
    bot: Bot,
    *,
    chat_id: int,
    telegram_id: str,
    sender: User | None,
    answer_text: str,
    state: FSMContext,
    state_data: dict,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feature_flags: dict[str, frozenset[int]] | None,
    anthropic_client: AsyncAnthropic | None,
    deliver: _DeliverReply,
) -> None:
    await clear_exercise_state(state, state_data)
    language = get_language(state_data, course)
    shown_exercise = Exercise.from_dict(state_data["shown_exercise"])
    locale = LOCALES[language]
    explanation = html.escape(shown_exercise.explanation[language])
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", telegram_id
    )
    lesson = dict(state_data.get("lesson") or {})
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(course, student_record, lesson=lesson)
        mark = tutor.check_answer(shown_exercise, answer_text)
        finished_lesson = _get_finished_lesson(tutor, mark)
        # One decision for the button of the lesson recall and for the streak with
        # practice, in the same write as the answer
        gets_lesson_recall = offers_lesson_recall(
            anthropic_client, feature_flags, chat_id, finished_lesson, state_data
        )
        if gets_lesson_recall:
            tutor.record_lesson_recall_offered()
        await state.update_data(lesson=lesson, finished_lesson=finished_lesson)
        next_label = _get_next_label(finished_lesson, language)
        lesson_counter = state_data.get("shown_lesson_counter")
        seconds_until_practice = seconds_until_lesson_recall(
            feature_flags, chat_id, state_data
        )
        lesson_recall_left = seconds_until_practice is None
        has_lesson_recall = lesson_recall_left and _lesson_recall_is_on(
            anthropic_client, lesson_counter[1] if lesson_counter else None
        )
        limit_reached = (
            not lesson_recall_left
            and finished_lesson is not None
            and _lesson_recall_is_on(anthropic_client, finished_lesson["size"])
        )
        if limit_reached:
            trace.get_current_span().set_attribute("lesson_recall.limit_reached", True)
        # The lesson recall practices the mistakes of the lesson, so a lesson
        # with it gets no recall after an answer
        recall_mode = RecallMode.none if has_lesson_recall else mark.recall
        if mark.is_correct:
            result_html = f"{locale.correct_mark} {explanation}"
        else:
            wrong_line = _format_wrong(
                locale,
                locale.wrong,
                answer_text,
                course.shown_answers(shown_exercise),
                is_new=mark.is_new,
            )
            result_html = f"{wrong_line}\n\n{explanation}"
        blocks = []
        if lines := _lesson_summary_lines(
            finished_lesson,
            language,
            seconds_until_practice if limit_reached else None,
            gets_lesson_recall=gets_lesson_recall,
        ):
            blocks.append("\n".join(lines))
        offered = None
        if blocks or gets_lesson_recall:
            offered = get_delayed_language_offer(
                state_data, sender, datetime.now(UTC), course
            )
            if offered is not None:
                blocks.append(f"{LOCALES[offered].language_offer}: /language")
        if gets_lesson_recall:
            # Right above the buttons that it explains
            streak = tutor.streak()
            blocks.append(
                locale.lesson_recall_offer_keeps_streak
                if streak is not None and streak.practice_at_stake
                else locale.lesson_recall_offer
            )
        summary = "\n\n".join(blocks) or None
        if recall_mode == RecallMode.required:
            # The summary comes before the recall, without buttons. The recall
            # result doesn't repeat it
            await deliver(
                _AnswerReply(mark.is_correct, mark.is_new, result_html, summary, None)
            )
            await _settle_language_offer(state, offered)
            await _start_recall(
                state,
                language,
                student_record,
                state_data["shown_exercise"],
                shown_exercise,
                bot,
                chat_id,
                course,
            )
            return
        if gets_lesson_recall:
            reply_markup = _make_practice_buttons(locale)
        elif recall_mode == RecallMode.optional:
            reply_markup = _make_recall_buttons(locale.btn_recall, next_label)
        else:
            reply_markup = make_next_button(next_label)
        sent = await deliver(
            _AnswerReply(
                mark.is_correct, mark.is_new, result_html, summary, reply_markup
            )
        )
        await _settle_language_offer(state, offered)
        await state.update_data(shown_exercise=state_data["shown_exercise"])
        if sent is not None:
            await remember_buttoned_message(state, sent)


@router.message(UserState.answering, F.text, ~F.text.startswith("/"))
async def handle_answer(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feature_flags: dict[str, frozenset[int]] | None = None,
    anthropic_client: AsyncAnthropic | None = None,
) -> None:
    assert message.text is not None and message.bot is not None
    state_data = await state.get_data()
    has_options = _shows_options(state_data)
    answer_input = _get_answer_input(
        Exercise.from_dict(state_data["shown_exercise"]),
        course,
        message.text,
        has_options=has_options,
    )
    trace.get_current_span().set_attribute("exercise.answer_input", answer_input)

    async def deliver(reply: _AnswerReply) -> Message | None:
        if has_options:
            await remove_reply_keyboard(message)
        if reply.reply_markup is None:
            await message.answer(reply.result_html, parse_mode="HTML")
            if reply.summary is not None:
                await message.answer(reply.summary)
            return None
        return await send_result(
            message, reply.result_html, reply.summary, reply.reply_markup
        )

    await _check_answer(
        message.bot,
        chat_id=message.chat.id,
        telegram_id=str(message.chat.id),
        sender=message.from_user,
        answer_text=message.text,
        state=state,
        state_data=state_data,
        course=course,
        student_record_book=student_record_book,
        student_identity_store=student_identity_store,
        feature_flags=feature_flags,
        anthropic_client=anthropic_client,
        deliver=deliver,
    )


@router.widget_query()
async def handle_word_order_card(
    widget_query: WidgetQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feature_flags: dict[str, frozenset[int]] | None = None,
    anthropic_client: AsyncAnthropic | None = None,
) -> None:
    # check_answer() isn't idempotent, so only the card of the shown
    # exercise takes an answer, and only once
    state_data = await state.get_data()
    card = state_data.get("shown_card")
    chat = widget_query.chat
    order = (
        word_order_card.parse_order(widget_query.data, len(card["tiles"]))
        if card is not None
        else None
    )
    if (
        chat is None
        or card is None
        or order is None
        or card["message_id"] != widget_query.message_id
        or await state.get_state() != UserState.answering
    ):
        await widget_query.answer(word_order_card.INACTIVE)
        return
    assert widget_query.bot is not None
    bot = widget_query.bot
    language = get_language(state_data, course)
    locale = LOCALES[language]
    shown_exercise = Exercise.from_dict(state_data["shown_exercise"])
    word_bank = shown_exercise.word_bank
    assert word_bank is not None
    answer_tiles = [card["tiles"][index] for index in order]
    answer_text = " ".join(answer_tiles)

    async def deliver(reply: _AnswerReply) -> Message | int | None:
        verdict = _card_verdict(
            locale, is_correct=reply.is_correct, is_new=reply.is_new
        )
        if reply.is_correct:
            correct_tiles = None
        else:
            correct_tiles = word_order_card.correct_tiles(
                answer_tiles,
                course.shown_answers(shown_exercise),
                word_bank,
            )
        answered = word_order_card.answered_data(
            answer_tiles,
            correct_tiles,
            verdict,
            shown_exercise.explanation[language],
        )
        await widget_query.answer(answered.data)
        await bot.edit_message_widget_data(
            chat_id=chat.id, message_id=card["message_id"], chat_data=answered.data
        )
        # The buttons go on the last message of the result
        # Plain text, without parse_mode, so nothing to escape
        texts = []
        if not answered.explanation_fits:
            texts.append(shown_exercise.explanation[language])
        if reply.summary is not None:
            texts.append(reply.summary)
        for text in texts[:-1]:
            await bot.send_message(chat.id, text)
        if texts:
            sent = await bot.send_message(
                chat.id, texts[-1], reply_markup=reply.reply_markup
            )
            return sent if reply.reply_markup is not None else None
        if reply.reply_markup is None:
            return None
        try:
            await bot.edit_message_reply_markup(
                chat_id=chat.id,
                message_id=card["message_id"],
                reply_markup=reply.reply_markup,
            )
        except TelegramBadRequest:
            # It isn't known yet whether a widget message takes inline buttons
            logger.warning("Failed to add buttons to a word-order card", exc_info=True)
            return await bot.send_message(
                chat.id,
                reply.result_html,
                reply_markup=reply.reply_markup,
                parse_mode="HTML",
            )
        return card["message_id"]

    await _check_answer(
        bot,
        chat_id=chat.id,
        telegram_id=str(widget_query.from_user.id),
        sender=widget_query.from_user,
        answer_text=answer_text,
        state=state,
        state_data=state_data,
        course=course,
        student_record_book=student_record_book,
        student_identity_store=student_identity_store,
        feature_flags=feature_flags,
        anthropic_client=anthropic_client,
        deliver=deliver,
    )


@router.message(UserState.recalling, F.text, ~F.text.startswith("/"))
async def handle_recall(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    assert message.text is not None
    await clear_stale_buttons(message.bot, message.chat.id, state)
    state_data = await state.get_data()
    await clear_exercise_state(state, state_data)
    language = get_language(state_data, course)
    shown_recall = Recall.from_dict(state_data["shown_recall"])
    finished_lesson = state_data.get("finished_lesson")
    await state.update_data(
        shown_exercise=state_data["shown_exercise"],
        shown_recall=state_data["shown_recall"],
        finished_lesson=finished_lesson,
    )
    next_label = _get_next_label(finished_lesson, language)
    locale = LOCALES[language]
    # check_recall() doesn't change student_record, unlike request_recall()
    # in _start_recall() above — open() detects that nothing changed and
    # skips the write on its own, no separate read-only path needed here.
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(message.chat.id)
    )
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(course, student_record)
        if tutor.check_recall(
            Exercise.from_dict(state_data["shown_exercise"]),
            shown_recall,
            message.text,
        ):
            result_html = f"{locale.correct_mark} {locale.correct}"
            reply_markup = make_next_button(next_label)
        else:
            result_html = _format_wrong(
                locale,
                locale.recall_wrong,
                message.text,
                [shown_recall.answer[0]],
                is_new=False,
                ignore_punctuation=True,
            )
            reply_markup = _make_recall_buttons(locale.btn_recall_retry, next_label)
        sent = await message.answer(
            result_html, reply_markup=reply_markup, parse_mode="HTML"
        )
    await remember_buttoned_message(state, sent)


@router.message(UserState.recalling)
async def show_the_recall_again(
    message: Message,
    state: FSMContext,
    course: Course,
) -> None:
    # Not the fallback: its "next" button would skip the recall
    await clear_stale_buttons(message.bot, message.chat.id, state)
    state_data = await state.get_data()
    language = get_language(state_data, course)
    skip_markup = (
        _make_skip_recall_button(LOCALES[language])
        if state_data.get("recall_is_skippable")
        else None
    )
    assert message.bot is not None
    await _send_recall_prompt(
        message.bot,
        message.chat.id,
        state,
        Recall.from_dict(state_data["shown_recall"]),
        language,
        skip_markup,
    )


async def _respond_with_next_exercise(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    tutor: Tutor,
    lesson: dict,
    language: Language,
    locale: Locale,
    state_data: dict,
    *,
    cue_store: CueStore | None,
    feature_flags: dict[str, frozenset[int]] | None,
) -> None:
    # tutor already wraps the student_record its caller opened via
    # student_record_book.check_out() — this function only ever mutates through
    # tutor, so it never needs the store itself.
    exercise = tutor.next_exercise()
    if exercise is None:
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=None)
            await _send_nothing_due(callback.message, state, tutor, language)
        await callback.answer()
        return
    hint_word = tutor.get_hint(exercise)
    lesson_counter = _get_lesson_counter(tutor)
    reply_keyboard_open = await has_open_reply_keyboard(state, state_data)
    await state.set_state(UserState.answering)
    await state.update_data(
        shown_exercise=exercise.to_dict(),
        shown_hint_word=hint_word,
        shown_lesson_counter=lesson_counter,
        lesson=lesson,
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await forget_buttoned_message(state)
        await _send_question(
            callback.message,
            state,
            exercise,
            language,
            course,
            cue_store,
            hint_word=hint_word,
            lesson_counter=lesson_counter,
            feature_flags=feature_flags,
            card_was_shown=state_data.get("shown_card") is not None,
            reply_keyboard_open=reply_keyboard_open,
        )
    await callback.answer()


async def _respond_with_pending_exercise(
    callback: CallbackQuery,
    state: FSMContext,
    state_data: dict,
    course: Course,
    language: Language,
    cue_store: CueStore | None,
    feature_flags: dict[str, frozenset[int]] | None,
) -> bool:
    # A "Next" button that comes while an exercise waits for an answer, such
    # as the reminder's, shows that exercise again, as /wiederholen does
    pending_exercise = await _get_pending_exercise(state, state_data, course)
    if pending_exercise is None:
        return False
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await forget_buttoned_message(state)
        await _send_pending_question(
            callback.message,
            state,
            pending_exercise,
            state_data,
            language,
            course,
            cue_store,
            feature_flags,
        )
    await callback.answer()
    return True


@router.callback_query(F.data == NEXT_EXERCISE)
async def handle_next_exercise(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    cue_store: CueStore | None = None,
    feature_flags: dict[str, frozenset[int]] | None = None,
) -> None:
    state_data = await state.get_data()
    language = get_language(state_data, course)
    locale = LOCALES[language]
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(callback.from_user.id)
    )
    course = restrict_to_selected_groups(course, state_data)
    if await state.get_state() == UserState.recalling:
        # The learner skipped the recall
        await state.set_state(None)
    if await _respond_with_pending_exercise(
        callback, state, state_data, course, language, cue_store, feature_flags
    ):
        return
    lesson = dict(state_data.get("lesson") or {})
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(
            course,
            student_record,
            lesson=lesson,
            lesson_size=get_lesson_size(state_data),
            first_lesson_size=get_first_lesson_size(state_data),
        )
        await _respond_with_next_exercise(
            callback,
            state,
            course,
            tutor,
            lesson,
            language,
            locale,
            state_data,
            cue_store=cue_store,
            feature_flags=feature_flags,
        )


@router.callback_query(F.data == STUDY_MORE)
async def handle_study_more(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    cue_store: CueStore | None = None,
    feature_flags: dict[str, frozenset[int]] | None = None,
) -> None:
    state_data = await state.get_data()
    language = get_language(state_data, course)
    locale = LOCALES[language]
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(callback.from_user.id)
    )
    course = restrict_to_selected_groups(course, state_data)
    if await _respond_with_pending_exercise(
        callback, state, state_data, course, language, cue_store, feature_flags
    ):
        return
    lesson = dict(state_data.get("lesson") or {})
    async with student_record_book.check_out(student_id) as student_record:
        tutor = Tutor(
            course,
            student_record,
            lesson=lesson,
            lesson_size=get_lesson_size(state_data),
            first_lesson_size=get_first_lesson_size(state_data),
        )
        tutor.grant_new_word_budget()
        await _respond_with_next_exercise(
            callback,
            state,
            course,
            tutor,
            lesson,
            language,
            locale,
            state_data,
            cue_store=cue_store,
            feature_flags=feature_flags,
        )


@router.callback_query(F.data == RECALL)
async def handle_recall_request(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    state_data = await state.get_data()
    language = get_language(state_data, course)
    shown_exercise = Exercise.from_dict(state_data["shown_exercise"])
    locale = LOCALES[language]
    if isinstance(callback.message, Message):
        # The learner asked for this recall, after an optional offer or after
        # a wrong attempt, which already offered to go on
        assert callback.bot is not None
        skip_markup = _make_skip_recall_button(locale)
        await callback.message.edit_reply_markup(reply_markup=None)
        await forget_buttoned_message(state)
        student_id = await student_identity_store.resolve_or_create_student_id(
            "telegram", str(callback.from_user.id)
        )
        async with student_record_book.check_out(student_id) as student_record:
            await _start_recall(
                state,
                language,
                student_record,
                state_data["shown_exercise"],
                shown_exercise,
                callback.bot,
                callback.message.chat.id,
                course,
                skip_markup=skip_markup,
            )
    await callback.answer()
