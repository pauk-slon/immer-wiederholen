import random
from dataclasses import dataclass
from typing import Final

from opentelemetry.trace import Tracer

from wiederholen.school import (
    LANGUAGE_NAMES,
    Course,
    Exercise,
    Language,
    Mark,
    StudentID,
    StudentIdentityStore,
    StudentRecordBook,
    Tutor,
    get_area_groups,
    included_groups,
    restrict_to_selected_groups,
    shuffle_word_bank,
    to_stored_selection,
)
from wiederholen.tracing import default_tracer
from wiederholen.whatsapp.chat_store import WhatsAppChatStore
from wiederholen.whatsapp.cloud_api import (
    BUTTON_TITLE_MAX,
    LIST_ROW_TITLE_MAX,
    MAX_BUTTONS,
    MAX_LIST_ROWS,
    CloudAPI,
    ListRow,
)
from wiederholen.whatsapp.new_chat_language import get_new_chat_language
from wiederholen.whatsapp.texts import TEXTS, Texts

LESSON_SIZE: Final = 3
INTERACTIVE_BODY_MAX: Final = 1024

NEXT: Final = "next"
TOPICS: Final = "topics"
LANGUAGE: Final = "language"
_SET_LANGUAGE: Final = "lang"
_AREA: Final = "area"
_GROUP: Final = "group"
_ANSWER: Final = "a"

_COMMANDS: Final = {"/start": "start", "/topics": TOPICS, "/language": LANGUAGE}
# A reaction to a message of the bot isn't an answer, and showing the
# exercise again for it would only repeat the chat
_IGNORED_TYPES: Final = frozenset({"reaction"})
_EXERCISE_STATE_KEYS: Final = ("exercise", "choices", "counter")


@dataclass(frozen=True)
class TextMessage:
    text: str


@dataclass(frozen=True)
class ButtonsMessage:
    text: str
    buttons: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ListMessage:
    text: str
    button: str
    rows: tuple[ListRow, ...]


type Reply = TextMessage | ButtonsMessage | ListMessage


@dataclass(frozen=True)
class Action:
    # One of the reply ids above or "start", "text", "answer", "other". Only
    # this is traced, never the text that the learner typed
    kind: str
    value: str = ""


