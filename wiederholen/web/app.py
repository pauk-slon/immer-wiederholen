import logging
import os
import random
import secrets
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from litestar import Litestar, Request, get, post
from litestar.config.cors import CORSConfig
from litestar.datastructures import State
from litestar.exceptions import HTTPException
from litestar.params import JSONBody
from litestar.plugins.opentelemetry import OpenTelemetryConfig, OpenTelemetryPlugin
from litestar.response import Redirect, Response
from litestar.static_files import create_static_files_router
from opentelemetry import trace

_STATIC_DIR: Final = Path(__file__).parent / "static"

logger = logging.getLogger(__name__)

from wiederholen.school import (
    Course,
    Exercise,
    Language,
    StudentID,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
    shuffle_word_bank,
)
from wiederholen.web.bootstrap import load_bot_token, load_web_course_and_storage
from wiederholen.web.session import WebSessionStore
from wiederholen.web.telegram_login import (
    InvalidTelegramLoginError,
    validate_telegram_login,
)
from wiederholen.web.web_student_id import NotAWebStudentIdError, WebStudentID

_COOKIE_NAME: Final = "wiederholen_student_id"
_COOKIE_MAX_AGE_SECONDS: Final = 60 * 60 * 24 * 365  # a year — this is the whole point
# The maximum repetition interval plus a margin, so that a learner who comes
# back on schedule for a well-learned pair still finds the record (ADR 0038).
_ANONYMOUS_RECORD_TTL: Final = timedelta(days=Tutor.MAX_REPETITION_INTERVAL_DAYS + 30)


@dataclass
class NextExerciseRequest:
    topics: list[str]
    # None for the default language of the course
    language: Language | None = None


@dataclass
class ExerciseDTO:
    word: str
    topic: str
    question: str
    # None for a typed-input exercise (no distractors) — the widget should
    # render a text field instead of multiple-choice buttons. None for a
    # word_bank exercise too, whose tiles replace the options.
    choices: list[str] | None
    description: str | None
    instruction: str | None
    # Only set for an Exercise.word_bank exercise — its phrase chunks,
    # shuffled fresh for this response, for the widget's tap-to-arrange tile
    # UI. Joined with " " in a correct order, they give one of the answers,
    # the way check_answer() compares (Exercise.__post_init__ guarantees
    # that " ".join(word_bank) is the first answer, and that every other
    # answer is another order of the chunks without case), so the widget
    # just submits that joined string like any typed answer.
    word_bank: list[str] | None = None


@dataclass
class CheckAnswerRequest:
    answer: str
    # None for the default language of the course
    language: Language | None = None
    # Same topics the widget's own /api/exercise/next call for this exercise
    # used — WebSessionStore's "shown exercise" is scoped by (student_id,
    # topics), not just student_id, so this identifies *which* of a
    # student's possibly-several concurrent widget sessions (different
    # landing pages) this answer belongs to. See session.py's own comment
    # for why student_id alone isn't enough.
    topics: list[str] = field(default_factory=list)


@dataclass
class CheckAnswerResponse:
    correct: bool
    recall: str
    answer: str
    explanation: str


@dataclass
class RecallRequest:
    # None for the default language of the course
    language: Language | None = None
    # See CheckAnswerRequest.topics's own comment.
    topics: list[str] = field(default_factory=list)


@dataclass
class RecallDTO:
    question: str
    hint: str | None


@dataclass
class CheckRecallRequest:
    answer: str
    # See CheckAnswerRequest.topics's own comment.
    topics: list[str] = field(default_factory=list)


@dataclass
class CheckRecallResponse:
    correct: bool
    # The recall's own canonical answer text — recall.answer[0], the same
    # answer the bot's own answer_diff.correct() call gets — shown on a wrong
    # attempt. No diff-highlighting here (that's Telegram-HTML-specific);
    # the widget already shows a plain "correct answer: X" line for the
    # main exercise's own wrong answers, so this matches that precedent.
    answer: str


# A logged-in cookie carries an opaque per-browser token, never the real
# student_id directly — see docs/web-frontend.md's "Telegram login" for why.
_BROWSER_PREFIX: Final = "browser:"


