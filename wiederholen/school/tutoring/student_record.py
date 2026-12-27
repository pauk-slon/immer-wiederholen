from collections.abc import Generator, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Final, NamedTuple, NotRequired, TypedDict, TypeIs

from pydantic import AfterValidator, TypeAdapter, ValidationError


class _ScheduleEntry(TypedDict):
    repetition_interval: int
    due_date: Annotated[str, AfterValidator(date.fromisoformat)]
    introduced_at: NotRequired[Annotated[str, AfterValidator(date.fromisoformat)]]
    # Not list: a malformed history must never invalidate the schedule
    recent_answers: NotRequired[object]
    # The counters before recent_answers, removed on the next answer
    answers: NotRequired[int]
    mistakes: NotRequired[int]


class RecentAnswer(NamedTuple):
    day: date
    is_correct: bool


class LastExercise(TypedDict):
    question: str
    answered_at: str
    is_recall_optional: bool
    # NotRequired for a last_exercise from before this field. Such an answer
    # had an optional recall only after a right answer
    is_answer_correct: NotRequired[bool]
    recall_question: NotRequired[str]
    # How many recalls request_recall() gave for this answer
    recall_attempt: NotRequired[int]
    # NotRequired so a last_exercise recorded before this field existed stays
    # valid rather than being treated as malformed — next_exercise()'s
    # same-pair exclusion just no-ops until the next answer refreshes it.
    word: NotRequired[str]
    topic: NotRequired[str]


class NewWordBudget(TypedDict):
    date: str
    count: int


class AnswerStats(TypedDict):
    date: str
    answered: int
    correct: int


class StreakEntry(TypedDict):
    days: int
    # The finished lesson that last added a day, not the last one
    counted_at: str


class PracticeStreakEntry(TypedDict):
    days: int
    # The marks of the current day of the streak, cleared when the next day
    # starts
    practiced: bool
    lesson_recall_offered: bool
    lesson_recall_failed: bool


