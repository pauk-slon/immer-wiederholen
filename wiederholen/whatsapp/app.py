"""A proof of concept of a WhatsApp frontend (Cloud API webhook). Exercises
and answers only: no settings, reminders, recalls or lesson recalls."""

import hashlib
import hmac
import logging
import os
import random
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Final

from litestar import Litestar, Request, get, post
from litestar.datastructures import State
from litestar.exceptions import PermissionDeniedException
from litestar.params import Parameter
from litestar.response import Response

from wiederholen.school import (
    Course,
    Exercise,
    Language,
    Mark,
    RedisStudentIdentityStore,
    RedisStudentRecordBook,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
    shuffle_word_bank,
)
from wiederholen.whatsapp.cloud_api import (
    BUTTON_TITLE_MAX,
    LIST_ROW_TITLE_MAX,
    MAX_BUTTONS,
    MAX_LIST_ROWS,
    CloudAPI,
)
from wiederholen.whatsapp.session import WhatsAppSessionStore
from wiederholen.whatsapp.texts import TEXTS

logger = logging.getLogger(__name__)

LESSON_SIZE: Final = 3
NEXT: Final = "next"
_ANSWER_PREFIX: Final = "a"


class Frontend:
    def __init__(
        self,
        course: Course,
        student_record_book: StudentRecordBook,
        student_identity_store: StudentIdentityStore,
        sessions: WhatsAppSessionStore,
        cloud_api: CloudAPI,
        language: Language,
    ) -> None:
        self.course = course
        self.student_record_book = student_record_book
        self.student_identity_store = student_identity_store
        self.sessions = sessions
        self.cloud_api = cloud_api
        # One language for the whole POC, for the bot's own texts and the
        # explanations of the course alike
        self.language = language
        self.texts = TEXTS[language]

    async def handle_message(self, message: dict) -> None:
        if not await self.sessions.claim_message(message["id"]):
            return
        wa_id = message["from"]
        reply_id, text = _read_message(message)
        session = await self.sessions.get(wa_id)
        exercise_dict = session.get("exercise")

        if reply_id == NEXT or exercise_dict is None:
            await self._send_next_exercise(wa_id, session)
            return

        exercise = Exercise.from_dict(exercise_dict)
        answer = _to_answer(exercise, session.get("choices", []), reply_id, text)
        if answer is None:
            # An old button or a message without text: show the exercise again
            await self._send_exercise(wa_id, exercise, session, counter=None)
            return
        await self._check_answer(wa_id, session, exercise, answer)

    async def _student_id(self, wa_id: str) -> str:
        return await self.student_identity_store.resolve_or_create_student_id(
            "whatsapp", wa_id
        )

    async def _send_next_exercise(self, wa_id: str, session: dict) -> None:
        lesson = session.setdefault("lesson", {})
        student_id = await self._student_id(wa_id)
        async with self.student_record_book.check_out(student_id) as student_record:
            tutor = Tutor(
                self.course.empty_selection,
                student_record,
                lesson=lesson,
                lesson_size=LESSON_SIZE,
            )
            exercise = tutor.next_exercise()
            if exercise is None:
                session.pop("exercise", None)
                await self.sessions.set(wa_id, session)
                await self.cloud_api.send_text(wa_id, self.texts.all_done)
                return
            progress = tutor.lesson_progress()
            counter = (
                (progress.position, progress.size)
                if progress is not None and progress.size >= 2
                else None
            )
            await self._send_exercise(wa_id, exercise, session, counter=counter)

    async def _send_exercise(
        self,
        wa_id: str,
        exercise: Exercise,
        session: dict,
        *,
        counter: tuple[int, int] | None,
    ) -> None:
        language = self.language
        text = f"❓ {exercise.question}"
        if counter is not None:
            text = f"{counter[0]}/{counter[1]} {text}"
        if exercise.word_bank and not exercise.distractors:
            chunks = " / ".join(shuffle_word_bank(exercise.word_bank, exercise.answer))
            text += f" ({chunks})"
        if exercise.description:
            text += f"\n💭 {exercise.description[language]}"
        instruction = self.course.topic_instructions.get(exercise.topic, {}).get(
            language
        )
        if instruction:
            text += f"\nℹ️ {instruction}"

        choices: list[str] = []
        if exercise.distractors:
            choices = [*exercise.distractors, *self.course.shown_answers(exercise)]
            random.shuffle(choices)
        session["exercise"] = exercise.to_dict()
        session["choices"] = choices
        await self.sessions.set(wa_id, session)

        ids = [
            f"{_ANSWER_PREFIX}:{exercise.content_key[:12]}:{i}"
            for i in range(len(choices))
        ]
        if not choices:
            await self.cloud_api.send_text(wa_id, f"{text}\n\n{self.texts.type_answer}")
        elif len(choices) <= MAX_BUTTONS and _fit(choices, BUTTON_TITLE_MAX):
            await self.cloud_api.send_buttons(wa_id, text, list(zip(ids, choices)))
        elif len(choices) <= MAX_LIST_ROWS and _fit(choices, LIST_ROW_TITLE_MAX):
            await self.cloud_api.send_list(
                wa_id, text, self.texts.options, list(zip(ids, choices))
            )
        else:
            numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(choices, 1))
            await self.cloud_api.send_text(
                wa_id, f"{text}\n\n{numbered}\n\n{self.texts.type_number_or_answer}"
            )

    async def _check_answer(
        self, wa_id: str, session: dict, exercise: Exercise, answer: str
    ) -> None:
        lesson = session.setdefault("lesson", {})
        student_id = await self._student_id(wa_id)
        async with self.student_record_book.check_out(student_id) as student_record:
            mark = Tutor(
                self.course, student_record, lesson=lesson, lesson_size=LESSON_SIZE
            ).check_answer(exercise, answer)
            session.pop("exercise")
            session.pop("choices", None)
            await self.sessions.set(wa_id, session)
            await self.cloud_api.send_buttons(
                wa_id,
                self._format_result(exercise, mark),
                [
                    (
                        NEXT,
                        self.texts.next_lesson
                        if mark.finished_lesson
                        else self.texts.next,
                    )
                ],
            )

    def _format_result(self, exercise: Exercise, mark: Mark) -> str:
        if mark.is_correct:
            text = self.texts.correct
        else:
            text = self.texts.wrong.format(
                answer=self.course.shown_answer_text(exercise)
            )
        text += f"\n\n{exercise.explanation[self.language]}"
        if mark.finished_lesson is not None:
            finished = mark.finished_lesson
            text += "\n\n" + self.texts.lesson_finished.format(
                correct=finished.correct, size=finished.size
            )
            if finished.extends_streak:
                text += self.texts.streak_extended
        return text


