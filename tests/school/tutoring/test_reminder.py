from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course
from wiederholen.school.tutoring import ReminderKind, SnoozeResult, Tutor


def test_record_reminder_sent_sets_last_reminded_at() -> None:
    exercise = make_exercise()
    student_record: dict = {}
    before = datetime.now(UTC)

    Tutor(Course([exercise]), student_record).record_reminder_sent()

    recorded = datetime.fromisoformat(student_record["last_reminded_at"])
    assert before <= recorded <= datetime.now(UTC)


def test_due_reminder_is_none_when_nothing_is_due() -> None:
    exercise = make_exercise(word="warten")
    student_record = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 30,
                    "due_date": (
                        datetime.now(UTC).date() + timedelta(days=20)
                    ).isoformat(),
                },
            },
        },
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=25)).isoformat(),
        },
    }

    assert Tutor(Course([exercise]), student_record).due_reminder() is None


def test_due_reminder_is_none_without_ever_answering() -> None:
    exercise = make_exercise()
    student_record: dict = {}

    assert Tutor(Course([exercise]), student_record).due_reminder() is None


def test_due_reminder_is_none_when_answered_recently() -> None:
    exercise = make_exercise()
    student_record = {
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        },
    }

    assert Tutor(Course([exercise]), student_record).due_reminder() is None


def test_due_reminder_is_usual_after_24h_since_last_answer_with_due_material() -> None:
    exercise = make_exercise()
    student_record = {
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=25)).isoformat(),
        },
    }

    assert (
        Tutor(Course([exercise]), student_record).due_reminder() is ReminderKind.usual
    )


def test_due_reminder_is_usual_for_an_overdue_review_with_no_new_pairs_available() -> (
    None
):
    # A word already introduced, with a genuinely overdue review, and
    # nothing else in the course (so _get_available_not_scheduled_pairs()
    # is empty) — the reminder must still fire off the due review alone.
    exercise = make_exercise(word="warten")
    today = datetime.now(UTC).date()
    student_record = {
        "word_schedule": {
            "warten": {
                "government": {
                    "repetition_interval": 4,
                    "due_date": (today - timedelta(days=1)).isoformat(),
                    "introduced_at": (today - timedelta(days=10)).isoformat(),
                },
            },
        },
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=25)).isoformat(),
        },
    }

    assert (
        Tutor(Course([exercise]), student_record).due_reminder() is ReminderKind.usual
    )


def test_due_reminder_is_usual_for_a_linked_pair_due_from_yesterday() -> None:
    exercise = make_exercise(word="mit", topic="preposition_meaning")
    student_record = {
        "word_schedule": {
            "mit": {
                "preposition_meaning": {
                    "repetition_interval": 0,
                    "due_date": datetime.now(UTC).date().isoformat(),
                },
            },
        },
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=25)).isoformat(),
        },
    }

    assert (
        Tutor(Course([exercise]), student_record).due_reminder() is ReminderKind.usual
    )


def test_due_reminder_is_none_if_already_reminded_since_last_answer() -> None:
    exercise = make_exercise()
    last_answered_at = datetime.now(UTC) - timedelta(hours=25)
    student_record = {
        "last_exercise": {"answered_at": last_answered_at.isoformat()},
        "last_reminded_at": (last_answered_at + timedelta(minutes=1)).isoformat(),
    }

    assert Tutor(Course([exercise]), student_record).due_reminder() is None


def test_due_reminder_is_usual_if_answered_again_since_last_reminder() -> None:
    exercise = make_exercise()
    last_reminded_at = datetime.now(UTC) - timedelta(days=2)
    last_answered_at = datetime.now(UTC) - timedelta(hours=25)
    student_record = {
        "last_exercise": {"answered_at": last_answered_at.isoformat()},
        "last_reminded_at": last_reminded_at.isoformat(),
    }

    assert (
        Tutor(Course([exercise]), student_record).due_reminder() is ReminderKind.usual
    )


def test_due_reminder_honors_a_shorter_remind_after() -> None:
    exercise = make_exercise()
    student_record = {
        "last_exercise": {
            "answered_at": (datetime.now(UTC) - timedelta(hours=5)).isoformat(),
        },
    }

    tutor = Tutor(Course([exercise]), student_record)

    assert tutor.due_reminder(timedelta(hours=4)) is ReminderKind.usual
    assert tutor.due_reminder(timedelta(hours=8)) is None


