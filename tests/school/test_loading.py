from pathlib import Path
from unittest.mock import patch

import pytest

from tests.conftest import TmpYamlFile
from tests.plugins.curriculum import make_exercise, make_exercise_data
from wiederholen.school.curriculum import Area, Course, Exercise, TopicGroup
from wiederholen.school.i18n import Language


class TestExerciseValidation:
    def test_answer_in_distractors_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data()
        exercise_data["distractors"][0] = "auf"
        with (
            pytest.raises(ValueError, match="must not be in distractors"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_wrong_explanation_keys_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="explanation keys must be a subset"),
            tmp_yaml_file(
                [make_exercise_data() | {"explanation": {"de": "falsch"}}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_wrong_description_keys_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="description keys must be a subset"),
            tmp_yaml_file(
                [make_exercise_data() | {"description": {"de": "falsch"}}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_word_bank_not_joining_into_answer_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="must join into answer"),
            tmp_yaml_file(
                [make_exercise_data() | {"word_bank": ["nicht", "auf"]}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_cue_in_a_topic_without_cue_generation_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="has no cue_generation"),
            tmp_yaml_file(
                [make_exercise_data(cue="a man waiting at a bus stop")],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_matching_word_bank_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer="sie wohnt in Hamburg", distractors=[]
        ) | {"word_bank": ["sie", "wohnt", "in Hamburg"]}
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].word_bank == ["sie", "wohnt", "in Hamburg"]

    def test_single_answer_loads_as_a_list(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with tmp_yaml_file(
            [make_exercise_data(answer="auf")], filename="exercises/government.yaml"
        ):
            course = Course.load(tmp_path)
        assert course.exercises[0].answer == ["auf"]

    def test_several_answers_load(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(answer=["Komm", "Komme"], distractors=[])
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].answer == ["Komm", "Komme"]

    def test_empty_answer_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="answer must not be empty"),
            tmp_yaml_file(
                [make_exercise_data(answer=[])], filename="exercises/government.yaml"
            ),
        ):
            Course.load(tmp_path)

    def test_repeated_answer_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="must not repeat an answer"),
            tmp_yaml_file(
                [make_exercise_data(answer=["auf", "auf"])],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_answers_differing_only_in_case_raise(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="must not repeat an answer"),
            tmp_yaml_file(
                [make_exercise_data(answer=["Komm", "komm "], distractors=[])],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_second_answer_in_distractors_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="must not be in distractors"),
            tmp_yaml_file(
                [make_exercise_data(answer=["auf", "für"], distractors=["für", "an"])],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_distractor_that_is_an_answer_with_spaces_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with (
            pytest.raises(ValueError, match="must not be in distractors"),
            tmp_yaml_file(
                [make_exercise_data(answer="auf", distractors=["auf ", "an"])],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_another_order_of_the_word_bank_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer=["heute kommt er", "er kommt heute"], distractors=[]
        ) | {"word_bank": ["heute", "kommt", "er"]}
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].answer == ["heute kommt er", "er kommt heute"]

    def test_another_order_with_another_capital_letter_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer=["Am Montag gehe ich", "Ich gehe am Montag"], distractors=[]
        ) | {"word_bank": ["Am Montag", "gehe", "ich"]}
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].answer[1] == "Ich gehe am Montag"

    def test_missing_answer_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = dict(make_exercise_data())
        del exercise_data["answer"]
        with (
            pytest.raises(ValueError, match="must be a string or a list of strings"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize("answer", [2024, None, ["ja", False]])
    def test_answer_that_isnt_a_string_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        answer: object,
    ) -> None:
        exercise_data = make_exercise_data(distractors=[]) | {"answer": answer}
        with (
            pytest.raises(ValueError, match="must be a string or a list of strings"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_another_order_of_a_word_bank_with_a_repeated_chunk_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer=["sehr sehr gut", "gut sehr sehr"], distractors=[]
        ) | {"word_bank": ["sehr", "sehr", "gut"]}
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].answer[1] == "gut sehr sehr"

    def test_answer_that_splits_a_word_bank_chunk_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer=["sie wohnt in Hamburg", "in sie wohnt Hamburg"], distractors=[]
        ) | {"word_bank": ["sie", "wohnt", "in Hamburg"]}
        with (
            pytest.raises(ValueError, match="must be an order of word_bank"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_word_bank_with_distractors_in_another_order_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer="ich krank bin", distractors=["ich bin krank", "bin ich krank"]
        ) | {"word_bank": ["ich", "krank", "bin"]}
        with tmp_yaml_file([exercise_data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].distractors == ["ich bin krank", "bin ich krank"]

    def test_word_bank_distractor_with_another_chunk_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer="ich krank bin", distractors=["ich bin krank", "ich krank war"]
        ) | {"word_bank": ["ich", "krank", "bin"]}
        with (
            pytest.raises(
                ValueError, match="distractor 'ich krank war' must be an order"
            ),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_word_bank_distractor_that_is_an_answer_in_another_case_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer=["Am Montag gehe ich", "Ich gehe am Montag"],
            distractors=["ich gehe am Montag"],
        ) | {"word_bank": ["Am Montag", "gehe", "ich"]}
        with (
            pytest.raises(ValueError, match="must not be an answer in another case"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_word_bank_distractor_repeated_in_another_case_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        exercise_data = make_exercise_data(
            answer="ich krank bin", distractors=["ich bin krank", "Ich bin krank"]
        ) | {"word_bank": ["ich", "krank", "bin"]}
        with (
            pytest.raises(ValueError, match="must not repeat an order"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_single_answer_is_saved_as_a_list(self) -> None:
        assert make_exercise(answer="auf").to_dict()["answer"] == ["auf"]

    def test_several_answers_are_saved_as_a_list(self) -> None:
        exercise = make_exercise(answer=["Komm", "Komme"], distractors=[])
        assert Exercise.from_dict(exercise.to_dict()) == exercise

    def test_exercise_saved_with_a_single_answer_string_loads(self) -> None:
        # An exercise in FSM or web session data saved before answer became a list
        exercise = make_exercise(answer="auf")
        saved = exercise.to_dict() | {"answer": "auf"}
        assert Exercise.from_dict(saved) == exercise


class TestLevelValidation:
    @pytest.mark.parametrize("level", [["A1"], ["A2", "B1"], ["C1", "C2"]])
    def test_level_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        level: list[str],
    ) -> None:
        with tmp_yaml_file(
            [make_exercise_data(level=level)], filename="exercises/government.yaml"
        ):
            course = Course.load(tmp_path)
        assert course.exercises[0].level == level

    @pytest.mark.parametrize("level", [["A0"], ["a1"], [], ["A1", "A2", "B1"], "A1"])
    def test_unknown_level_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        level: object,
    ) -> None:
        with (
            pytest.raises(ValueError, match="level must be a list"),
            tmp_yaml_file(
                [make_exercise_data() | {"level": level}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize("level", [["A1", "B1"], ["B1", "A2"], ["A1", "A1"]])
    def test_levels_that_arent_adjacent_raise(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        level: list[str],
    ) -> None:
        with (
            pytest.raises(ValueError, match="must be two adjacent levels"),
            tmp_yaml_file(
                [make_exercise_data(level=level)], filename="exercises/government.yaml"
            ),
        ):
            Course.load(tmp_path)


def _in_area(groups: dict) -> dict:
    return {
        "areas": {
            "grammar": {
                "title": {"ru": "Грамматика", "en": "Grammar"},
                "groups": groups,
            }
        }
    }


def _grouped(topics: dict) -> dict:
    return _in_area(
        {"group": {"title": {"ru": "Группа", "en": "Group"}, "topics": topics}}
    )


_TWO_GROUPS = _in_area(
    {
        "verbs": {"title": {"ru": "Глаголы", "en": "Verbs"}, "topics": {"a": None}},
        "nouns": {"title": {"ru": "Имена", "en": "Nouns"}, "topics": {"b": None}},
    }
)


class TestExercisesDirectory:
    def test_loads_the_files_of_the_topic_groups_in_their_order(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            tmp_yaml_file(_TWO_GROUPS, filename="topics.yaml"),
            tmp_yaml_file(
                [make_exercise_data(word="Haus", topic="b")],
                filename="exercises/nouns.yaml",
            ),
            tmp_yaml_file(
                [make_exercise_data(word="gehen", topic="a")],
                filename="exercises/verbs.yaml",
            ),
        ):
            course = Course.load(tmp_path)

        assert [exercise.word for exercise in course.exercises] == ["gehen", "Haus"]

    def test_a_topic_group_without_a_file_has_no_exercises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            tmp_yaml_file(_TWO_GROUPS, filename="topics.yaml"),
            tmp_yaml_file(
                [make_exercise_data(topic="a")], filename="exercises/verbs.yaml"
            ),
        ):
            course = Course.load(tmp_path)

        assert [exercise.topic for exercise in course.exercises] == ["a"]

    def test_an_empty_file_has_no_exercises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        (tmp_path / "exercises" / "government.yaml").write_text("")

        assert Course.load(tmp_path).exercises == []

    def test_a_hidden_file_is_ignored(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        (tmp_path / "exercises" / ".DS_Store").write_bytes(b"\0")

        assert Course.load(tmp_path).exercises == []

    def test_a_course_without_the_directory_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        (tmp_path / "exercises").rmdir()
        with (
            pytest.raises(ValueError, match="exercises/ must be a directory"),
            tmp_yaml_file([make_exercise_data()], filename="exercises.yaml"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize("filename", ["nouns.yaml", "government.yml", "old/x.yaml"])
    def test_a_file_not_named_after_a_topic_group_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile, filename: str
    ) -> None:
        first_part = filename.split("/")[0]
        with (
            pytest.raises(ValueError, match=rf"exercises/ has \['{first_part}'\]"),
            tmp_yaml_file([], filename=f"exercises/{filename}"),
        ):
            Course.load(tmp_path)

    def test_a_topic_of_another_group_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            pytest.raises(
                ValueError,
                match=(
                    r"in exercises/verbs.yaml has topic 'b', "
                    r"which isn't in topic group 'verbs'"
                ),
            ),
            tmp_yaml_file(_TWO_GROUPS, filename="topics.yaml"),
            tmp_yaml_file(
                [make_exercise_data(topic="b")], filename="exercises/verbs.yaml"
            ),
        ):
            Course.load(tmp_path)

    def test_a_topic_of_no_group_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            pytest.raises(ValueError, match="has topic 'c', which isn't in"),
            tmp_yaml_file(_TWO_GROUPS, filename="topics.yaml"),
            tmp_yaml_file(
                [make_exercise_data(topic="c")], filename="exercises/verbs.yaml"
            ),
        ):
            Course.load(tmp_path)

    def test_a_file_that_is_not_a_list_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            pytest.raises(TypeError, match="exercises/government.yaml must be a list"),
            tmp_yaml_file(make_exercise_data(), filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)


class TestTopicsConfigLoading:
    def test_a_course_without_topics_yaml_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "topics.yaml").unlink()
        with (
            pytest.raises(FileNotFoundError),
        ):
            Course.load(tmp_path)

    def test_loads_chains_and_gates(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {
            "partizip_ii": {
                "chains": ["preteritum"],
                "gates": ["partizip_ii_meaning"],
            },
            "partizip_ii_meaning": None,
        }
        with (
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.word_chained_topics["partizip_ii"] == [
            "preteritum",
            "partizip_ii_meaning",
        ]
        assert course.gated_topics == frozenset({"partizip_ii_meaning"})

    def test_loads_chains_by_answer(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {
            "government": {
                "chains_by_answer": ["preposition_meaning", "preposition_case"],
            }
        }
        with (
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.answer_chained_topics == {
            "government": ["preposition_meaning", "preposition_case"],
        }
        assert course.word_chained_topics["government"] == []
        assert course.gated_topics == frozenset()

    @pytest.mark.parametrize("data", [None, {}])
    def test_an_empty_file_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile, data: object
    ) -> None:
        with (
            pytest.raises(ValueError, match="must have only the key areas"),
            tmp_yaml_file(data, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_loads_topic_instructions(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {
            "konjunktion_wortstellung": {
                "instruction": {
                    "ru": "Заполни пропуски в правильном порядке.",
                    "en": "Fill in the blank with the words in the correct order.",
                },
            }
        }
        with (
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.topic_instructions == {
            "konjunktion_wortstellung": {
                "ru": "Заполни пропуски в правильном порядке.",
                "en": "Fill in the blank with the words in the correct order.",
            },
        }

    def test_topic_without_instruction_is_absent(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {"partizip_ii": {"chains": ["preteritum"]}}
        with (
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.topic_instructions == {}

    def test_loads_show_primary_answer_only_flag(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {
            "plural": {"show_primary_answer_only": True},
            "konjunktiv_ii": {"show_primary_answer_only": False},
            "partizip_ii": None,
        }
        with (
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.primary_answer_only_topics == frozenset({"plural"})

    def test_loads_topic_groups(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {
            "verb_forms": {
                "title": {"ru": "Формы глаголов", "en": "Verb forms"},
                "topics": {
                    "partizip_ii": {"gates": ["partizip_ii_meaning"]},
                    "partizip_ii_meaning": None,
                },
            },
            "cases": {
                "title": {"ru": "Падежи", "en": "Cases"},
                "topics": {"verb_case": None},
            },
        }
        with (
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert list(course.topic_groups) == ["verb_forms", "cases"]
        assert course.topic_groups["verb_forms"] == TopicGroup(
            title={"ru": "Формы глаголов", "en": "Verb forms"},
            topics=frozenset({"partizip_ii", "partizip_ii_meaning"}),
            area="grammar",
        )
        assert course.topic_groups["cases"].topics == frozenset({"verb_case"})
        assert course.gated_topics == frozenset({"partizip_ii_meaning"})

    def test_loads_hide_score_of_a_group(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {
            "verbs": {"title": title, "topics": {"partizip_ii": None}},
            "nouns": {"title": title, "hide_score": True, "topics": {"genus": None}},
        }
        with (
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert not course.topic_groups["verbs"].hide_score
        assert course.topic_groups["nouns"].hide_score

    def test_unknown_group_key_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {"nouns": {"title": title, "hide_scores": True, "topics": {}}}
        with (
            pytest.raises(
                ValueError,
                match=r"topic group 'nouns' has unknown keys \['hide_scores'\]",
            ),
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_unknown_topic_setting_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {"partizip_ii": {"cue_generaton": True}}
        with (
            pytest.raises(
                ValueError,
                match=r"topic 'partizip_ii' has unknown settings \['cue_generaton'\]",
            ),
            tmp_yaml_file(_grouped(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_hide_score_that_isnt_a_boolean_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {
            "nouns": {"title": title, "hide_score": "no", "topics": {"genus": None}}
        }
        with (
            pytest.raises(TypeError, match="hide_score of topic group 'nouns'"),
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_wrong_group_title_keys_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = {"group": {"title": {"de": "Gruppe"}, "topics": {"verb_case": None}}}
        with (
            pytest.raises(ValueError, match="title keys must be a subset"),
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_topic_in_two_groups_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {
            "first": {"title": title, "topics": {"verb_case": None}},
            "second": {"title": title, "topics": {"verb_case": None}},
        }
        with (
            pytest.raises(ValueError, match="is in both 'first' and 'second'"),
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_gated_topic_in_another_group_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {
            "forms": {
                "title": title,
                "topics": {"partizip_ii": {"gates": ["partizip_ii_meaning"]}},
            },
            "meanings": {"title": title, "topics": {"partizip_ii_meaning": None}},
        }
        with (
            pytest.raises(ValueError, match="must be in the same topic group"),
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_chain_into_another_group_loads(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        title = {"ru": "Группа", "en": "Group"}
        data = {
            "governance": {
                "title": title,
                "topics": {
                    "verb_preposition": {"chains_by_answer": ["preposition_case"]}
                },
            },
            "prepositions": {"title": title, "topics": {"preposition_case": None}},
        }
        with (
            tmp_yaml_file(_in_area(data), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)
        assert course.answer_chained_topics == {
            "verb_preposition": ["preposition_case"]
        }


class TestRecallValidation:
    def test_single_answer_loads_as_a_list(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = make_exercise_data(recalls=True)
        data["recalls"][0] |= {"answer": "Ich warte auf den Bus."}
        with tmp_yaml_file([data], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.exercises[0].recalls[0].answer == ["Ich warte auf den Bus."]

    def test_empty_answer_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = make_exercise_data(recalls=True)
        data["recalls"][0]["answer"] = []
        with (
            pytest.raises(ValueError, match="recall.answer must not be empty"),
            tmp_yaml_file([data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_answer_that_isnt_a_string_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = make_exercise_data(recalls=True)
        recall = dict(data["recalls"][0]) | {"answer": None}
        with (
            pytest.raises(ValueError, match="must be a string or a list of strings"),
            tmp_yaml_file(
                [dict(data) | {"recalls": [recall]}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)

    def test_invalid_hint_keys_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        data = make_exercise_data(recalls=True)
        invalid_hint_recall_data = data["recalls"][0] | {"hint": {"de": "falsch"}}
        with (
            pytest.raises(ValueError, match="recall.hint keys must be a subset"),
            tmp_yaml_file(
                [data | {"recalls": [invalid_hint_recall_data]}],
                filename="exercises/government.yaml",
            ),
        ):
            Course.load(tmp_path)


class TestTaskMaterialValidation:
    @pytest.mark.parametrize(
        ("question", "error"),
        [
            ("Ich warte ((der Zug)).", "must not nest"),
            ("Ich warte (der Zug.", "must close"),
            ("Ich warte der Zug).", "must open"),
            ("Ich warte )der Zug(.", "must open"),
            ("Ich warte ( ).", "empty parentheses"),
        ],
    )
    def test_question_with_wrong_parentheses_raises(
        self, question: str, error: str
    ) -> None:
        with pytest.raises(ValueError, match=error):
            make_exercise(question=question)

    @pytest.mark.parametrize(
        "question",
        [
            "Ich warte ___ (der Zug).",
            "Ich suche den Mann, (er hilft mir).",
            "Wenn ich Zeit (haben), (können) ich dir helfen.",
        ],
    )
    def test_question_with_one_pair_loads(self, question: str) -> None:
        assert make_exercise(question=question).question == question

    def test_recall_question_with_wrong_parentheses_raises(self) -> None:
        with pytest.raises(ValueError, match="must close"):
            make_exercise(recalls=[{"question": "Ich danke (mein Vater."}])


class TestLessonRecallGuideLoading:
    def test_missing_file_gives_no_guide(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        with tmp_yaml_file([], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.lesson_recall_guide is None

    def test_loads_the_guide_without_surrounding_whitespace(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text(
            "\n# Guide\n\nWrite two sentences.\n\n", encoding="utf-8"
        )
        with tmp_yaml_file([], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.lesson_recall_guide == "# Guide\n\nWrite two sentences."

    def test_empty_file_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text(" \n", encoding="utf-8")
        with (
            pytest.raises(ValueError, match="lesson_recall.md is empty"),
        ):
            Course.load(tmp_path)

    def test_a_restricted_course_keeps_the_guide(self) -> None:
        course = Course(
            [make_exercise()],
            lesson_recall_guide="Guide",
            lesson_recall_guide_parts={"en": "English"},
        )
        restricted = course.restricted_to([])
        assert restricted.lesson_recall_guide == "Guide"
        assert restricted.lesson_recall_guide_parts == {"en": "English"}


class TestLessonRecallGuidePartsLoading:
    def test_a_course_without_a_guide_has_no_guide_for_a_language(self) -> None:
        with pytest.raises(ValueError, match="no lesson_recall.md"):
            Course([make_exercise()]).lesson_recall_guide_for("ru")

    def test_loads_the_language_parts(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text("Common", encoding="utf-8")
        (tmp_path / "lesson_recall.en.md").write_text(
            "\n## Rules for English\n", encoding="utf-8"
        )
        with tmp_yaml_file([], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.lesson_recall_guide_parts == {"en": "## Rules for English"}
        assert course.lesson_recall_guide_for("en") == (
            "Common",
            "## Rules for English",
        )
        assert course.lesson_recall_guide_for("ru") == ("Common",)

    def test_a_course_without_language_parts_has_none(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text("Common", encoding="utf-8")
        with tmp_yaml_file([], filename="exercises/government.yaml"):
            course = Course.load(tmp_path)
        assert course.lesson_recall_guide_parts == {}

    def test_an_empty_language_part_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text("Common", encoding="utf-8")
        (tmp_path / "lesson_recall.en.md").write_text(" \n", encoding="utf-8")
        with (
            tmp_yaml_file([], filename="exercises/government.yaml"),
            pytest.raises(ValueError, match="lesson_recall.en.md is empty"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize("name", ["lesson_recall.de.md", "lesson_recall.draft.md"])
    def test_a_part_of_a_code_that_isnt_a_language_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        name: str,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text("Common", encoding="utf-8")
        (tmp_path / name).write_text("Rules", encoding="utf-8")
        with (
            tmp_yaml_file([], filename="exercises/government.yaml"),
            pytest.raises(ValueError, match=f"{name}: .* isn't a language"),
        ):
            Course.load(tmp_path)

    def test_a_part_of_a_language_outside_the_course_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.md").write_text("Common", encoding="utf-8")
        (tmp_path / "lesson_recall.tr.md").write_text("Rules", encoding="utf-8")
        with (
            tmp_yaml_file([], filename="exercises/government.yaml"),
            pytest.raises(ValueError, match=r"language parts for \['tr'\]"),
        ):
            Course.load(tmp_path)

    def test_a_language_part_without_the_common_part_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
    ) -> None:
        (tmp_path / "lesson_recall.en.md").write_text("Rules", encoding="utf-8")
        with (
            tmp_yaml_file([], filename="exercises/government.yaml"),
            pytest.raises(ValueError, match="needs lesson_recall.md"),
        ):
            Course.load(tmp_path)


class TestCourseLanguages:
    def test_a_course_without_course_yaml_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        (tmp_path / "course.yaml").unlink()
        with (
            pytest.raises(FileNotFoundError),
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize("key", ["languages", "default_language"])
    def test_course_yaml_without_a_key_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile, key: str
    ) -> None:
        config = {"languages": ["ru"], "default_language": "ru"}
        del config[key]
        with (
            pytest.raises(ValueError, match=f"course.yaml must set {key}"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            Course.load(tmp_path)

    def test_course_yaml_sets_the_languages_in_order_and_the_default(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        config = {"languages": ["en", "ru"], "default_language": "ru"}
        with (
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            course = Course.load(tmp_path)

        assert (course.languages, course.default_language) == (("en", "ru"), "ru")

    def test_a_default_language_beyond_the_course_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        config = {"languages": ["ru"], "default_language": "en"}
        with (
            pytest.raises(ValueError, match="default_language 'en' must be one of"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            Course.load(tmp_path)

    def test_a_course_of_one_language_needs_no_other_texts(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        exercise_data = make_exercise_data(description={"ru": "ждать"}) | {
            "explanation": {"ru": "warten + Akk"}
        }
        topics = _in_area(
            {
                "group": {
                    "title": {"ru": "Группа"},
                    "topics": {"government": {"instruction": {"ru": "Вставьте"}}},
                }
            }
        )
        config = {"languages": ["ru"], "default_language": "ru"}
        with (
            tmp_yaml_file([exercise_data], filename="exercises/group.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            course = Course.load(tmp_path)

        assert course.languages == ("ru",)

    def test_a_text_in_a_language_beyond_the_course_is_allowed(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        config = {"languages": ["ru"], "default_language": "ru"}
        with (
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            course = Course.load(tmp_path)

        assert set(course.exercises[0].explanation) == {"ru", "en"}

    @pytest.mark.parametrize(
        ("languages", "message"),
        [
            ([], "must not be empty"),
            (["ru", "ru"], "must not repeat a language"),
            (["ru", "de"], "must be a subset"),
            ("ru", "must be a list of language codes"),
            ([1], "must be a list of language codes"),
        ],
    )
    def test_wrong_languages_raise(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        languages: object,
        message: str,
    ) -> None:
        config = {"languages": languages, "default_language": "ru"}
        with (
            pytest.raises(ValueError, match=message),
            tmp_yaml_file([make_exercise_data()], filename="exercises/government.yaml"),
            tmp_yaml_file(config, filename="course.yaml"),
        ):
            Course.load(tmp_path)

    def test_an_explanation_without_a_course_language_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        exercise_data = dict(make_exercise_data()) | {
            "explanation": {"ru": "warten + Akk"}
        }
        with (
            pytest.raises(
                ValueError,
                match=r"explanation has no text for the course languages \['en'\]",
            ),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_a_description_without_a_course_language_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        exercise_data = make_exercise_data(description={"ru": "ждать"})
        with (
            pytest.raises(ValueError, match="description has no text"),
            tmp_yaml_file([exercise_data], filename="exercises/government.yaml"),
        ):
            Course.load(tmp_path)

    def test_a_group_title_without_a_course_language_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        topics = _in_area(
            {"group": {"title": {"ru": "Группа"}, "topics": {"government": None}}}
        )
        with (
            pytest.raises(ValueError, match="'group' title has no text"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/group.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_an_instruction_without_a_course_language_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        topics = _grouped({"government": {"instruction": {"ru": "Вставьте"}}})
        with (
            pytest.raises(ValueError, match="'government' instruction has no text"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/group.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_a_narrower_view_doesnt_check_the_texts_again(self) -> None:
        # restricted_to() makes a new Course for every request
        course = Course([make_exercise()])

        with patch.object(Course, "_check_texts") as check_texts:
            course.restricted_to(["government"])

        check_texts.assert_not_called()

    def test_an_instruction_in_an_unknown_language_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        instruction = {"ru": "Вставьте", "en": "Enter", "de": "Ergänzen"}
        topics = _grouped({"government": {"instruction": instruction}})
        with (
            pytest.raises(ValueError, match="instruction keys must be a subset"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/group.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)


_TITLE: dict[Language, str] = {"ru": "Группа", "en": "Group"}
_GRAMMAR = {
    "title": {"ru": "Грамматика", "en": "Grammar"},
    "groups": {"verbs": {"title": _TITLE, "topics": {"government": None}}},
}
_VOCABULARY = {
    "title": {"ru": "Лексика", "en": "Vocabulary"},
    "groups": {"art": {"title": _TITLE, "topics": {"art_meaning": None}}},
}
_TOPICS_IN_AREAS = {"areas": {"grammar": _GRAMMAR, "vocabulary": _VOCABULARY}}


def _with_vocabulary(**keys: object) -> dict:
    return {"areas": {"grammar": _GRAMMAR, "vocabulary": _VOCABULARY | keys}}


class TestAreas:
    def test_loads_areas_and_their_topic_groups_in_order(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        topics = _with_vocabulary(
            groups=_VOCABULARY["groups"]
            | {"work": {"title": _TITLE, "topics": {"work_meaning": None}}}
        )
        with (
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)

        assert course.areas == {
            "grammar": Area(title={"ru": "Грамматика", "en": "Grammar"}),
            "vocabulary": Area(title={"ru": "Лексика", "en": "Vocabulary"}),
        }
        assert list(course.areas) == ["grammar", "vocabulary"]
        assert list(course.topic_groups) == ["verbs", "art", "work"]
        assert course.topic_groups["verbs"] == TopicGroup(
            title=_TITLE, topics=frozenset({"government"}), area="grammar"
        )
        assert course.topic_groups["work"].area == "vocabulary"

    def test_topic_groups_at_the_top_level_raise(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        topics = {
            "verbs": {"title": _TITLE, "topics": {"government": None}},
            "nouns": {"title": _TITLE, "topics": {"genus": None}},
        }
        with (
            pytest.raises(
                ValueError,
                match=r"must have only the key areas at the top level, "
                r"got \['nouns', 'verbs'\]",
            ),
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_every_topic_group_is_in_the_empty_selection_without_opt_in(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(_TOPICS_IN_AREAS, filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)

        assert course.empty_selection_groups == ("verbs", "art")

    def test_the_empty_selection_leaves_out_the_topic_groups_of_an_opt_in_area(
        self,
    ) -> None:
        course = Course(
            [make_exercise()],
            areas={
                "grammar": Area(title=_TITLE),
                "vocabulary": Area(title=_TITLE, opt_in=True),
            },
            topic_groups={
                "verbs": TopicGroup(_TITLE, frozenset({"a"}), area="grammar"),
                "art": TopicGroup(_TITLE, frozenset({"b"}), area="vocabulary"),
                "nouns": TopicGroup(_TITLE, frozenset({"c"}), area="grammar"),
            },
        )

        assert course.empty_selection_groups == ("verbs", "nouns")

    def test_loads_an_opt_in_area(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(_with_vocabulary(opt_in=True), filename="topics.yaml"),
        ):
            course = Course.load(tmp_path)

        assert course.areas["vocabulary"].opt_in
        assert course.empty_selection_groups == ("verbs",)

    @pytest.mark.parametrize(
        ("topics", "error", "message"),
        [
            (
                _with_vocabulary(hidden=True),
                ValueError,
                r"area 'vocabulary' has unknown keys \['hidden'\]",
            ),
            (
                {"areas": {"vocabulary": {"groups": _VOCABULARY["groups"]}}},
                ValueError,
                "area 'vocabulary' must have a title",
            ),
            (
                _with_vocabulary(opt_in="no"),
                TypeError,
                "opt_in of area 'vocabulary' must be true or false",
            ),
            (
                _with_vocabulary(title={"ru": "Лексика"}),
                ValueError,
                "area 'vocabulary' title has no text",
            ),
            (
                _with_vocabulary(title={"de": "Wortschatz"}),
                ValueError,
                "must be a subset",
            ),
            (
                _with_vocabulary(groups={}),
                ValueError,
                "area 'vocabulary' has no topic group",
            ),
            (
                {"areas": {"vocabulary": {"title": _TITLE}}},
                ValueError,
                "area 'vocabulary' has no topic group",
            ),
            (
                _with_vocabulary(groups=_GRAMMAR["groups"]),
                ValueError,
                "topic group 'verbs' is in both 'grammar' and 'vocabulary' areas",
            ),
            (
                _with_vocabulary(
                    groups={"grammar": {"title": _TITLE, "topics": {"a": None}}}
                ),
                ValueError,
                "topic group id 'grammar' is also an area id",
            ),
            (
                _TOPICS_IN_AREAS
                | {"nouns": {"title": _TITLE, "topics": {"genus": None}}},
                ValueError,
                r"at the top level, got \['areas', 'nouns'\]",
            ),
            (
                _with_vocabulary(groups=["art"]),
                TypeError,
                "groups of area 'vocabulary' must be a mapping",
            ),
            (
                _with_vocabulary(groups={2024: {"title": _TITLE}}),
                TypeError,
                "topic group id 2024 must be a string",
            ),
            (
                {"areas": {True: _GRAMMAR}},
                TypeError,
                "area id True must be a string",
            ),
            (
                {"areas": {}},
                ValueError,
                "areas must not be empty",
            ),
            (
                {"areas": {"grammar": "Grammar"}},
                TypeError,
                "area 'grammar' must be a mapping of its keys",
            ),
            (
                _with_vocabulary(groups={"art": "Art"}),
                TypeError,
                "topic group 'art' must be a mapping of its keys",
            ),
            (
                {"areas": ["grammar", "vocabulary"]},
                TypeError,
                "areas must be a mapping of area ids",
            ),
        ],
    )
    def test_a_wrong_area_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        topics: dict,
        error: type[Exception],
        message: str,
    ) -> None:
        with (
            pytest.raises(error, match=message),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize(
        ("area_id", "message"),
        [
            ("word-lists", "must not contain '-'"),
            ("en", "must not be a language of the bot"),
        ],
    )
    def test_a_wrong_area_id_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile, area_id: str, message: str
    ) -> None:
        topics = {"areas": {area_id: _GRAMMAR}}
        with (
            pytest.raises(ValueError, match=f"area id '{area_id}' {message}"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    @pytest.mark.parametrize(
        ("group_id", "message"),
        [
            ("verb-government", "must not contain '-'"),
            ("ru", "must not be a language of the bot"),
        ],
    )
    def test_a_wrong_topic_group_id_raises(
        self,
        tmp_path: Path,
        tmp_yaml_file: TmpYamlFile,
        group_id: str,
        message: str,
    ) -> None:
        groups = {group_id: {"title": _TITLE, "topics": {"government": None}}}
        topics = {"areas": {"grammar": _GRAMMAR | {"groups": groups}}}
        with (
            pytest.raises(ValueError, match=f"topic group id '{group_id}' {message}"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(topics, filename="topics.yaml"),
        ):
            Course.load(tmp_path)

    def test_a_course_of_opt_in_areas_only_raises(
        self, tmp_path: Path, tmp_yaml_file: TmpYamlFile
    ) -> None:
        with (
            pytest.raises(ValueError, match="at least one area must not be opt_in"),
            tmp_yaml_file([make_exercise_data()], filename="exercises/verbs.yaml"),
            tmp_yaml_file(
                {"areas": {"grammar": _GRAMMAR | {"opt_in": True}}},
                filename="topics.yaml",
            ),
        ):
            Course.load(tmp_path)
