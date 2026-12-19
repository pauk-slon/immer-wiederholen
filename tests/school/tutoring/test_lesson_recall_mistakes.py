from datetime import UTC, datetime, timedelta

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course, Pair
from wiederholen.school.tutoring import StudentRecord, Tutor


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _tomorrow() -> str:
    return (datetime.now(UTC).date() + timedelta(days=1)).isoformat()


def test_a_mistake_introduces_a_new_pair_due_today() -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    record: dict = {}

    Tutor(Course([film]), record).record_lesson_recall_mistakes(
        [Pair(word="Film", topic="genus")]
    )

    entry = record["word_schedule"]["Film"]["genus"]
    assert entry == {
        "introduced_at": _today(),
        "repetition_interval": 0,
        "due_date": _today(),
    }


def test_a_mistake_doesnt_change_a_pair_that_the_learner_has_answered() -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    record: dict = {}
    tutor = Tutor(Course([film]), record)
    tutor.check_answer(film, "der")
    tutor.check_answer(film, "der")
    entry = dict(record["word_schedule"]["Film"]["genus"])

    tutor.record_lesson_recall_mistakes([Pair(word="Film", topic="genus")])

    assert record["word_schedule"]["Film"]["genus"] == entry


def test_a_mistake_introduces_a_pair_that_a_chain_has_scheduled() -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    record: dict = {
        "word_schedule": {
            "Film": {"genus": {"repetition_interval": 0, "due_date": _tomorrow()}}
        }
    }

    Tutor(Course([film]), record).record_lesson_recall_mistakes(
        [Pair(word="Film", topic="genus")]
    )

    entry = record["word_schedule"]["Film"]["genus"]
    assert entry["introduced_at"] == _today()
    assert entry["due_date"] == _today()


def test_a_mistake_without_an_exercise_changes_nothing() -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    record: dict = {}

    Tutor(Course([film]), record).record_lesson_recall_mistakes(
        [Pair(word="Film", topic="plural"), Pair(word="Tisch", topic="genus")]
    )

    assert record.get("word_schedule", {}) == {}


def test_a_new_pair_from_a_mistake_schedules_its_chain_for_tomorrow() -> None:
    genus = make_exercise(word="Film", topic="genus", answer="der")
    plural = make_exercise(word="Film", topic="plural", answer="Filme")
    record: dict = {}
    course = Course([genus, plural], word_chained_topics={"genus": ["plural"]})

    Tutor(course, record).record_lesson_recall_mistakes(
        [Pair(word="Film", topic="genus")]
    )

    linked = record["word_schedule"]["Film"]["plural"]
    assert linked == {"repetition_interval": 0, "due_date": _tomorrow()}


def test_a_new_pair_from_a_mistake_counts_as_a_new_word_of_the_day() -> None:
    film = make_exercise(word="Film", topic="genus", answer="der")
    record: dict = {}
    tutor = Tutor(Course([film]), record)

    tutor.record_lesson_recall_mistakes([Pair(word="Film", topic="genus")])

    assert StudentRecord(record).get_words_introduced_today() == {"Film"}


def test_a_lesson_recall_introduces_a_limited_number_of_pairs() -> None:
    words = ["Film", "Tisch", "Baum", "Milch"]
    course = Course([make_exercise(word=word, topic="genus") for word in words])
    record: dict = {}

    Tutor(course, record).record_lesson_recall_mistakes(
        [Pair(word=word, topic="genus") for word in words]
    )

    assert sorted(record["word_schedule"]) == ["Baum", "Film", "Tisch"]


def test_a_new_pair_from_a_mistake_follows_no_link_by_answer() -> None:
    # The exercises of a pair can have different answers, and the learner
    # answered none of them
    warten = make_exercise(word="warten", topic="verb_preposition", answer="auf")
    auf = make_exercise(word="auf", topic="preposition_meaning", answer="auf")
    course = Course(
        [warten, auf],
        answer_chained_topics={"verb_preposition": ["preposition_meaning"]},
    )
    record: dict = {}

    Tutor(course, record).record_lesson_recall_mistakes(
        [Pair(word="warten", topic="verb_preposition")]
    )

    assert "auf" not in record["word_schedule"]