def _reminded_record(
    answered_ago: timedelta, reminded_ago: timedelta, *, streak_days: int | None = 5
) -> dict:
    now = datetime.now(UTC)
    answered_at = (now - answered_ago).isoformat()
    student_record: dict = {
        "last_exercise": {"answered_at": answered_at},
        "last_reminded_at": (now - reminded_ago).isoformat(),
    }
    if streak_days is not None:
        student_record["streak"] = {"days": streak_days, "counted_at": answered_at}
    return student_record


def _due_reminder_with_4h_interval(student_record: dict) -> ReminderKind | None:
    tutor = Tutor(Course([make_exercise()]), student_record)
    return tutor.due_reminder(timedelta(hours=4))


def test_due_reminder_again_at_24h_when_the_streak_is_alive() -> None:
    student_record = _reminded_record(timedelta(hours=24), timedelta(hours=20))

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_due_reminder_again_after_a_12h_first_reminder_from_a_late_sweep() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=12, minutes=15)
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_due_reminder_again_with_a_2_day_streak() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=20), streak_days=2
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_should_not_remind_again_with_a_1_day_streak() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=20), streak_days=1
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_should_not_remind_again_without_a_streak() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=20), streak_days=None
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_should_not_remind_again_before_24h() -> None:
    student_record = _reminded_record(timedelta(hours=23), timedelta(hours=19))

    assert _due_reminder_with_4h_interval(student_record) is None


def test_should_not_remind_again_after_the_window_closed() -> None:
    student_record = _reminded_record(timedelta(hours=25), timedelta(hours=21))

    assert _due_reminder_with_4h_interval(student_record) is None


def test_due_reminder_again_when_the_first_reminder_is_exactly_the_gap_away() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=6, minutes=30)
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_should_not_remind_again_when_the_first_reminder_came_late() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=6, minutes=29)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_should_not_remind_a_third_time() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(minutes=15)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_should_not_remind_again_with_nothing_to_practice() -> None:
    student_record = _reminded_record(
        timedelta(hours=24, minutes=30), timedelta(hours=20)
    )
    student_record["word_schedule"] = {
        "warten": {
            "government": {
                "repetition_interval": 30,
                "due_date": (datetime.now(UTC).date() + timedelta(days=20)).isoformat(),
            },
        },
    }

    tutor = Tutor(Course([make_exercise(word="warten")]), student_record)

    assert tutor.due_reminder(timedelta(hours=4)) is None


def test_the_streak_reminder_counts_from_the_last_finished_lesson() -> None:
    # The last answer was 2 hours ago, in a lesson that isn't finished. The
    # last finished lesson was 24 hours ago, so the streak breaks in 12
    student_record = _reminded_record(timedelta(hours=2), timedelta(hours=20))
    finished_at = datetime.now(UTC) - timedelta(hours=24, minutes=30)
    student_record["last_lesson_finished_at"] = finished_at.isoformat()
    student_record["streak"]["counted_at"] = finished_at.isoformat()

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_the_streak_reminder_comes_before_any_usual_reminder() -> None:
    student_record = _reminded_record(timedelta(hours=2), timedelta(hours=20))
    del student_record["last_reminded_at"]
    finished_at = datetime.now(UTC) - timedelta(hours=24, minutes=30)
    student_record["last_lesson_finished_at"] = finished_at.isoformat()
    student_record["streak"]["counted_at"] = finished_at.isoformat()

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def _snoozed_record(
    *,
    answered_ago: timedelta,
    reminded_ago: timedelta,
    snooze_ends_in: timedelta,
    streak_days: int | None = None,
) -> dict:
    student_record = _reminded_record(
        answered_ago, reminded_ago, streak_days=streak_days
    )
    student_record["snoozed_until"] = (datetime.now(UTC) + snooze_ends_in).isoformat()
    return student_record


def test_snooze_starts_after_a_reminder() -> None:
    student_record = _reminded_record(
        timedelta(hours=25), timedelta(minutes=10), streak_days=None
    )
    before = datetime.now(UTC)

    result = Tutor(Course([make_exercise()]), student_record).snooze(timedelta(hours=1))

    assert result is SnoozeResult.started
    snoozed_until = datetime.fromisoformat(student_record["snoozed_until"])
    assert before + timedelta(hours=1) <= snoozed_until
    assert snoozed_until <= datetime.now(UTC) + timedelta(hours=1)


