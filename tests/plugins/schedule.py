from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Exercise
from wiederholen.school.tutoring.session import Tutor


def make_reviews_answered_today(
    count: int = Tutor.NEW_WORDS_PER_DAY,
) -> tuple[list[Exercise], dict]:
    # Words that were due at the start of today and are already answered,
    # so they count for the limit on new words but aren't due any more. The
    # default count keeps the limit at NEW_WORDS_PER_DAY
    today = datetime.now(UTC).date()
    exercises = [make_exercise(word=f"reviewed{i}") for i in range(count)]
    word_schedule = {
        exercise.word: {
            exercise.topic: {
                "repetition_interval": 4,
                "due_date": (today + timedelta(days=4)).isoformat(),
                "introduced_at": (today - timedelta(days=10)).isoformat(),
                "recent_answers": [[today.isoformat(), True]],
            },
        }
        for exercise in exercises
    }
    return exercises, word_schedule
