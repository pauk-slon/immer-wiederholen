from datetime import UTC, datetime, timedelta
from typing import Any

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course
from wiederholen.school.tutoring import StudentRecord, Tutor

COURSE = Course([make_exercise(word=word) for word in ("warten", "hoffen", "denken")])


def _record(
    *,
    finished_ago: timedelta = timedelta(hours=20),
    days: int = 5,
    practice_days: int | None = 3,
    practiced: bool = False,
    offered: bool = False,
    failed: bool = False,
) -> dict:
    # The last finished lesson added the current day of the streak
    finished_at = (datetime.now(UTC) - finished_ago).isoformat()
    student_record: dict = {
        "last_lesson_finished_at": finished_at,
        "streak": {"days": days, "counted_at": finished_at},
    }
    if practice_days is not None:
        student_record["practice_streak"] = {
            "days": practice_days,
            "practiced": practiced,
            "lesson_recall_offered": offered,
            "lesson_recall_failed": failed,
        }
    return student_record


def _finish_lesson(student_record: dict, *, lesson_recall_offered: bool) -> Tutor:
    # A lesson of one exercise
    tutor = Tutor(COURSE, student_record)
    exercise = tutor.next_exercise()
    assert exercise is not None
    tutor.check_answer(exercise, exercise.answer[0])
    if lesson_recall_offered:
        tutor.record_lesson_recall_offered()
    return tutor


def _move_back_a_day(student_record: dict) -> None:
    # As if the day of the streak started 20 hours ago, so the next finished
    # lesson starts the next one
    finished_at = (datetime.now(UTC) - timedelta(hours=20)).isoformat()
    student_record["last_lesson_finished_at"] = finished_at
    student_record["streak"]["counted_at"] = finished_at


def _practice_days(student_record: dict) -> int:
    streak = Tutor(COURSE, student_record).streak()
    assert streak is not None
    return streak.practice_days


def _practice_events(exporter: InMemorySpanExporter) -> list[tuple[str, Any]]:
    return [
        (event.name, dict(event.attributes or {}))
        for span in exporter.get_finished_spans()
        for event in span.events
        if event.name.startswith("PracticeStreak")
    ]


def test_a_record_without_the_streak_with_practice_has_0() -> None:
    assert _practice_days(_record(practice_days=None)) == 0


def test_a_new_streak_starts_with_0() -> None:
    tutor = _finish_lesson({}, lesson_recall_offered=True)

    streak = tutor.streak()
    assert streak is not None
    assert (streak.days, streak.practice_days) == (1, 0)


def test_the_first_answered_sentence_of_a_day_adds_1(
    tracer: Tracer, exporter: InMemorySpanExporter
) -> None:
    student_record = _record(offered=True)

    with tracer.start_as_current_span("test"):
        first = Tutor(COURSE, student_record).record_lesson_recall_answer()
        second = Tutor(COURSE, student_record).record_lesson_recall_answer()

    assert first is not None and second is not None
    assert (first.days, first.practice_days) == (5, 4)
    assert second.practice_days == 4
    assert _practice_events(exporter) == [("PracticeStreakExtended", {"days": 4})]


def test_an_answer_counts_for_a_day_without_an_offered_lesson_recall() -> None:
    # The lesson recall of a lesson that added the previous day
    student_record = _record()

    streak = Tutor(COURSE, student_record).record_lesson_recall_answer()

    assert streak is not None
    assert streak.practice_days == 4


def test_an_answer_after_the_streak_broke_counts_for_nothing() -> None:
    student_record = _record(finished_ago=timedelta(hours=36, minutes=1))
    before = dict(student_record["practice_streak"])

    assert Tutor(COURSE, student_record).record_lesson_recall_answer() is None
    assert student_record["practice_streak"] == before


def test_a_day_with_practice_keeps_the_streak_with_practice() -> None:
    student_record = _record(practice_days=4, practiced=True, offered=True)

    _finish_lesson(student_record, lesson_recall_offered=False)

    assert _practice_days(student_record) == 4
    assert student_record["practice_streak"] == {
        "days": 4,
        "practiced": False,
        "lesson_recall_offered": False,
        "lesson_recall_failed": False,
    }


