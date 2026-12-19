import pytest

from tests.plugins.curriculum import make_exercise
from wiederholen.school.curriculum import Course
from wiederholen.school.tutoring import StudentRecord, Tutor


def test_request_recall_records_last_recall_question() -> None:
    exercise = make_exercise(recalls=True)
    student_record = {
        "last_exercise": {
            "question": exercise.question,
            "word": exercise.word,
            "topic": exercise.topic,
            "is_recall_optional": True,
        }
    }

    recall = Tutor(Course([exercise]), student_record).request_recall(exercise)

    assert student_record["last_exercise"]["recall_question"] == recall.question


def test_request_recall_counts_attempts() -> None:
    exercise = make_exercise(recalls=True)
    student_record = {
        "last_exercise": {
            "question": exercise.question,
            "word": exercise.word,
            "topic": exercise.topic,
            "is_recall_optional": False,
        }
    }
    tutor = Tutor(Course([exercise]), student_record)

    tutor.request_recall(exercise)
    tutor.request_recall(exercise)

    assert student_record["last_exercise"]["recall_attempt"] == 2


def test_request_recall_avoids_repeating_last_recall_question() -> None:
    exercise = make_exercise(
        recalls=[
            {"question": "Er hat mir ___.", "answer": ["Er hat mir geholfen."]},
            {"question": "Sie hat ihr ___.", "answer": ["Sie hat ihr geholfen."]},
        ],
    )
    student_record = {
        "last_exercise": {
            "question": exercise.question,
            "word": exercise.word,
            "topic": exercise.topic,
            "is_recall_optional": True,
            "recall_question": exercise.recalls[0].question,
        }
    }

    recall = Tutor(Course([exercise]), student_record).request_recall(exercise)

    assert recall.question == exercise.recalls[1].question


def test_request_recall_repeats_question_when_no_other_variant_is_available() -> None:
    exercise = make_exercise(recalls=True)
    student_record = {
        "last_exercise": {
            "question": exercise.question,
            "word": exercise.word,
            "topic": exercise.topic,
            "is_recall_optional": True,
            "recall_question": exercise.recalls[0].question,
        }
    }

    recall = Tutor(Course([exercise]), student_record).request_recall(exercise)

    assert recall.question == exercise.recalls[0].question


def test_check_recall_accepts_ss_for_eszett() -> None:
    exercise = make_exercise(
        recalls=[{"question": "Er hat ___.", "answer": ["Er hat ihn gestoßen."]}],
    )

    is_correct = Tutor(Course([exercise]), {}).check_recall(
        exercise, exercise.recalls[0], "er hat ihn gestossen"
    )

    assert is_correct is True


@pytest.mark.parametrize(
    "text",
    [
        "Wenn ich Zeit hätte könnte ich dir helfen",
        "Wenn ich Zeit hätte,könnte ich dir helfen",
        "Wenn ich Zeit hätte , könnte ich dir helfen.",
    ],
)
def test_check_recall_ignores_commas_inside_the_sentence(text: str) -> None:
    exercise = make_exercise(
        recalls=[
            {
                "question": "Wenn ich Zeit (haben), (können) ich dir helfen.",
                "answer": ["Wenn ich Zeit hätte, könnte ich dir helfen."],
            }
        ],
    )

    is_correct = Tutor(Course([exercise]), {}).check_recall(
        exercise, exercise.recalls[0], text
    )

    assert is_correct is True


def test_check_recall_still_rejects_a_wrong_form_without_the_comma() -> None:
    exercise = make_exercise(
        recalls=[
            {
                "question": "Wenn ich Zeit (haben), (können) ich dir helfen.",
                "answer": ["Wenn ich Zeit hätte, könnte ich dir helfen."],
            }
        ],
    )

    is_correct = Tutor(Course([exercise]), {}).check_recall(
        exercise, exercise.recalls[0], "Wenn ich Zeit hätte kann ich dir helfen"
    )

    assert is_correct is False


def test_a_recall_doesnt_change_the_recent_answers() -> None:
    exercise = make_exercise(recalls=True)
    student_record: dict = {}
    tutor = Tutor(Course([exercise]), student_record)
    tutor.check_answer(exercise, "wrong")
    recall = tutor.request_recall(exercise)

    tutor.check_recall(exercise, recall, "wrong")
    assert tutor.check_recall(exercise, recall, recall.answer[0])

    recent_answers = StudentRecord(student_record).get_recent_answers(
        exercise.word, exercise.topic
    )
    assert [answer.is_correct for answer in recent_answers] == [False]
