from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Literal

from opentelemetry import trace


class RecallMode(Enum):
    none = "none"
    optional = "optional"
    required = "required"


@dataclass(frozen=True)
class ExerciseAnswered:
    word: str
    topic: str
    is_correct: bool
    is_new: bool
    recall_mode: RecallMode
    prev_repetition_interval: int | None
    next_repetition_interval: int
    # The level key of the exercise in the course, None without a level
    level: float | None = None


@dataclass(frozen=True)
class ExerciseSelected:
    # A frontend may still fail to show it
    word: str
    topic: str
    # Authored text, never what the learner typed
    question: str
    is_new: bool
    level: float | None = None


@dataclass(frozen=True)
class TopicUnlocked:
    source_topic: str
    dependent_topic: str
    via: Literal["chain", "gate"]


@dataclass(frozen=True)
class NoExerciseAvailable:
    # "nothing_available": no due review and no available new pair at all.
    # "daily_cap_reached": pairs exist, but the new-word budget is
    #   exhausted and no already-introduced word is available either.
    reason: Literal["nothing_available", "daily_cap_reached"]


@dataclass(frozen=True)
class NewWordLimitExtended:
    # The words that Tutor added to today's limit to fill a lesson
    words: int


@dataclass(frozen=True)
class StreakExtended:
    # 1 when an answer starts a new streak
    days: int


@dataclass(frozen=True)
class StreakBroken:
    # Reported by the first answer after the break, with the lost streak's length
    days: int


@dataclass(frozen=True)
class PracticeStreakExtended:
    # Reported by the first answered sentence of a lesson recall in a day of
    # the streak
    days: int


@dataclass(frozen=True)
class PracticeStreakBroken:
    # Reported when a closed day without practice resets it, or by the
    # first finished lesson after the streak broke. Never for 0 days
    days: int


@dataclass(frozen=True)
class LessonStarted:
    # The number of exercises in the lesson, at most the lesson size
    size: int


@dataclass(frozen=True)
class LessonFinished:
    # Reported by the answer to the lesson's last exercise
    size: int
    correct: int
    # The answers that were the first ones to their pairs
    new: int


@dataclass(frozen=True)
class RecallRequested:
    word: str
    topic: str
    # The recall's text from the course, never what the learner typed
    question: str
    # None, as in RecallAnswered, when last_exercise belongs to another answer
    recall_mode: RecallMode | None
    # 1 for the first recall after an answer, 2 or more after "Try again"
    attempt: int | None


@dataclass(frozen=True)
class RecallAnswered:
    word: str
    topic: str
    question: str
    is_correct: bool
    # None when last_exercise belongs to another answer, which the other
    # frontend recorded after the recall was requested
    recall_mode: RecallMode | None
    attempt: int | None


@dataclass(frozen=True)
class LessonRecallMistake:
    # The course has an exercise of the pair
    in_course: bool
    # The learner had answered the pair before the lesson recall
    introduced: bool
    # The mistake introduced the pair, due today
    introduces: bool
    # Only a word or a topic that the course has. The model can take others
    # from the learner's translation, which never goes to traces
    word: str | None
    topic: str | None


TutoringEvent = (
    ExerciseAnswered
    | ExerciseSelected
    | TopicUnlocked
    | NoExerciseAvailable
    | NewWordLimitExtended
    | StreakExtended
    | StreakBroken
    | PracticeStreakExtended
    | PracticeStreakBroken
    | LessonStarted
    | LessonFinished
    | RecallRequested
    | RecallAnswered
    | LessonRecallMistake
)


def _to_otel_attributes(event: TutoringEvent) -> dict[str, Any]:
    return {
        key: value.value if isinstance(value, Enum) else value
        for key, value in asdict(event).items()
        if value is not None
    }


def emit(event: TutoringEvent) -> None:
    span = trace.get_current_span()
    span.add_event(type(event).__name__, attributes=_to_otel_attributes(event))