def test_a_second_snooze_of_the_same_reminder_changes_nothing() -> None:
    student_record = _reminded_record(
        timedelta(hours=25), timedelta(minutes=10), streak_days=None
    )
    tutor = Tutor(Course([make_exercise()]), student_record)
    tutor.snooze(timedelta(hours=1))
    snoozed_until = student_record["snoozed_until"]

    assert tutor.snooze(timedelta(hours=1)) is SnoozeResult.already_started
    assert student_record["snoozed_until"] == snoozed_until


def test_snooze_does_not_start_after_an_answer_since_the_reminder() -> None:
    student_record = _reminded_record(
        timedelta(minutes=5), timedelta(minutes=10), streak_days=None
    )

    result = Tutor(Course([make_exercise()]), student_record).snooze(timedelta(hours=1))

    assert result is SnoozeResult.not_started
    assert "snoozed_until" not in student_record


def test_snooze_does_not_start_without_a_reminder() -> None:
    student_record = _reminded_record(
        timedelta(hours=25), timedelta(minutes=10), streak_days=None
    )
    del student_record["last_reminded_at"]

    result = Tutor(Course([make_exercise()]), student_record).snooze(timedelta(hours=1))

    assert result is SnoozeResult.not_started


def test_the_snoozed_reminder_is_due_at_the_end_of_the_snooze() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=25),
        reminded_ago=timedelta(minutes=61),
        snooze_ends_in=-timedelta(minutes=1),
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.snoozed


def test_the_snoozed_reminder_is_not_due_before_the_end_of_the_snooze() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=25),
        reminded_ago=timedelta(minutes=30),
        snooze_ends_in=timedelta(minutes=30),
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_the_snoozed_reminder_comes_once() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=25),
        reminded_ago=timedelta(minutes=1),
        snooze_ends_in=-timedelta(minutes=5),
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_an_answer_cancels_the_snooze() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(minutes=30),
        reminded_ago=timedelta(minutes=61),
        snooze_ends_in=-timedelta(minutes=1),
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_the_snoozed_reminder_needs_something_to_practice() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=25),
        reminded_ago=timedelta(minutes=61),
        snooze_ends_in=-timedelta(minutes=1),
    )
    student_record["word_schedule"] = {
        "warten": {
            "government": {
                "repetition_interval": 30,
                "due_date": (datetime.now(UTC).date() + timedelta(days=20)).isoformat(),
            },
        },
    }

    tutor = Tutor(Course([make_exercise(word="warten")]), student_record)

    assert tutor.due_reminder(timedelta(hours=4)) is None


def test_an_active_snooze_stops_the_streak_reminder() -> None:
    # A tap on a reminder 7 hours old starts a snooze just before the streak
    # mark
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=24, minutes=30),
        reminded_ago=timedelta(hours=7),
        snooze_ends_in=timedelta(minutes=30),
        streak_days=5,
    )

    assert _due_reminder_with_4h_interval(student_record) is None
    del student_record["snoozed_until"]
    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_a_snooze_cancelled_by_an_answer_does_not_stop_the_streak_reminder() -> None:
    # The learner answered during the snooze but didn't finish the lesson
    student_record = _snoozed_record(
        answered_ago=timedelta(minutes=10),
        reminded_ago=timedelta(hours=7),
        snooze_ends_in=timedelta(minutes=30),
        streak_days=5,
    )
    finished_at = datetime.now(UTC) - timedelta(hours=24, minutes=30)
    student_record["last_lesson_finished_at"] = finished_at.isoformat()
    student_record["streak"]["counted_at"] = finished_at.isoformat()

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.streak


