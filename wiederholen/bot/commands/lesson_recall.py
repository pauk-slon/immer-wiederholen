import html
import logging
import time
import uuid
from typing import Final

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from anthropic import AsyncAnthropic
from opentelemetry import trace
from opentelemetry.trace import Span

from wiederholen.bot import answer_diff
from wiederholen.bot.button_styles import RECOMMENDED
from wiederholen.bot.commands.wiederholen import (
    LESSON_RECALL,
    NEXT_EXERCISE,
    SKIP_LESSON_RECALL,
    clear_exercise_state,
    handle_next_exercise,
    offers_lesson_recall,
    send_result,
    show_typing_while,
)
from wiederholen.bot.l10n import (
    LOCALES,
    Locale,
    format_practice_streak_line,
    get_language,
)
from wiederholen.bot.lesson_recall_limit import count_lesson_recall
from wiederholen.bot.pending_buttons import (
    clear_stale_buttons,
    forget_buttoned_message,
    remember_buttoned_message,
)
from wiederholen.bot.topic_selection import restrict_to_selected_groups
from wiederholen.school import (
    AIGenerationError,
    Course,
    CueStore,
    Exercise,
    LessonRecall,
    StudentIdentityStore,
    StudentRecordBook,
    TranslationCheck,
    Tutor,
    check_translation,
    generate_lesson_recall,
)
from wiederholen.tracing import default_tracer

logger = logging.getLogger(__name__)

router = Router()

# The value is older than the label, so buttons already sent still work
DONT_KNOW: Final = "__lesson_recall_skip__"
NEXT_SENTENCE: Final = "__lesson_recall_next__"

_MIN_CHANGED_WORDS_WITHOUT_MARKS: Final = 3
# The result repeats the translation, so a longer one wouldn't fit a message
_MAX_ANSWER_LENGTH: Final = 300
RESEND: Final = "__lesson_recall_resend__"

_ID_KEY: Final = "lesson_recall_id"
_LESSON_RECALL_KEY: Final = "lesson_recall"
_POSITION_KEY: Final = "lesson_recall_position"
_ANSWER_KEY: Final = "lesson_recall_answer"
_WAITING_SINCE_KEY: Final = "lesson_recall_waiting_since"
# Set after the first answered sentence, with the streak with practice that
# it gave, None after a break of the streak
_PRACTICED_KEY: Final = "lesson_recall_practiced"
_PRACTICE_DAYS_KEY: Final = "lesson_recall_practice_days"

# Longer than any model call, so a wait this long lost its handler,
# for example to a restart of the bot
_LOST_WAIT_SECONDS: Final = 90.0


class LessonRecallState(StatesGroup):
    generating = State()
    translating = State()
    checking = State()
    reading = State()


# The states after the generation, until the lesson recall ends
_STARTED_STATES: Final = frozenset(
    {
        LessonRecallState.translating.state,
        LessonRecallState.checking.state,
        LessonRecallState.reading.state,
    }
)


def _bot(message: Message) -> Bot:
    assert message.bot is not None
    return message.bot


def _keyboard(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def _dont_know_button(locale: Locale) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=locale.btn_lesson_recall_dont_know, callback_data=DONT_KNOW
    )


def _skip_button(locale: Locale) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=locale.btn_lesson_recall_skip, callback_data=DONT_KNOW
    )


def _next_exercise_button(locale: Locale) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=locale.cmd_wiederholen, callback_data=NEXT_EXERCISE
    )


def _require_client(anthropic_client: AsyncAnthropic | None) -> AsyncAnthropic:
    # check_lesson_recall_config() stops the bot at startup without it, or
    # without the course's lesson_recall.md
    assert anthropic_client is not None
    return anthropic_client


def _lesson_recall_locale(data: dict) -> Locale:
    return LOCALES[LessonRecall.from_dict(data[_LESSON_RECALL_KEY]).language]


async def _start_waiting(state: FSMContext, waiting: State) -> None:
    await state.set_state(waiting)
    await state.update_data({_WAITING_SINCE_KEY: time.time()})


def _wait_is_lost(data: dict) -> bool:
    return time.time() - data.get(_WAITING_SINCE_KEY, 0.0) >= _LOST_WAIT_SECONDS