async def _student_id_from_request(
    request: Request, student_identity_store: StudentIdentityStore
) -> tuple[StudentID, str]:
    """Returns `(student_id, cookie)`: the cookie value that identifies the
    learner, which is the request's own value when it resolved and a new
    anonymous id otherwise. Never the `student_id` of a logged-in learner.
    """
    raw = request.cookies.get(_COOKIE_NAME)
    if raw is not None:
        if raw.startswith(_BROWSER_PREFIX):
            student_id = await student_identity_store.resolve_student_id(
                "browser", raw.removeprefix(_BROWSER_PREFIX)
            )
            if student_id is not None:
                return student_id, raw
            # Falls through to the same fresh-anonymous-id fallback the
            # except branch below uses for a foreign web: cookie.
        else:
            try:
                student_id = WebStudentID.validate(raw)
                return student_id, student_id
            except NotAWebStudentIdError:
                pass
    student_id = WebStudentID.generate()
    return student_id, student_id


@asynccontextmanager
async def _check_out_record(
    student_record_book: StudentRecordBook, student_id: StudentID
) -> AsyncGenerator[dict]:
    # Every handler opens the record through this, so no handler can save
    # an anonymous record without its TTL.
    expire_after = (
        _ANONYMOUS_RECORD_TTL if WebStudentID.is_anonymous(student_id) else None
    )
    async with student_record_book.check_out(
        student_id, expire_after=expire_after
    ) as student_record:
        yield student_record


def _set_cookie(response: Response, value: str, cookie_domain: str) -> None:
    response.set_cookie(
        key=_COOKIE_NAME,
        value=value,
        domain=cookie_domain,
        max_age=_COOKIE_MAX_AGE_SECONDS,
        secure=True,
        httponly=True,
        samesite="lax",
    )


async def _remember_browser_login(
    response: Response,
    student_id: StudentID,
    student_identity_store: StudentIdentityStore,
    *,
    cookie_domain: str,
) -> None:
    # Always a fresh token, never one lifted back out of an incoming
    # cookie — see docs/web-frontend.md's "Telegram login" for why.
    token = secrets.token_urlsafe(32)
    await student_identity_store.link_identity(student_id, "browser", token)
    _set_cookie(response, f"{_BROWSER_PREFIX}{token}", cookie_domain)


def _safe_redirect_target(return_to: str, allowed_origins: list[str]) -> str:
    # return_to is attacker-controllable — open-redirect guard, see
    # docs/web-frontend.md's "Telegram login".
    if return_to.startswith("/") and not return_to.startswith("//"):
        return return_to
    origin = f"{urlsplit(return_to).scheme}://{urlsplit(return_to).netloc}"
    return return_to if origin in allowed_origins else "/"


@get("/api/auth/telegram/callback")
async def telegram_login_callback(request: Request, state: State) -> Response:
    bot_token: str = state["bot_token"]
    student_identity_store: StudentIdentityStore = state["student_identity_store"]
    # return_to is our own addition, not one of Telegram's signed fields —
    # must be popped before validate_telegram_login() sees it.
    query = dict(request.query_params)
    return_to = query.pop("return_to", "/")
    try:
        telegram_user_id = validate_telegram_login(query, bot_token)
    except InvalidTelegramLoginError as e:
        raise HTTPException(status_code=400, detail="invalid Telegram login") from e
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(telegram_user_id)
    )
    response = Redirect(_safe_redirect_target(return_to, state["allowed_origins"]))
    await _remember_browser_login(
        response,
        student_id,
        student_identity_store,
        cookie_domain=state["cookie_domain"],
    )
    return response


def _resolve_language(language: Language | None, course: Course) -> Language:
    # The model checks only that it's a language of the bot
    if language is None:
        return course.default_language
    if language not in course.languages:
        raise HTTPException(
            status_code=400, detail=f"the course has no language {language!r}"
        )
    return language


def _to_exercise_dto(
    exercise: Exercise, course: Course, language: Language
) -> ExerciseDTO:
    choices: list[str] | None = None
    # The widget arranges a word bank as tiles, so its distractors stay unused
    if exercise.distractors and not exercise.word_bank:
        choices = [*exercise.distractors, *course.shown_answers(exercise)]
        random.shuffle(choices)
    word_bank = (
        shuffle_word_bank(exercise.word_bank, exercise.answer)
        if exercise.word_bank
        else None
    )
    return ExerciseDTO(
        word=exercise.word,
        topic=exercise.topic,
        question=exercise.question,
        choices=choices,
        description=exercise.description[language] if exercise.description else None,
        instruction=course.topic_instructions.get(exercise.topic, {}).get(language),
        word_bank=word_bank,
    )