class StudentRecord:
    _SCHEDULE_ENTRY_ADAPTER: Final = TypeAdapter(_ScheduleEntry)
    _WORD_SCHEDULE_KEY: Final = "word_schedule"
    _TODAY_ANSWERS_KEY: Final = "today_answers"
    _NEW_WORD_BUDGET_KEY: Final = "new_word_budget"
    _STREAK_KEY: Final = "streak"
    _PRACTICE_STREAK_KEY: Final = "practice_streak"
    RECENT_ANSWERS_KEPT: Final = 8

    def __init__(self, data: dict, *, today: date | None = None) -> None:
        self._data = data
        self._today = today if today is not None else datetime.now(UTC).date()

    def get_last_exercise(self) -> LastExercise | None:
        return self._data.get("last_exercise")

    def record_mark(
        self,
        question: str,
        word: str,
        topic: str,
        *,
        is_answer_correct: bool,
        is_recall_optional: bool,
        answered_at: datetime,
    ) -> tuple[bool, int | None]:
        self._data["last_exercise"] = LastExercise(
            question=question,
            word=word,
            topic=topic,
            answered_at=answered_at.isoformat(),
            is_recall_optional=is_recall_optional,
            is_answer_correct=is_answer_correct,
        )
        answered, right = self.get_answer_stats_today()
        self._data[self._TODAY_ANSWERS_KEY] = AnswerStats(
            date=self._today.isoformat(),
            answered=answered + 1,
            correct=right + (1 if is_answer_correct else 0),
        )
        # Read before _get_or_create_schedule_entry() below, which would
        # otherwise mask a genuinely absent entry (None — this pair has
        # never been scheduled at all) behind the same 0 an entry that
        # already existed (e.g. queued via a chain) would report.
        prev_repetition_interval = self.get_repetition_interval(word, topic)
        schedule_entry = self._get_or_create_schedule_entry(word, topic)
        is_new = self._introduce(schedule_entry)
        recent_answers = [
            *self._parse_recent_answers(schedule_entry),
            RecentAnswer(day=self._today, is_correct=is_answer_correct),
        ][-self.RECENT_ANSWERS_KEPT :]
        schedule_entry["recent_answers"] = [
            [answer.day.isoformat(), answer.is_correct] for answer in recent_answers
        ]
        schedule_entry.pop("answers", None)
        schedule_entry.pop("mistakes", None)
        return is_new, prev_repetition_interval

    def introduce_pair(self, word: str, topic: str) -> bool:
        # False if the pair was introduced before
        return self._introduce(self._get_or_create_schedule_entry(word, topic))

    def _introduce(self, schedule_entry: _ScheduleEntry) -> bool:
        if "introduced_at" in schedule_entry:
            return False
        schedule_entry["introduced_at"] = self._today.isoformat()
        return True

    @property
    def last_reminded_at(self) -> datetime | None:
        if (raw_value := self._data.get("last_reminded_at")) is not None:
            return datetime.fromisoformat(raw_value)

    @last_reminded_at.setter
    def last_reminded_at(self, value: datetime) -> None:
        self._data["last_reminded_at"] = value.isoformat()

    @property
    def snoozed_until(self) -> datetime | None:
        if (raw_value := self._data.get("snoozed_until")) is not None:
            return datetime.fromisoformat(raw_value)

    @snoozed_until.setter
    def snoozed_until(self, value: datetime) -> None:
        self._data["snoozed_until"] = value.isoformat()

    @property
    def last_lesson_finished_at(self) -> datetime | None:
        if (raw_value := self._data.get("last_lesson_finished_at")) is not None:
            return datetime.fromisoformat(raw_value)

    @last_lesson_finished_at.setter
    def last_lesson_finished_at(self, value: datetime) -> None:
        self._data["last_lesson_finished_at"] = value.isoformat()

    def get_streak(self) -> tuple[int, datetime] | None:
        if (streak := self._data.get(self._STREAK_KEY)) is None:
            return None
        return streak["days"], datetime.fromisoformat(streak["counted_at"])

    def set_streak(self, days: int, counted_at: datetime) -> None:
        self._data[self._STREAK_KEY] = StreakEntry(
            days=days, counted_at=counted_at.isoformat()
        )

    def get_practice_streak(self) -> PracticeStreakEntry:
        # A copy. A record from before the streak with practice has 0 and no
        # marks
        stored = self._data.get(self._PRACTICE_STREAK_KEY, {})
        return PracticeStreakEntry(
            days=stored.get("days", 0),
            practiced=stored.get("practiced", False),
            lesson_recall_offered=stored.get("lesson_recall_offered", False),
            lesson_recall_failed=stored.get("lesson_recall_failed", False),
        )

    def set_practice_streak(self, entry: PracticeStreakEntry) -> None:
        self._data[self._PRACTICE_STREAK_KEY] = entry

    def _get_self_expiring(self, key: str) -> dict | None:
        # Stale (not-today) values are simply treated as absent — no
        # explicit cleanup needed.
        value = self._data.get(key)
        if value is None or value["date"] != self._today.isoformat():
            return None
        return value

    def get_new_word_budget(self) -> int:
        budget = self._get_self_expiring(self._NEW_WORD_BUDGET_KEY)
        return budget["count"] if budget is not None else 0

    def bump_new_word_budget(self, amount: int) -> int:
        new_count = self.get_new_word_budget() + amount
        self._data[self._NEW_WORD_BUDGET_KEY] = NewWordBudget(
            date=self._today.isoformat(),
            count=new_count,
        )
        return new_count

    def get_answer_stats_today(self) -> tuple[int, int]:
        stats = self._get_self_expiring(self._TODAY_ANSWERS_KEY)
        if stats is None:
            return 0, 0
        return stats["answered"], stats["correct"]

    def _get_word_schedule(self, *, create_if_missing: bool = False) -> dict:
        if create_if_missing:
            return self._data.setdefault(self._WORD_SCHEDULE_KEY, {})
        return self._data.get(self._WORD_SCHEDULE_KEY, {})

    def _get_topic_schedule(
        self, word: str, *, create_if_missing: bool = False
    ) -> dict:
        word_schedule = self._get_word_schedule(create_if_missing=create_if_missing)
        topic_schedule = word_schedule.get(word)
        if isinstance(topic_schedule, dict):
            return topic_schedule
        if not create_if_missing:
            return {}
        topic_schedule = word_schedule[word] = {}
        return topic_schedule

    @classmethod
    def reset_progress(cls, data: dict) -> None:
        data[cls._WORD_SCHEDULE_KEY] = {}
        data.pop(cls._TODAY_ANSWERS_KEY, None)

    @classmethod
    def _is_valid_schedule_entry(cls, schedule_entry: object) -> TypeIs[_ScheduleEntry]:
        try:
            cls._SCHEDULE_ENTRY_ADAPTER.validate_python(schedule_entry, strict=True)
        except ValidationError:
            return False
        return True

    def _get_schedule_entry(self, word: str, topic: str) -> _ScheduleEntry | None:
        topic_schedule = self._get_topic_schedule(word)
        schedule_entry = topic_schedule.get(topic)
        return schedule_entry if self._is_valid_schedule_entry(schedule_entry) else None

    def is_introduced(self, word: str, topic: str) -> bool:
        schedule_entry = self._get_schedule_entry(word, topic)
        return schedule_entry is not None and "introduced_at" in schedule_entry

    def get_repetition_interval(self, word: str, topic: str) -> int | None:
        schedule_entry = self._get_schedule_entry(word, topic)
        return (
            schedule_entry["repetition_interval"]
            if schedule_entry is not None
            else None
        )

    def get_recent_answers(self, word: str, topic: str) -> list[RecentAnswer]:
        schedule_entry = self._get_schedule_entry(word, topic)
        if schedule_entry is None:
            return []
        return self._parse_recent_answers(schedule_entry)

    @staticmethod
    def _parse_recent_answers(schedule_entry: _ScheduleEntry) -> list[RecentAnswer]:
        recent_answers = schedule_entry.get("recent_answers")
        if not isinstance(recent_answers, list):
            return []
        parsed = []
        for item in recent_answers:
            match item:
                case [str() as day, bool() as is_correct]:
                    try:
                        parsed.append(
                            RecentAnswer(
                                day=date.fromisoformat(day), is_correct=is_correct
                            )
                        )
                    except ValueError:
                        continue
        return parsed

    def _get_or_create_schedule_entry(self, word: str, topic: str) -> _ScheduleEntry:
        topic_schedule = self._get_topic_schedule(word, create_if_missing=True)
        schedule_entry = topic_schedule.get(topic)
        if not self._is_valid_schedule_entry(schedule_entry):
            schedule_entry = topic_schedule[topic] = _ScheduleEntry(
                repetition_interval=0, due_date=date.min.isoformat()
            )
        return schedule_entry

    def schedule_pair(
        self,
        word: str,
        topic: str,
        *,
        repetition_interval: int,
        due_interval: int | None = None,
    ) -> None:
        # If the due date should differ from today + repetition_interval,
        # set it explicitly via due_interval.
        if due_interval is None:
            due_interval = repetition_interval
        schedule_entry = self._get_or_create_schedule_entry(word, topic)
        schedule_entry["repetition_interval"] = repetition_interval
        schedule_entry["due_date"] = (
            self._today + timedelta(days=due_interval)
        ).isoformat()

    def _iter_valid_topics(
        self, topic_schedule: dict
    ) -> Generator[tuple[str, _ScheduleEntry]]:
        for topic, schedule_entry in topic_schedule.items():
            if not isinstance(topic, str):
                continue
            if self._is_valid_schedule_entry(schedule_entry):
                yield topic, schedule_entry

    def _iter_valid_scheduled_pairs(
        self,
    ) -> Generator[tuple[str, Generator[tuple[str, _ScheduleEntry]]]]:
        for word, topic_schedule in self._get_word_schedule().items():
            if not isinstance(word, str) or not isinstance(topic_schedule, dict):
                continue
            yield word, self._iter_valid_topics(topic_schedule)

    def iter_scheduled_pairs(
        self,
        *,
        only_due_today: bool = False,
        is_introduced: bool | None = None,
    ) -> Generator[tuple[str, str]]:
        for word, topic_schedule in self._iter_valid_scheduled_pairs():
            for topic, schedule_entry in topic_schedule:
                if (
                    is_introduced is not None
                    and ("introduced_at" in schedule_entry) != is_introduced
                ):
                    continue
                if (
                    only_due_today
                    and date.fromisoformat(schedule_entry["due_date"]) > self._today
                ):
                    continue
                yield word, topic

    def iter_reviews_of_today(self) -> Generator[tuple[str, str]]:
        # The pairs that were due at the start of today: introduced before
        # today, and due or answered today. Also a due queued pair of a word
        # started before today, but only until its answer introduces it
        today = self._today
        for word, topic_schedule in self._iter_valid_scheduled_pairs():
            entries = list(topic_schedule)
            started_before_today = any(
                date.fromisoformat(introduced_at) < today
                for _topic, schedule_entry in entries
                if (introduced_at := schedule_entry.get("introduced_at")) is not None
            )
            if not started_before_today:
                continue
            for topic, schedule_entry in entries:
                is_due = date.fromisoformat(schedule_entry["due_date"]) <= today
                introduced_at = schedule_entry.get("introduced_at")
                if introduced_at is None:
                    if is_due:
                        yield word, topic
                elif date.fromisoformat(introduced_at) < today and (
                    is_due
                    or any(
                        answer.day == today
                        for answer in self._parse_recent_answers(schedule_entry)
                    )
                ):
                    yield word, topic

    @staticmethod
    def _get_introduced_dates(
        topic_schedule: Iterator[tuple[str, _ScheduleEntry]],
    ) -> set[str]:
        return {
            schedule_entry["introduced_at"]
            for _topic, schedule_entry in topic_schedule
            if "introduced_at" in schedule_entry
        }

    def get_words_introduced_today(self) -> set[str]:
        today = self._today.isoformat()
        return {
            word
            for word, topic_schedule in self._iter_valid_scheduled_pairs()
            if self._get_introduced_dates(topic_schedule) == {today}
        }

    def get_words_already_introduced(self) -> set[str]:
        return {
            word
            for word, topic_schedule in self._iter_valid_scheduled_pairs()
            if self._get_introduced_dates(topic_schedule)
        }