async def _is_still_current(
    state: FSMContext,
    lesson_recall_id: str,
    expected: State,
    *,
    position: int | None = None,
) -> bool:
    # A command, a button or a second message can move the chat on while the
    # model works. Its result is dropped then
    data = await state.get_data()
    return (
        data.get(_ID_KEY) == lesson_recall_id
        and await state.get_state() == expected.state
        and (position is None or data.get(_POSITION_KEY) == position)
    )


async def _report_failed_generation(
    message: Message,
    state: FSMContext,
    locale: Locale,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    # The learner had nothing to practice with, so the day keeps the streak
    # with practice. Its mark must not cost the learner the message
    try:
        student_id = await student_identity_store.resolve_or_create_student_id(
            "telegram", str(message.chat.id)
        )
        async with student_record_book.check_out(student_id) as student_record:
            Tutor(course, student_record).record_lesson_recall_failure()
    except Exception as error:
        trace.get_current_span().record_exception(error)
        logger.warning("Failed to record a failed lesson recall", exc_info=True)
    await state.set_state(None)
    sent = await message.answer(
        locale.lesson_recall_generation_failed,
        reply_markup=_keyboard([_next_exercise_button(locale)]),
    )
    await remember_buttoned_message(state, sent)


async def _offer_check_retry(
    message: Message, state: FSMContext, locale: Locale
) -> None:
    # The answer stays, so the button sends it again
    await state.set_state(LessonRecallState.translating)
    sent = await message.answer(
        locale.lesson_recall_check_failed,
        reply_markup=_keyboard(
            [
                InlineKeyboardButton(
                    text=locale.btn_lesson_recall_resend,
                    callback_data=RESEND,
                    style=RECOMMENDED,
                ),
                _skip_button(locale),
            ],
        ),
    )
    await remember_buttoned_message(state, sent)


async def _send_sentence(message: Message, state: FSMContext, locale: Locale) -> None:
    data = await state.get_data()
    lesson_recall = LessonRecall.from_dict(data[_LESSON_RECALL_KEY])
    position = data[_POSITION_KEY]
    sent = await message.answer(
        locale.lesson_recall_sentence.format(
            position=position + 1,
            size=len(lesson_recall.sentences),
            text=lesson_recall.sentences[position].text,
        ),
        reply_markup=_keyboard([_dont_know_button(locale)]),
    )
    await remember_buttoned_message(state, sent)


def _shown_correction(check: TranslationCheck, answer: str) -> str | None:
    if check.correction and check.correction != answer.strip():
        return check.correction
    return None


def _offered_completion(check: TranslationCheck, answer: str) -> str | None:
    # A completion that differs only in case or punctuation adds nothing
    if (
        check.completion
        and answer_diff.count_changed_words(
            answer, check.completion, ignore_punctuation=True
        )[0]
    ):
        return check.completion
    return None


def _shown_completion(check: TranslationCheck, answer: str) -> str | None:
    # A completion that changes a word of a correct answer would contradict
    # the verdict
    completion = _offered_completion(check, answer)
    if completion and answer_diff.only_adds_words(
        answer, completion, ignore_punctuation=True
    ):
        return completion
    return None


def _completion_html(answer: str, completion: str) -> str:
    # Unlike a correction, every mark is an added word, so many marks still
    # show where the words are
    return answer_diff.correct(answer, [completion], ignore_punctuation=True).answer


def _correction_html(answer: str, correction: str) -> str:
    changed, total = answer_diff.count_changed_words(
        answer, correction, ignore_punctuation=True
    )
    # Many marks on most of the words don't show where the mistakes are
    if changed >= _MIN_CHANGED_WORDS_WITHOUT_MARKS and changed > total / 2:
        return html.escape(correction)
    diff = answer_diff.correct(answer, [correction], ignore_punctuation=True)
    return diff.mistake or diff.answer


def _quote(text_html: str) -> str:
    # Sets the sentence apart from the explanation below it
    return f"<blockquote>{text_html}</blockquote>"


def _reference_html(locale: Locale, reference: str) -> str:
    return locale.lesson_recall_reference.format(
        reference=_quote(html.escape(reference))
    )


async def _send_result_and_go_on(
    message: Message,
    state: FSMContext,
    locale: Locale,
    result_html: str,
) -> None:
    data = await state.get_data()
    lesson_recall = LessonRecall.from_dict(data[_LESSON_RECALL_KEY])
    position = data[_POSITION_KEY] + 1
    size = len(lesson_recall.sentences)
    if position < size:
        await state.update_data({_POSITION_KEY: position, _ANSWER_KEY: None})
        await state.set_state(LessonRecallState.reading)
        sent = await message.answer(
            result_html,
            parse_mode="HTML",
            reply_markup=_keyboard(
                [
                    InlineKeyboardButton(
                        text=locale.btn_next_sentence, callback_data=NEXT_SENTENCE
                    )
                ]
            ),
        )
        await remember_buttoned_message(state, sent)
        return
    trace.get_current_span().set_attribute("lesson_recall.finished", True)
    await clear_exercise_state(state, data)
    summary = format_practice_streak_line(
        data.get(_PRACTICE_DAYS_KEY) or 0, lesson_recall.language
    )
    sent = await send_result(
        message,
        result_html,
        summary,
        _keyboard(
            [
                InlineKeyboardButton(
                    text=locale.btn_next_lesson, callback_data=NEXT_EXERCISE
                )
            ]
        ),
    )
    await remember_buttoned_message(state, sent)


async def _show_next_sentence(
    message: Message, state: FSMContext, locale: Locale
) -> None:
    await state.set_state(LessonRecallState.translating)
    await _send_sentence(message, state, locale)


def _lesson_exercises(course: Course, finished_lesson: dict | None) -> list[Exercise]:
    exercises_by_key = {exercise.content_key: exercise for exercise in course.exercises}
    return [
        exercises_by_key[key]
        for key in (finished_lesson or {}).get("exercise_keys", [])
        if key in exercises_by_key
    ]


async def _start(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    anthropic_client: AsyncAnthropic | None,
    lesson_recall_id: str,
) -> None:
    data = await state.get_data()
    finished_lesson = data.get("finished_lesson")
    if finished_lesson is None:
        # A skip that came at almost the same time moved the chat on
        if await _is_still_current(
            state, lesson_recall_id, LessonRecallState.generating
        ):
            await state.set_state(None)
        return
    language = get_language(data, course)
    locale = LOCALES[language]
    exercises = _lesson_exercises(course, finished_lesson)
    if not exercises:
        await _report_failed_generation(
            message,
            state,
            locale,
            course,
            student_record_book,
            student_identity_store,
        )
        return
    client = _require_client(anthropic_client)
    wrong_exercise_keys = frozenset(finished_lesson.get("wrong_exercise_keys", []))
    first_answer_exercise_keys = frozenset(
        finished_lesson.get("first_answer_exercise_keys", [])
    )
    with default_tracer.start_as_current_span(
        "lesson_recall.generate",
        attributes={
            "lesson_recall.exercises": len(exercises),
            "lesson_recall.wrong_exercises": sum(
                exercise.content_key in wrong_exercise_keys for exercise in exercises
            ),
            "lesson_recall.first_answer_exercises": sum(
                exercise.content_key in first_answer_exercise_keys
                for exercise in exercises
            ),
        },
    ) as span:
        try:
            async with show_typing_while(_bot(message), message.chat.id):
                lesson_recall = await generate_lesson_recall(
                    client,
                    exercises,
                    wrong_exercise_keys=wrong_exercise_keys,
                    first_answer_exercise_keys=first_answer_exercise_keys,
                    guide=course.lesson_recall_guide_for(language),
                    language=language,
                )
        except AIGenerationError as error:
            span.set_attribute("lesson_recall.failure", str(error))
            lesson_recall = None
        else:
            span.set_attribute("lesson_recall.sentences", len(lesson_recall.sentences))
            _record_exercises(
                span, lesson_recall, wrong_exercise_keys, first_answer_exercise_keys
            )
            # Counted even if the chat moved on, because the model call is paid
            await state.update_data(count_lesson_recall(await state.get_data()))
    if not await _is_still_current(
        state, lesson_recall_id, LessonRecallState.generating
    ):
        return
    if lesson_recall is None:
        await _report_failed_generation(
            message,
            state,
            locale,
            course,
            student_record_book,
            student_identity_store,
        )
        return
    await state.update_data(
        {_LESSON_RECALL_KEY: lesson_recall.to_dict(), _POSITION_KEY: 0}
    )
    await state.set_state(LessonRecallState.translating)
    await _send_sentence(message, state, locale)


@router.callback_query(F.data == LESSON_RECALL)
async def handle_start(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feature_flags: dict[str, frozenset[int]] | None = None,
    anthropic_client: AsyncAnthropic | None = None,
    cue_store: CueStore | None = None,
) -> None:
    data = await state.get_data()
    current_state = await state.get_state()
    # A second tap on the same button, before the first one removed it
    if current_state == LessonRecallState.generating.state and not _wait_is_lost(data):
        await callback.answer(LOCALES[get_language(data, course)].lesson_recall_wait)
        return
    if current_state in _STARTED_STATES:
        await callback.answer()
        return
    # An old button or a used-up limit can't start a lesson recall, and the
    # learner still wants to go on
    message = callback.message
    if not isinstance(message, Message) or not offers_lesson_recall(
        anthropic_client,
        feature_flags,
        message.chat.id,
        data.get("finished_lesson"),
        data,
    ):
        await handle_next_exercise(
            callback,
            state,
            course,
            student_record_book,
            student_identity_store,
            cue_store=cue_store,
            feature_flags=feature_flags,
        )
        return
    # Before any call to Telegram, so that a second tap already sees it. The
    # id comes with the state, or a late result of an older start would pass
    # _is_still_current()
    lesson_recall_id = uuid.uuid4().hex
    await state.update_data(
        {
            _ID_KEY: lesson_recall_id,
            _PRACTICED_KEY: False,
            _PRACTICE_DAYS_KEY: None,
        }
    )
    await _start_waiting(state, LessonRecallState.generating)
    await message.edit_reply_markup(reply_markup=None)
    await forget_buttoned_message(state)
    await callback.answer()
    await _start(
        message,
        state,
        course,
        student_record_book,
        student_identity_store,
        anthropic_client,
        lesson_recall_id,
    )


@router.callback_query(F.data == SKIP_LESSON_RECALL)
async def handle_skip(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    feature_flags: dict[str, frozenset[int]] | None = None,
    cue_store: CueStore | None = None,
) -> None:
    current_state = await state.get_state()
    data = await state.get_data()
    generating = current_state == LessonRecallState.generating.state
    # A tap on "Start" came first, before it removed this button
    if current_state in _STARTED_STATES or (generating and not _wait_is_lost(data)):
        await callback.answer()
        return
    if generating:
        # A lost generation, or a later message would report it as failed
        await clear_exercise_state(state, data)
    else:
        # So that a tap on "Start" after this one no longer starts a lesson
        # recall
        await state.update_data(finished_lesson=None)
    await handle_next_exercise(
        callback,
        state,
        course,
        student_record_book,
        student_identity_store,
        cue_store=cue_store,
        feature_flags=feature_flags,
    )


def _record_exercises(
    span: Span,
    lesson_recall: LessonRecall,
    wrong_exercise_keys: frozenset[str],
    first_answer_exercise_keys: frozenset[str],
) -> None:
    used = lesson_recall.used_exercise_indexes()
    for index, exercise in enumerate(lesson_recall.exercises):
        span.add_event(
            "LessonRecallExercise",
            attributes={
                "word": exercise.word,
                "topic": exercise.topic,
                "used": index in used,
                "answered_wrong": exercise.content_key in wrong_exercise_keys,
                "first_answer": exercise.content_key in first_answer_exercise_keys,
            },
        )


async def _record_answer(
    span: Span,
    state: FSMContext,
    check: TranslationCheck | None,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    chat_id: int,
) -> None:
    # The answer is practice even if its check failed: the learner answered.
    # Only the first answered sentence of a lesson recall and mistakes need
    # the student record
    mistakes = check.mistakes if check is not None else []
    if check is not None:
        span.set_attribute("lesson_recall.mistakes", len(mistakes))
    practiced = (await state.get_data()).get(_PRACTICED_KEY, False)
    if practiced and not mistakes:
        return
    try:
        student_id = await student_identity_store.resolve_or_create_student_id(
            "telegram", str(chat_id)
        )
        async with student_record_book.check_out(student_id) as student_record:
            tutor = Tutor(course, student_record)
            streak = None if practiced else tutor.record_lesson_recall_answer()
            if mistakes:
                tutor.record_lesson_recall_mistakes(mistakes)
        if not practiced:
            await state.update_data(
                {
                    _PRACTICED_KEY: True,
                    _PRACTICE_DAYS_KEY: streak.practice_days
                    if streak is not None
                    else None,
                }
            )
    except Exception as error:
        span.record_exception(error)
        logger.warning("Failed to record a lesson recall answer", exc_info=True)


async def _check(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    anthropic_client: AsyncAnthropic | None,
    answer: str,
) -> None:
    client = _require_client(anthropic_client)
    data = await state.get_data()
    lesson_recall = LessonRecall.from_dict(data[_LESSON_RECALL_KEY])
    locale = LOCALES[lesson_recall.language]
    lesson_recall_id = data[_ID_KEY]
    position = data[_POSITION_KEY]
    await _start_waiting(state, LessonRecallState.checking)
    await state.update_data({_ANSWER_KEY: answer})
    await clear_stale_buttons(_bot(message), message.chat.id, state)
    practiced = lesson_recall.sentences[position].exercise_indexes
    with default_tracer.start_as_current_span(
        "lesson_recall.check",
        attributes={
            "lesson_recall.sentence_topics": [
                lesson_recall.exercises[index].topic for index in practiced
            ]
        },
    ) as span:
        try:
            async with show_typing_while(_bot(message), message.chat.id):
                check = await check_translation(
                    client,
                    lesson_recall,
                    position,
                    answer,
                    guide=course.lesson_recall_guide_for(lesson_recall.language),
                )
        except AIGenerationError as error:
            span.set_attribute("lesson_recall.failure", str(error))
            check = None
        else:
            span.set_attribute(
                "lesson_recall.verdict", "correct" if check.is_correct else "wrong"
            )
            if _offered_completion(check, answer):
                span.set_attribute(
                    "lesson_recall.completed",
                    _shown_completion(check, answer) is not None,
                )
            if not check.is_correct:
                span.set_attribute(
                    "lesson_recall.corrected",
                    _shown_correction(check, answer) is not None,
                )
        is_current = await _is_still_current(
            state, lesson_recall_id, LessonRecallState.checking, position=position
        )
        if is_current:
            await _record_answer(
                span,
                state,
                check,
                # A mistake doesn't bring back a topic that the learner
                # deselected in /topics
                restrict_to_selected_groups(course, data),
                student_record_book,
                student_identity_store,
                message.chat.id,
            )
    if not is_current:
        return
    if check is None:
        await _offer_check_retry(message, state, locale)
        return
    paragraphs = []
    if check.is_correct:
        mark = locale.correct_mark
        if completion := _shown_completion(check, answer):
            # The marks look like a correction, so the verdict comes first
            paragraphs.append(
                f"{locale.correct} "
                + locale.lesson_recall_completion.format(
                    completion=_quote(_completion_html(answer, completion))
                )
            )
            if check.explanation:
                paragraphs.append(html.escape(check.explanation))
        else:
            paragraphs.append(
                html.escape(check.explanation) if check.explanation else locale.correct
            )
    else:
        if correction := _shown_correction(check, answer):
            mark = locale.lesson_recall_correction_mark
            paragraphs.append(
                locale.lesson_recall_correction.format(
                    correction=_quote(_correction_html(answer, correction))
                )
            )
        else:
            mark = locale.wrong_mark
            reference = lesson_recall.sentences[position].reference
            paragraphs.append(_reference_html(locale, reference))
        if check.explanation:
            paragraphs.append(html.escape(check.explanation))
    await _send_result_and_go_on(
        message,
        state,
        locale,
        f"{mark} " + "\n\n".join(paragraphs),
    )


@router.message(LessonRecallState.translating, F.text, ~F.text.startswith("/"))
async def handle_translation(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    anthropic_client: AsyncAnthropic | None = None,
) -> None:
    assert message.text is not None
    if len(message.text.strip()) > _MAX_ANSWER_LENGTH:
        trace.get_current_span().set_attribute("lesson_recall.too_long", True)
        locale = _lesson_recall_locale(await state.get_data())
        await clear_stale_buttons(_bot(message), message.chat.id, state)
        await message.answer(
            locale.lesson_recall_too_long.format(limit=_MAX_ANSWER_LENGTH)
        )
        await _send_sentence(message, state, locale)
        return
    await _check(
        message,
        state,
        course,
        student_record_book,
        student_identity_store,
        anthropic_client,
        message.text,
    )


@router.callback_query(LessonRecallState.translating, F.data == RESEND)
async def handle_resend(
    callback: CallbackQuery,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
    anthropic_client: AsyncAnthropic | None = None,
) -> None:
    answer = (await state.get_data()).get(_ANSWER_KEY)
    message = callback.message
    if not answer or not isinstance(message, Message):
        await callback.answer()
        return
    await message.edit_reply_markup(reply_markup=None)
    await forget_buttoned_message(state)
    await callback.answer()
    await _check(
        message,
        state,
        course,
        student_record_book,
        student_identity_store,
        anthropic_client,
        answer,
    )


@router.callback_query(LessonRecallState.translating, F.data == DONT_KNOW)
async def handle_dont_know(callback: CallbackQuery, state: FSMContext) -> None:
    message = callback.message
    if not isinstance(message, Message):
        await callback.answer()
        return
    data = await state.get_data()
    lesson_recall = LessonRecall.from_dict(data[_LESSON_RECALL_KEY])
    locale = _lesson_recall_locale(data)
    sentence = lesson_recall.sentences[data[_POSITION_KEY]]
    span = trace.get_current_span()
    span.set_attribute("lesson_recall.skipped", True)
    span.set_attribute(
        "lesson_recall.sentence_topics",
        [lesson_recall.exercises[index].topic for index in sentence.exercise_indexes],
    )
    paragraphs = [_reference_html(locale, sentence.reference)]
    if sentence.explanation:
        paragraphs.append(html.escape(sentence.explanation))
    await message.edit_reply_markup(reply_markup=None)
    await forget_buttoned_message(state)
    await callback.answer()
    await _send_result_and_go_on(
        message,
        state,
        locale,
        f"{locale.learn_mark} " + "\n\n".join(paragraphs),
    )


@router.message(LessonRecallState.translating, ~F.text.startswith("/"))
async def handle_not_text(message: Message, state: FSMContext) -> None:
    await clear_stale_buttons(message.bot, message.chat.id, state)
    await _send_sentence(message, state, _lesson_recall_locale(await state.get_data()))


@router.callback_query(LessonRecallState.reading, F.data == NEXT_SENTENCE)
async def handle_next_sentence(callback: CallbackQuery, state: FSMContext) -> None:
    message = callback.message
    if not isinstance(message, Message):
        await callback.answer()
        return
    await message.edit_reply_markup(reply_markup=None)
    await forget_buttoned_message(state)
    await callback.answer()
    await _show_next_sentence(
        message, state, _lesson_recall_locale(await state.get_data())
    )


@router.message(LessonRecallState.reading, ~F.text.startswith("/"))
async def handle_while_reading(message: Message, state: FSMContext) -> None:
    # The learner hasn't seen the next sentence, so the message can't be its
    # translation
    await clear_stale_buttons(message.bot, message.chat.id, state)
    await _show_next_sentence(
        message, state, _lesson_recall_locale(await state.get_data())
    )


@router.callback_query(LessonRecallState.checking, F.data.in_({DONT_KNOW, RESEND}))
async def handle_button_while_checking(
    callback: CallbackQuery, state: FSMContext
) -> None:
    locale = _lesson_recall_locale(await state.get_data())
    await callback.answer(locale.lesson_recall_wait)


@router.callback_query(F.data.in_({DONT_KNOW, RESEND, NEXT_SENTENCE}))
async def handle_old_button(callback: CallbackQuery) -> None:
    await callback.answer()


@router.message(LessonRecallState.generating, ~F.text.startswith("/"))
@router.message(LessonRecallState.checking, ~F.text.startswith("/"))
async def handle_while_waiting(
    message: Message,
    state: FSMContext,
    course: Course,
    student_record_book: StudentRecordBook,
    student_identity_store: StudentIdentityStore,
) -> None:
    data = await state.get_data()
    is_generating = await state.get_state() == LessonRecallState.generating.state
    # There is no lesson recall yet to take the language from
    locale = (
        LOCALES[get_language(data, course)]
        if is_generating
        else _lesson_recall_locale(data)
    )
    if not _wait_is_lost(data):
        await message.answer(locale.lesson_recall_wait)
    elif is_generating:
        await _report_failed_generation(
            message,
            state,
            locale,
            course,
            student_record_book,
            student_identity_store,
        )
    else:
        await _offer_check_retry(message, state, locale)