@post("/api/exercise/next", status_code=200)
async def next_exercise(
    data: JSONBody[NextExerciseRequest], request: Request, state: State
) -> Response[ExerciseDTO | None]:
    course: Course = state["course"]
    language = _resolve_language(data.language, course)
    student_record_book: StudentRecordBook = state["student_record_book"]
    session_store: WebSessionStore = state["session_store"]
    student_id, cookie = await _student_id_from_request(
        request, state["student_identity_store"]
    )

    # An empty topics list means "no restriction" — the whole course — not
    # "restrict to nothing": Course.restricted_to([]) would otherwise filter
    # every exercise out, since an empty frozenset matches no topic. This is
    # what lets the standalone app practice across the whole course without
    # needing to know (or send) every topic name up front, unlike a landing
    # page's embedded widget, which always names its own specific topics.
    restricted_course = course.restricted_to(data.topics) if data.topics else course
    lesson = await session_store.get_lesson(student_id, data.topics)
    async with _check_out_record(student_record_book, student_id) as student_record:
        exercise = Tutor(
            restricted_course, student_record, lesson=lesson
        ).next_exercise()

    body: ExerciseDTO | None = None
    if exercise is not None:
        await session_store.set_shown_exercise(student_id, data.topics, exercise)
        await session_store.set_lesson(student_id, data.topics, lesson)
        body = _to_exercise_dto(exercise, course, language)

    response = Response(body)
    # Set on every /next, not only for a new id, so the cookie lives a year
    # from the last visit, not from the first one.
    _set_cookie(response, cookie, state["cookie_domain"])
    return response


@post("/api/exercise/check", status_code=200)
async def check_answer(
    data: JSONBody[CheckAnswerRequest], request: Request, state: State
) -> Response[CheckAnswerResponse]:
    course: Course = state["course"]
    language = _resolve_language(data.language, course)
    student_record_book: StudentRecordBook = state["student_record_book"]
    session_store: WebSessionStore = state["session_store"]
    # No cookie handling here, unlike next_exercise: a successful
    # check_answer() requires a shown exercise to already exist for this
    # exact student_id, which only next_exercise() ever creates — so by the
    # time this call succeeds, the caller has necessarily already been
    # handed (and sent back) a real cookie from an earlier request.
    student_id, _ = await _student_id_from_request(
        request, state["student_identity_store"]
    )

    shown_exercise = await session_store.get_shown_exercise(student_id, data.topics)
    if shown_exercise is None:
        raise HTTPException(
            status_code=409,
            detail="no exercise currently shown for this student",
        )

    lesson = await session_store.get_lesson(student_id, data.topics)
    async with _check_out_record(student_record_book, student_id) as student_record:
        mark = Tutor(course, student_record, lesson=lesson).check_answer(
            shown_exercise, data.answer
        )
    await session_store.set_lesson(student_id, data.topics, lesson)

    return Response(
        CheckAnswerResponse(
            correct=mark.is_correct,
            recall=mark.recall.value,
            answer=course.shown_answer_text(shown_exercise),
            explanation=shown_exercise.explanation[language],
        )
    )


@post("/api/exercise/recall", status_code=200)
async def request_recall(
    data: JSONBody[RecallRequest], request: Request, state: State
) -> Response[RecallDTO]:
    course: Course = state["course"]
    language = _resolve_language(data.language, course)
    student_record_book: StudentRecordBook = state["student_record_book"]
    session_store: WebSessionStore = state["session_store"]
    student_id, _ = await _student_id_from_request(
        request, state["student_identity_store"]
    )

    shown_exercise = await session_store.get_shown_exercise(student_id, data.topics)
    if shown_exercise is None:
        raise HTTPException(
            status_code=409,
            detail="no exercise currently shown for this student",
        )

    # Tutor.request_recall() mutates student_record (records the shown
    # recall_question for repeat-avoidance, and — the first time an
    # *optional* recall is requested for a pair — halves its repetition
    # interval), the same side effects the bot's own _start_recall() relies
    # on; check_out() is what makes that mutation actually persist. Called
    # once per recall step, including retries — each call re-picks via
    # request_recall(), which already excludes the immediately-previous
    # recall_question when alternatives exist, so a retry naturally varies
    # like it does in the bot.
    async with _check_out_record(student_record_book, student_id) as student_record:
        recall = Tutor(course, student_record).request_recall(shown_exercise)

    await session_store.set_shown_recall(student_id, data.topics, recall)
    return Response(
        RecallDTO(
            question=recall.question,
            hint=recall.hint.get(language) if recall.hint else None,
        )
    )