def test_no_streak_reminder_soon_after_a_snoozed_reminder() -> None:
    student_record = _snoozed_record(
        answered_ago=timedelta(hours=24, minutes=30),
        reminded_ago=timedelta(hours=2),
        snooze_ends_in=-timedelta(hours=2, minutes=5),
        streak_days=5,
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_can_snooze_without_a_streak() -> None:
    student_record = _reminded_record(
        timedelta(hours=25), timedelta(minutes=10), streak_days=None
    )

    tutor = Tutor(Course([make_exercise()]), student_record)

    assert tutor.can_snooze(timedelta(hours=1, minutes=15)) is True


def test_can_snooze_when_the_streak_ends_later_than_the_margin() -> None:
    # The streak breaks 36 hours after the last answer, so in 2 hours here
    student_record = _reminded_record(timedelta(hours=34), timedelta(minutes=10))

    tutor = Tutor(Course([make_exercise()]), student_record)

    assert tutor.can_snooze(timedelta(hours=1, minutes=15)) is True


def test_cannot_snooze_when_the_streak_ends_sooner_than_the_margin() -> None:
    # The streak breaks in 1 hour
    student_record = _reminded_record(timedelta(hours=35), timedelta(minutes=10))

    tutor = Tutor(Course([make_exercise()]), student_record)

    assert tutor.can_snooze(timedelta(hours=1, minutes=15)) is False


def _silent_record(silence: timedelta, *, reminded_ago: timedelta | None) -> dict:
    # A learner whose last answer was `silence` ago, without a streak
    now = datetime.now(UTC)
    student_record: dict = {
        "last_exercise": {"answered_at": (now - silence).isoformat()}
    }
    if reminded_ago is not None:
        student_record["last_reminded_at"] = (now - reminded_ago).isoformat()
    return student_record


# The usual reminder of a 4-hour interval came 6 days before the comeback mark
_USUAL_REMINDER_AGO = timedelta(days=6, hours=20, minutes=10)


def test_the_comeback_reminder_is_due_in_the_hour_after_7_days() -> None:
    student_record = _silent_record(
        timedelta(days=7, minutes=10), reminded_ago=_USUAL_REMINDER_AGO
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.comeback


def test_no_comeback_reminder_before_7_days() -> None:
    student_record = _silent_record(
        timedelta(days=6, minutes=10), reminded_ago=timedelta(days=5, hours=20)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_no_comeback_reminder_outside_the_hour_of_the_last_answer() -> None:
    student_record = _silent_record(
        timedelta(days=7, hours=2), reminded_ago=timedelta(days=6, hours=22)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_a_missed_comeback_hour_comes_again_the_next_day() -> None:
    student_record = _silent_record(
        timedelta(days=8, minutes=10), reminded_ago=timedelta(days=7, hours=20)
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.comeback


def test_the_comeback_reminder_reaches_a_learner_silent_for_30_days() -> None:
    student_record = _silent_record(
        timedelta(days=30, minutes=10), reminded_ago=timedelta(days=29, hours=20)
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.comeback


def test_no_comeback_reminder_after_60_days() -> None:
    student_record = _silent_record(
        timedelta(days=90, minutes=10), reminded_ago=timedelta(days=89, hours=20)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_the_comeback_reminder_comes_once() -> None:
    # It came at the mark yesterday
    student_record = _silent_record(
        timedelta(days=8, minutes=10), reminded_ago=timedelta(days=1)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_an_answer_starts_a_new_period_for_the_comeback_reminder() -> None:
    # The last reminder belongs to an earlier period
    student_record = _silent_record(
        timedelta(days=7, minutes=10), reminded_ago=timedelta(days=20)
    )

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.comeback


def test_the_comeback_reminder_comes_before_a_held_back_usual_reminder() -> None:
    # No reminder since the answer, for example because reminders were off
    student_record = _silent_record(timedelta(days=7, minutes=10), reminded_ago=None)

    assert _due_reminder_with_4h_interval(student_record) is ReminderKind.comeback


def test_no_comeback_reminder_soon_after_a_held_back_usual_reminder() -> None:
    # The usual reminder came an hour before the mark, for example after
    # reminders were turned on again
    student_record = _silent_record(
        timedelta(days=7, minutes=10), reminded_ago=timedelta(hours=1, minutes=10)
    )

    assert _due_reminder_with_4h_interval(student_record) is None


def test_an_active_snooze_stops_the_comeback_reminder() -> None:
    student_record = _silent_record(
        timedelta(days=7, minutes=10), reminded_ago=timedelta(minutes=30)
    )
    student_record["snoozed_until"] = (
        datetime.now(UTC) + timedelta(minutes=30)
    ).isoformat()

    assert _due_reminder_with_4h_interval(student_record) is None


def test_the_comeback_reminder_needs_something_to_practice() -> None:
    student_record = _silent_record(
        timedelta(days=7, minutes=10), reminded_ago=_USUAL_REMINDER_AGO
    )
    student_record["word_schedule"] = {
        "warten": {
            "government": {
                "repetition_interval": 30,
                "due_date": (datetime.now(UTC).date() + timedelta(days=20)).isoformat(),
            },
        },
    }

    tutor = Tutor(Course([make_exercise(word="warten")]), student_record)

    assert tutor.due_reminder(timedelta(hours=4)) is None