def test_a_day_whose_lesson_recall_was_left_resets_it(
    tracer: Tracer, exporter: InMemorySpanExporter
) -> None:
    student_record = _record(offered=True)

    with tracer.start_as_current_span("test"):
        _finish_lesson(student_record, lesson_recall_offered=False)

    assert _practice_days(student_record) == 0
    assert _practice_events(exporter) == [("PracticeStreakBroken", {"days": 3})]


def test_a_small_lesson_doesnt_save_a_day_with_a_left_lesson_recall() -> None:
    student_record = _record(finished_ago=timedelta(hours=2))
    _finish_lesson(student_record, lesson_recall_offered=True)
    _finish_lesson(student_record, lesson_recall_offered=False)
    _move_back_a_day(student_record)

    _finish_lesson(student_record, lesson_recall_offered=False)

    assert _practice_days(student_record) == 0


def test_a_day_without_an_offered_lesson_recall_keeps_it() -> None:
    # 3 lesson recalls in the previous day used up the daily limit, so the
    # lesson of this day, 18 to 24 hours later, got none
    student_record = _record(practice_days=4, practiced=True, offered=True)
    _finish_lesson(student_record, lesson_recall_offered=False)
    _move_back_a_day(student_record)

    _finish_lesson(student_record, lesson_recall_offered=False)

    streak = Tutor(COURSE, student_record).streak()
    assert streak is not None
    assert (streak.days, streak.practice_days) == (7, 4)


def test_a_day_with_a_failed_generation_keeps_it() -> None:
    student_record = _record(offered=True)
    Tutor(COURSE, student_record).record_lesson_recall_failure()

    _finish_lesson(student_record, lesson_recall_offered=False)

    assert _practice_days(student_record) == 3


def test_a_failed_generation_after_the_streak_broke_marks_nothing() -> None:
    student_record = _record(finished_ago=timedelta(hours=36, minutes=1))

    Tutor(COURSE, student_record).record_lesson_recall_failure()

    assert student_record["practice_streak"]["lesson_recall_failed"] is False


def test_the_current_day_doesnt_reset_it_before_it_closes() -> None:
    # A lesson of the same day, with a lesson recall the learner hasn't
    # answered yet
    student_record = _record(finished_ago=timedelta(hours=2))

    _finish_lesson(student_record, lesson_recall_offered=True)

    assert _practice_days(student_record) == 3
    assert student_record["practice_streak"]["lesson_recall_offered"] is True


def test_a_finished_lesson_that_adds_a_day_marks_the_new_day() -> None:
    student_record = _record(offered=True, practiced=True)

    _finish_lesson(student_record, lesson_recall_offered=True)

    assert student_record["practice_streak"] == {
        "days": 3,
        "practiced": False,
        "lesson_recall_offered": True,
        "lesson_recall_failed": False,
    }


def test_a_broken_streak_breaks_the_streak_with_practice(
    tracer: Tracer, exporter: InMemorySpanExporter
) -> None:
    student_record = _record(finished_ago=timedelta(hours=37), practiced=True)

    with tracer.start_as_current_span("test"):
        tutor = _finish_lesson(student_record, lesson_recall_offered=False)

    streak = tutor.streak()
    assert streak is not None
    assert (streak.days, streak.practice_days) == (1, 0)
    assert _practice_events(exporter) == [("PracticeStreakBroken", {"days": 3})]


def test_a_reset_keeps_the_streak_with_practice() -> None:
    student_record = _record()

    StudentRecord.reset_progress(student_record)

    assert _practice_days(student_record) == 3


def test_an_offered_lesson_recall_after_the_streak_broke_marks_nothing() -> None:
    student_record = _record(finished_ago=timedelta(hours=36, minutes=1))

    Tutor(COURSE, student_record).record_lesson_recall_offered()

    assert student_record["practice_streak"]["lesson_recall_offered"] is False


def test_an_offered_lesson_recall_puts_the_streak_with_practice_at_stake() -> None:
    tutor = _finish_lesson(_record(), lesson_recall_offered=True)

    streak = tutor.streak()

    assert streak is not None
    assert streak.practice_at_stake


def test_the_streak_with_practice_is_at_stake_only_if_the_day_can_reset_it() -> None:
    for student_record in (
        _record(offered=True, practiced=True),
        _record(offered=True, failed=True),
        _record(offered=True, practice_days=0),
        _record(offered=False),
    ):
        streak = Tutor(COURSE, student_record).streak()
        assert streak is not None
        assert not streak.practice_at_stake