def _read_message(message: dict) -> tuple[str | None, str | None]:
    if message["type"] == "text":
        return None, message["text"]["body"].strip()
    if message["type"] == "interactive":
        interactive = message["interactive"]
        return interactive[interactive["type"]]["id"], None
    if message["type"] == "button":
        return None, message["button"]["text"]
    return None, None


def _to_answer(
    exercise: Exercise, choices: list[str], reply_id: str | None, text: str | None
) -> str | None:
    if reply_id is not None:
        parts = reply_id.split(":")
        if (
            len(parts) != 3
            or parts[0] != _ANSWER_PREFIX
            or not exercise.content_key.startswith(parts[1])
        ):
            return None
        return choices[int(parts[2])]
    if text and choices and text.isdigit() and 1 <= int(text) <= len(choices):
        return choices[int(text) - 1]
    return text or None


def _fit(choices: list[str], max_length: int) -> bool:
    return all(len(choice) <= max_length for choice in choices)


def _verify_signature(body: bytes, signature: str | None, app_secret: str) -> None:
    expected = (
        "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    if signature is None or not hmac.compare_digest(signature, expected):
        raise PermissionDeniedException("bad signature")


@get("/webhook", media_type="text/plain")
async def verify_webhook(
    state: State,
    mode: str = Parameter(query="hub.mode"),
    verify_token: str = Parameter(query="hub.verify_token"),
    challenge: str = Parameter(query="hub.challenge"),
) -> str:
    if mode != "subscribe" or not hmac.compare_digest(
        verify_token, state["verify_token"]
    ):
        raise PermissionDeniedException("bad verify token")
    return challenge


@post("/webhook", status_code=200)
async def receive_webhook(request: Request, state: State) -> Response[None]:
    body = await request.body()
    _verify_signature(
        body, request.headers.get("x-hub-signature-256"), state["app_secret"]
    )
    frontend: Frontend = state["frontend"]
    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                try:
                    await frontend.handle_message(message)
                except Exception:
                    # A 500 makes Meta deliver the whole batch again
                    logger.exception("Failed to handle a WhatsApp message")
    return Response(None)


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set")
    return value


def _load_language(course: Course) -> Language:
    language = os.environ.get("WHATSAPP_LANGUAGE") or course.default_language
    if language not in course.languages:
        raise RuntimeError(
            f"WHATSAPP_LANGUAGE={language!r} isn't a language of the course,"
            f" which has {', '.join(course.languages)}"
        )
    return language


def create_app() -> Litestar:
    course = Course.load(Path(os.environ.get("COURSE_PATH", "data")))
    student_record_book = RedisStudentRecordBook.from_url(
        os.environ["STUDENT_RECORD_STORAGE_URL"]
    )
    student_identity_store = RedisStudentIdentityStore.from_url(
        os.environ["STUDENT_IDENTITY_STORAGE_URL"]
    )
    sessions = WhatsAppSessionStore.from_url(os.environ["WHATSAPP_SESSION_STORAGE_URL"])
    cloud_api = CloudAPI(
        _required("WHATSAPP_TOKEN"), _required("WHATSAPP_PHONE_NUMBER_ID")
    )
    frontend = Frontend(
        course,
        student_record_book,
        student_identity_store,
        sessions,
        cloud_api,
        _load_language(course),
    )

    @asynccontextmanager
    async def lifespan(_: Litestar):
        yield
        await cloud_api.aclose()
        await sessions.aclose()

    return Litestar(
        route_handlers=[verify_webhook, receive_webhook],
        state=State(
            {
                "frontend": frontend,
                "verify_token": _required("WHATSAPP_VERIFY_TOKEN"),
                "app_secret": _required("WHATSAPP_APP_SECRET"),
            }
        ),
        lifespan=[lifespan],
    )