def read_action(message: dict) -> Action:
    if message["type"] == "text":
        text = message["text"]["body"].strip()
        command = _COMMANDS.get(text.lower())
        return Action(command) if command else Action("text", text)
    if message["type"] == "button":
        return Action("text", message["button"]["text"])
    if message["type"] != "interactive":
        return Action("other")
    interactive = message["interactive"]
    reply_id = interactive.get(interactive["type"], {}).get("id")
    if not isinstance(reply_id, str):
        return Action("other")
    if reply_id in (NEXT, TOPICS, LANGUAGE):
        return Action(reply_id)
    prefix, _, value = reply_id.partition(":")
    if prefix in (_SET_LANGUAGE, _AREA, _GROUP):
        return Action(prefix, value)
    if prefix == _ANSWER:
        return Action("answer", value)
    return Action("other")


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Frontend:
    def __init__(
        self,
        course: Course,
        student_record_book: StudentRecordBook,
        student_identity_store: StudentIdentityStore,
        chats: WhatsAppChatStore,
        cloud_api: CloudAPI,
        *,
        tracer: Tracer = default_tracer,
    ) -> None:
        self.course = course
        self.student_record_book = student_record_book
        self.student_identity_store = student_identity_store
        self.chats = chats
        self.cloud_api = cloud_api
        self._tracer = tracer

    async def handle_message(self, message: dict) -> None:
        if message["type"] in _IGNORED_TYPES:
            return
        wa_id = message["from"]
        action = read_action(message)
        with self._tracer.start_as_current_span(
            "whatsapp.message",
            attributes={
                "whatsapp.message.type": message["type"],
                "whatsapp.action": action.kind,
            },
        ) as span:
            if not await self.chats.claim_message(message["id"]):
                span.set_attribute("whatsapp.repeated", True)
                return
            chat = await self.chats.get(wa_id)
            span.set_attribute("whatsapp.new_chat", chat is None)
            if chat is None:
                chat = {"language": get_new_chat_language(wa_id, self.course)}
                replies = [self._greeting(chat)]
            else:
                replies = await self._handle(wa_id, chat, action)
            span.set_attribute("whatsapp.language", self._language(chat))
            # Saved before the replies go out: a failed send must not leave
            # an answered exercise open for a second answer
            await self.chats.set(wa_id, chat)
            for reply in replies:
                await self._send(wa_id, reply)

    async def _handle(self, wa_id: str, chat: dict, action: Action) -> list[Reply]:
        match action.kind:
            case "start":
                return [self._greeting(chat)]
            case "language":
                return [self._language_menu(chat)]
            case "lang":
                return [self._set_language(chat, action.value)]
            case "topics":
                return [self._topics_menu(chat)]
            case "area":
                area_id, _, page = action.value.partition(":")
                return [
                    self._area_menu(chat, area_id, int(page) if page.isdigit() else 0)
                ]
            case "group":
                area_id, _, group_id = action.value.partition(":")
                return [self._toggle_group(chat, area_id, group_id)]
        pending = self._pending_exercise(chat)
        if pending is None:
            return await self._next_exercise(wa_id, chat)
        answer = None
        if action.kind == "answer":
            answer = self._answer_from_reply(chat, pending, action.value)
        elif action.kind == "text":
            answer = self._answer_from_text(chat, action.value)
        if answer is None:
            # "Next" and anything else show the pending exercise again, not
            # the next one: otherwise a lesson could finish without answers
            return [self._exercise_message(chat, pending)]
        return await self._check_answer(wa_id, chat, pending, answer)

    def _texts(self, chat: dict) -> Texts:
        return TEXTS[self._language(chat)]

    def _language(self, chat: dict) -> Language:
        language = chat.get("language")
        return (
            language
            if language in self.course.languages
            else self.course.default_language
        )

    async def _student_id(self, wa_id: str) -> StudentID:
        return await self.student_identity_store.resolve_or_create_student_id(
            "whatsapp", wa_id
        )

    def _greeting(self, chat: dict) -> Reply:
        texts = self._texts(chat)
        return ButtonsMessage(
            texts.greeting, ((NEXT, texts.btn_start), *self._settings_buttons(texts))
        )

    def _settings_buttons(self, texts: Texts) -> tuple[tuple[str, str], ...]:
        topics = ((TOPICS, texts.btn_topics),) if self.course.areas else ()
        return (*topics, (LANGUAGE, texts.btn_language))

    def _language_menu(self, chat: dict) -> Reply:
        texts = self._texts(chat)
        current = self._language(chat)
        rows = tuple(
            ListRow(
                f"{_SET_LANGUAGE}:{language}",
                LANGUAGE_NAMES[language],
                "✅" if language == current else "",
            )
            for language in self.course.languages
        )
        return ListMessage(texts.choose_language, texts.btn_language, rows)

    def _set_language(self, chat: dict, value: str) -> Reply:
        if value not in self.course.languages:
            return self._language_menu(chat)
        chat["language"] = value
        texts = self._texts(chat)
        return ButtonsMessage(
            texts.language_set.format(language=LANGUAGE_NAMES[self._language(chat)]),
            ((NEXT, texts.btn_next),),
        )

    def _topics_menu(self, chat: dict) -> Reply:
        areas = list(self.course.areas)
        if not areas:
            return self._greeting(chat)
        if len(areas) == 1:
            return self._area_menu(chat, areas[0], 0)
        texts = self._texts(chat)
        language = self._language(chat)
        titles = [
            (f"{_AREA}:{area_id}:0", self.course.areas[area_id].title[language])
            for area_id in areas
        ]
        if len(titles) <= MAX_BUTTONS:
            return ButtonsMessage(
                texts.choose_area,
                tuple(
                    (id_, _truncate(title, BUTTON_TITLE_MAX)) for id_, title in titles
                ),
            )
        return ListMessage(
            texts.choose_area,
            texts.btn_topics,
            tuple(
                ListRow(id_, _truncate(title, LIST_ROW_TITLE_MAX))
                for id_, title in titles[:MAX_LIST_ROWS]
            ),
        )

    def _area_menu(self, chat: dict, area_id: str, page: int) -> Reply:
        if area_id not in self.course.areas:
            return self._topics_menu(chat)
        texts = self._texts(chat)
        language = self._language(chat)
        included = set(included_groups(chat, self.course))
        groups = get_area_groups(self.course, area_id)
        per_page = MAX_LIST_ROWS if len(groups) <= MAX_LIST_ROWS else MAX_LIST_ROWS - 1
        if page * per_page >= len(groups):
            page = 0
        shown = groups[page * per_page : (page + 1) * per_page]
        rows = [
            ListRow(
                f"{_GROUP}:{area_id}:{group_id}",
                _truncate(
                    ("✅ " if group_id in included else "")
                    + self.course.topic_groups[group_id].title[language],
                    LIST_ROW_TITLE_MAX,
                ),
            )
            for group_id in shown
        ]
        if (page + 1) * per_page < len(groups):
            rows.append(ListRow(f"{_AREA}:{area_id}:{page + 1}", texts.more_groups))
        text = texts.choose_groups.format(
            area=self.course.areas[area_id].title[language]
        )
        text += "\n" + texts.selected_groups.format(count=len(included))
        return ListMessage(text, texts.btn_groups, tuple(rows))

    def _toggle_group(self, chat: dict, area_id: str, group_id: str) -> Reply:
        group = self.course.topic_groups.get(group_id)
        if group is None or group.area != area_id:
            return self._topics_menu(chat)
        texts = self._texts(chat)
        groups = included_groups(chat, self.course)
        is_added = group_id not in groups
        more_topics = (f"{_AREA}:{area_id}:0", texts.btn_more_topics)
        if groups == [group_id]:
            return ButtonsMessage(texts.last_group, (more_topics,))
        groups = (
            [*groups, group_id] if is_added else [g for g in groups if g != group_id]
        )
        chat["topic_areas"], chat["topic_groups"] = to_stored_selection(
            groups, self.course
        )
        title = group.title[self._language(chat)]
        text = (texts.group_added if is_added else texts.group_removed).format(
            group=title
        )
        text += "\n" + texts.selected_groups.format(
            count=len(included_groups(chat, self.course))
        )
        return ButtonsMessage(text, (more_topics, (NEXT, texts.btn_next)))

    def _pending_exercise(self, chat: dict) -> Exercise | None:
        # Unless the learner deselected its topic since, which a lesson
        # skips too
        if "exercise" not in chat:
            return None
        exercise = Exercise.from_dict(chat["exercise"])
        course = restrict_to_selected_groups(self.course, chat)
        if not any(e.topic == exercise.topic for e in course.exercises):
            return None
        return exercise

    async def _next_exercise(self, wa_id: str, chat: dict) -> list[Reply]:
        lesson = chat.setdefault("lesson", {})
        student_id = await self._student_id(wa_id)
        async with self.student_record_book.check_out(student_id) as student_record:
            tutor = Tutor(
                restrict_to_selected_groups(self.course, chat),
                student_record,
                lesson=lesson,
                lesson_size=LESSON_SIZE,
            )
            exercise = tutor.next_exercise()
            progress = tutor.lesson_progress() if exercise is not None else None
        for key in _EXERCISE_STATE_KEYS:
            chat.pop(key, None)
        texts = self._texts(chat)
        if exercise is None:
            return [ButtonsMessage(texts.all_done, self._settings_buttons(texts))]
        choices: list[str] = []
        if exercise.distractors:
            choices = [*exercise.distractors, *self.course.shown_answers(exercise)]
            random.shuffle(choices)
        chat["exercise"] = exercise.to_dict()
        chat["choices"] = choices
        if progress is not None and progress.size >= 2:
            chat["counter"] = [progress.position, progress.size]
        return [self._exercise_message(chat, exercise)]

    def _exercise_message(self, chat: dict, exercise: Exercise) -> Reply:
        texts = self._texts(chat)
        language = self._language(chat)
        text = f"❓ {exercise.question}"
        if counter := chat.get("counter"):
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

        choices: list[str] = chat.get("choices", [])
        key = exercise.content_key[:12]
        options = [(f"{_ANSWER}:{key}:{i}", choice) for i, choice in enumerate(choices)]
        if not choices:
            return TextMessage(f"{text}\n\n{texts.type_answer}")
        if _fits_buttons(choices):
            return ButtonsMessage(_truncate(text, INTERACTIVE_BODY_MAX), tuple(options))
        if _fits_list(choices):
            return ListMessage(
                _truncate(text, INTERACTIVE_BODY_MAX),
                texts.btn_options,
                tuple(ListRow(id_, choice) for id_, choice in options),
            )
        numbered = "\n".join(f"{i}. {choice}" for i, choice in enumerate(choices, 1))
        return TextMessage(f"{text}\n\n{numbered}\n\n{texts.type_number_or_answer}")

    def _answer_from_reply(
        self, chat: dict, exercise: Exercise, value: str
    ) -> str | None:
        key, _, index = value.partition(":")
        choices: list[str] = chat.get("choices", [])
        if not key or not exercise.content_key.startswith(key) or not index.isdigit():
            return None
        return choices[int(index)] if int(index) < len(choices) else None

    def _answer_from_text(self, chat: dict, text: str) -> str | None:
        choices: list[str] = chat.get("choices", [])
        if (
            choices
            and not _fits_buttons(choices)
            and not _fits_list(choices)
            and text.isdigit()
            and 1 <= int(text) <= len(choices)
        ):
            return choices[int(text) - 1]
        return text or None

    async def _check_answer(
        self, wa_id: str, chat: dict, exercise: Exercise, answer: str
    ) -> list[Reply]:
        lesson = chat.setdefault("lesson", {})
        student_id = await self._student_id(wa_id)
        async with self.student_record_book.check_out(student_id) as student_record:
            mark = Tutor(
                self.course, student_record, lesson=lesson, lesson_size=LESSON_SIZE
            ).check_answer(exercise, answer)
        for key in _EXERCISE_STATE_KEYS:
            chat.pop(key, None)
        texts = self._texts(chat)
        buttons = (
            ((NEXT, texts.btn_next_lesson), *self._settings_buttons(texts))
            if mark.finished_lesson is not None
            else ((NEXT, texts.btn_next),)
        )
        return [
            ButtonsMessage(
                _truncate(
                    self._format_result(chat, exercise, mark), INTERACTIVE_BODY_MAX
                ),
                buttons,
            )
        ]

    def _format_result(self, chat: dict, exercise: Exercise, mark: Mark) -> str:
        texts = self._texts(chat)
        if mark.is_correct:
            text = texts.correct
        else:
            text = texts.wrong.format(answer=self.course.shown_answer_text(exercise))
        text += f"\n\n{exercise.explanation[self._language(chat)]}"
        if (finished := mark.finished_lesson) is not None:
            text += "\n\n" + texts.lesson_finished.format(
                correct=finished.correct, size=finished.size
            )
            if finished.extends_streak:
                text += texts.streak_extended
        return text

    async def _send(self, wa_id: str, reply: Reply) -> None:
        match reply:
            case TextMessage(text):
                await self.cloud_api.send_text(wa_id, text)
            case ButtonsMessage(text, buttons):
                await self.cloud_api.send_buttons(wa_id, text, buttons)
            case ListMessage(text, button, rows):
                await self.cloud_api.send_list(wa_id, text, button, rows)


def _fits_buttons(choices: list[str]) -> bool:
    return len(choices) <= MAX_BUTTONS and all(
        len(choice) <= BUTTON_TITLE_MAX for choice in choices
    )


def _fits_list(choices: list[str]) -> bool:
    return len(choices) <= MAX_LIST_ROWS and all(
        len(choice) <= LIST_ROW_TITLE_MAX for choice in choices
    )