@post("/api/exercise/recall/check", status_code=200)
async def check_recall(
    data: JSONBody[CheckRecallRequest], request: Request, state: State
) -> Response[CheckRecallResponse]:
    course: Course = state["course"]
    student_record_book: StudentRecordBook = state["student_record_book"]
    session_store: WebSessionStore = state["session_store"]
    student_id, _ = await _student_id_from_request(
        request, state["student_identity_store"]
    )

    shown_exercise = await session_store.get_shown_exercise(student_id, data.topics)
    shown_recall = await session_store.get_shown_recall(student_id, data.topics)
    if shown_exercise is None or shown_recall is None:
        raise HTTPException(
            status_code=409,
            detail="no recall currently shown for this student",
        )

    # check_recall() doesn't change student_record — same as the
    # bot's own comment on this — so check_out()'s own change-detection
    # skips the write on its own; no separate read-only path needed here.
    async with _check_out_record(student_record_book, student_id) as student_record:
        is_correct = Tutor(course, student_record).check_recall(
            shown_exercise, shown_recall, data.answer
        )

    return Response(
        CheckRecallResponse(correct=is_correct, answer=shown_recall.answer[0])
    )


@dataclass
class ClientErrorRequest:
    # Which widget.js step failed — a fixed set of names the client itself
    # chooses from (_reportClientError()'s own callers), not free text.
    step: str
    # The failed fetch's own HTTP status, when there was a response at all
    # (e.g. 409 — a stale WebSessionStore session, the most common real
    # cause) — absent for a fetch that never got a response back (offline,
    # DNS, timeout).
    status: int | None = None


@post("/api/client-error", status_code=204)
async def client_error(data: JSONBody[ClientErrorRequest]) -> None:
    # Best-effort, fire-and-forget from the client (see widget.js's own
    # _reportClientError(), which swallows any failure of this call too —
    # a broken error report must never itself become a new user-facing
    # error). Without this, a real failure in the wild is only visible as
    # a raw docker-logs access-log line (the 409 that prompted this
    # endpoint) with no way to tell what the learner's browser actually
    # did next, short of manually reproducing it. logger.warning() mirrors
    # the bot/reminder's own logging.warning() convention, for the same
    # signal without needing Honeycomb access; the span attributes are
    # what make it queryable there — this request already has its own
    # auto-instrumented span via OpenTelemetryPlugin (see create_app()),
    # so no manual span creation is needed, just attributes on it.
    logger.warning("Client-reported error: step=%s status=%s", data.step, data.status)
    span = trace.get_current_span()
    span.set_attribute("client.error.step", data.step)
    if data.status is not None:
        span.set_attribute("client.error.status", data.status)


def create_app() -> Litestar:
    course, student_record_book, session_store, student_identity_store = (
        load_web_course_and_storage()
    )
    bot_token = load_bot_token()
    widget_router = create_static_files_router(
        path="/widget", directories=[_STATIC_DIR]
    )
    # The standalone app (index.html/app.js — no fixed topics of its own,
    # see next_exercise()'s empty-topics handling above) at the root path.
    # html_mode serves index.html for "/", the same way a plain static host
    # would. A distinct name from widget_router's own default ("static") —
    # Litestar requires route handler names to be unique within one app.
    app_router = create_static_files_router(
        path="/",
        directories=[_STATIC_DIR / "app"],
        html_mode=True,
        name="app",
    )
    allowed_origins = os.environ["WEB_ALLOWED_ORIGINS"].split(",")
    return Litestar(
        route_handlers=[
            next_exercise,
            check_answer,
            request_recall,
            check_recall,
            client_error,
            telegram_login_callback,
            widget_router,
            app_router,
        ],
        state=State(
            {
                "course": course,
                "student_record_book": student_record_book,
                "session_store": session_store,
                "student_identity_store": student_identity_store,
                "bot_token": bot_token,
                "cookie_domain": os.environ["WEB_COOKIE_DOMAIN"],
                # Also used by _safe_redirect_target() — same trusted-origin
                # list as CORSConfig below.
                "allowed_origins": allowed_origins,
            }
        ),
        cors_config=CORSConfig(
            allow_origins=allowed_origins,
            allow_credentials=True,
        ),
        plugins=[OpenTelemetryPlugin(OpenTelemetryConfig())],
    )
