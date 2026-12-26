from pathlib import Path

import pytest
import yaml

from wiederholen.bot.bootstrap import load_bot_info, load_greeting
from wiederholen.school.curriculum import Course

DEMO_PATH = Path(__file__).parents[2] / "demo"


@pytest.fixture
def demo_course() -> Course:
    return Course.load(DEMO_PATH)


def test_demo_course_uses_every_exercise_field(demo_course: Course) -> None:
    # The demo doubles as the format's documentation — keep at least one
    # example of each optional field in it.
    exercises = demo_course.exercises
    assert any(exercise.distractors for exercise in exercises)
    assert any(not exercise.distractors for exercise in exercises)
    assert any(len(exercise.answer) > 1 for exercise in exercises)
    assert any(len(exercise.recalls) > 1 for exercise in exercises)
    assert any(recall.hint for exercise in exercises for recall in exercise.recalls)
    assert any(exercise.description for exercise in exercises)
    assert any(exercise.word_bank for exercise in exercises)
    assert any(exercise.word_bank and exercise.distractors for exercise in exercises)
    assert any(exercise.grammar_classes for exercise in exercises)
    assert any(isinstance(exercise.cue, str) for exercise in exercises)
    assert any(exercise.cue is False for exercise in exercises)
    assert any(exercise.level and len(exercise.level) == 1 for exercise in exercises)
    assert any(exercise.level and len(exercise.level) == 2 for exercise in exercises)


def test_demo_course_sets_its_languages() -> None:
    # The demo doubles as the format's documentation, so it has every key
    with open(DEMO_PATH / "course.yaml") as f:
        assert set(yaml.safe_load(f)) == {"languages", "default_language"}


def test_demo_course_uses_every_topics_setting(demo_course: Course) -> None:
    assert len(demo_course.topic_groups) > 1
    assert any(demo_course.word_chained_topics.values())
    assert demo_course.gated_topics
    assert demo_course.answer_chained_topics
    assert demo_course.topic_instructions
    assert demo_course.cue_generatable_topics
    assert demo_course.primary_answer_only_topics
    assert any(group.hide_score for group in demo_course.topic_groups.values())
    assert len(demo_course.areas) > 1
    assert any(area.opt_in for area in demo_course.areas.values())


def test_demo_lesson_recall_guide_names_every_topic(demo_course: Course) -> None:
    # The guide says what each topic practices, so a new topic in the demo
    # needs a line in it too
    guide = demo_course.lesson_recall_guide
    assert guide is not None
    for topic in {exercise.topic for exercise in demo_course.exercises}:
        assert f"`{topic}`" in guide, topic


def test_demo_lesson_recall_guide_has_a_language_part(demo_course: Course) -> None:
    assert demo_course.lesson_recall_guide_parts


def test_demo_course_has_bot_info(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COURSE_PATH", str(DEMO_PATH))
    bot_info = load_bot_info(("ru", "en"))
    assert bot_info is not None
    assert set(bot_info) == {"ru", "en"}


def test_demo_course_has_a_greeting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COURSE_PATH", str(DEMO_PATH))
    assert load_greeting(("ru", "en")) is not None
