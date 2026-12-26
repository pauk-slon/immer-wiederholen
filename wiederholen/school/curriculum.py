import hashlib
import json
import random
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Final, Literal, Self, TypedDict

import yaml

from wiederholen.school.i18n import LANGUAGES, Language

type Topic = str

CEFR_LEVELS: Final = ("A1", "A2", "B1", "B2", "C1", "C2")


def fold_case(text: str) -> str:
    # casefold() is Unicode caseless matching. Unlike lower(), it also
    # matches spellings like ss for ß
    return text.strip().casefold()


def _as_list(answer: object) -> object:
    # A course author writes a single answer as a plain string
    return [answer] if isinstance(answer, str) else answer


def _check_language_keys(name: str, texts: Collection[str]) -> None:
    if not set(texts).issubset(LANGUAGES):
        raise ValueError(
            f"{name} keys must be a subset of {LANGUAGES}, got {set(texts)}"
        )


def _check_course_language_keys(
    name: str, texts: Collection[str], languages: Sequence[Language]
) -> None:
    if missing := [language for language in languages if language not in texts]:
        raise ValueError(f"{name} has no text for the course languages {missing}")


def _check_answer_type(answer: object) -> None:
    if not isinstance(answer, list) or not all(
        isinstance(item, str) for item in answer
    ):
        raise ValueError(
            f"answer must be a string or a list of strings, got {answer!r}"
        )


def _check_task_material(question: str) -> None:
    """Parentheses in a question hold only the material of the task (see
    docs/course-format.md), so each pair must be plain and non-empty."""
    opened_at = None
    for position, character in enumerate(question):
        if character == "(":
            if opened_at is not None:
                raise ValueError(f"question {question!r} must not nest parentheses")
            opened_at = position
        elif character == ")":
            if opened_at is None:
                raise ValueError(f"question {question!r} must open its parentheses")
            if not question[opened_at + 1 : position].strip():
                raise ValueError(
                    f"question {question!r} must not have empty parentheses"
                )
            opened_at = None
    if opened_at is not None:
        raise ValueError(f"question {question!r} must close its parentheses")


def _is_arrangement(text: str, chunks: Sequence[str]) -> bool:
    # Whether text is all the chunks joined with spaces, in some order. Both
    # are already folded, because a new order can move a capital letter
    if not chunks:
        return text == ""
    tried: set[str] = set()
    for index, chunk in enumerate(chunks):
        if chunk in tried:
            continue
        tried.add(chunk)
        if text == chunk:
            rest = ""
        elif text.startswith(chunk + " "):
            rest = text[len(chunk) + 1 :]
        else:
            continue
        if _is_arrangement(rest, [*chunks[:index], *chunks[index + 1 :]]):
            return True
    return False


def _check_level(level: object) -> None:
    if level is None:
        return
    if (
        not isinstance(level, list)
        or not 1 <= len(level) <= 2
        or not all(item in CEFR_LEVELS for item in level)
    ):
        raise ValueError(
            f"level must be a list of one or two of {CEFR_LEVELS}, got {level!r}"
        )
    if (
        len(level) == 2
        and CEFR_LEVELS.index(level[1]) != CEFR_LEVELS.index(level[0]) + 1
    ):
        raise ValueError(f"level {level} must be two adjacent levels in order")


@dataclass(frozen=True)
class Recall:
    question: str
    answer: list[str]
    hint: dict[Language, str] | None = None

    def __post_init__(self) -> None:
        _check_task_material(self.question)
        _check_answer_type(self.answer)
        if len(self.answer) == 0:
            raise ValueError("recall.answer must not be empty")
        if self.hint is not None:
            _check_language_keys("recall.hint", self.hint)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Self:
        d = dict(d)
        d["answer"] = _as_list(d.get("answer"))
        return cls(**d)


@dataclass(frozen=True)
class Pair:
    """A word and a topic, as the exercises of the course write them."""

    word: str
    topic: str


@dataclass(frozen=True)
class Exercise:
    word: str
    topic: Topic
    question: str
    answer: list[str]
    distractors: list[str]
    explanation: dict[Language, str]
    recalls: list[Recall] = field(default_factory=list)
    description: dict[Language, str] | None = None
    word_bank: list[str] | None = None
    grammar_classes: list[str] | None = None
    # The illustration (see docs/authoring.md): None for one drawn from
    # description, a scene in English for one drawn from the scene, or False
    # for no illustration
    cue: str | Literal[False] | None = None
    # The CEFR estimate of what the exercise tests: one level, or two
    # adjacent levels for a point between them. Only the course has it (see
    # to_dict()), so it doesn't take part in a comparison either
    level: list[str] | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        _check_task_material(self.question)
        _check_level(self.level)
        _check_answer_type(self.answer)
        if len(self.answer) == 0:
            raise ValueError("answer must not be empty")
        # Compared the way an answer is checked, so that two answers can't
        # differ only in case or surrounding spaces
        if len({fold_case(answer) for answer in self.answer}) != len(self.answer):
            raise ValueError(f"answer {self.answer} must not repeat an answer")
        # Stripped the way an answer is checked, but not folded, because an
        # option can differ from an answer only in case
        if {answer.strip() for answer in self.answer} & {
            distractor.strip() for distractor in self.distractors
        }:
            raise ValueError(f"answer {self.answer} must not be in distractors")
        # Every language of the course is checked by Course, which knows them
        _check_language_keys("explanation", self.explanation)
        if self.description is not None:
            _check_language_keys("description", self.description)
        if self.word_bank is not None:
            if " ".join(self.word_bank) != self.primary_answer:
                raise ValueError(
                    f"word_bank {self.word_bank} must join into answer "
                    f"'{self.primary_answer}'"
                )
            folded_chunks = [fold_case(chunk) for chunk in self.word_bank]
            for answer in self.answer[1:]:
                if not _is_arrangement(fold_case(answer), folded_chunks):
                    raise ValueError(
                        f"answer '{answer}' must be an order of word_bank {self.word_bank}"
                    )
            folded_answers = {fold_case(answer) for answer in self.answer}
            folded_distractors = [fold_case(d) for d in self.distractors]
            if len(set(folded_distractors)) != len(folded_distractors):
                raise ValueError(
                    f"distractors {self.distractors} must not repeat an order"
                )
            for distractor in self.distractors:
                folded_distractor = fold_case(distractor)
                if not _is_arrangement(folded_distractor, folded_chunks):
                    raise ValueError(
                        f"distractor '{distractor}' must be an order of word_bank "
                        f"{self.word_bank}"
                    )
                if folded_distractor in folded_answers:
                    raise ValueError(
                        f"distractor '{distractor}' must not be an answer in another case"
                    )
        if self.grammar_classes is not None and len(self.grammar_classes) == 0:
            raise ValueError("grammar_classes must not be empty if set")
        if (
            self.cue is not None
            and self.cue is not False
            and (not isinstance(self.cue, str) or not self.cue.strip())
        ):
            raise ValueError(f"cue must be a scene or false, got {self.cue!r}")

    def to_dict(self) -> dict:
        d = asdict(self)
        # Without an unset cue, so an exercise without it keeps its
        # content_key, and a version before the field can still read the
        # exercises that the bot and the web app store
        if d["cue"] is None:
            del d["cue"]
        # Never with the level: the selection reads it from the course, so a
        # stored copy doesn't need it. content_key stays the same when the
        # course gets levels, and a version before the field can still read
        # the stored exercises
        del d["level"]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Self:
        d = dict(d)
        d["answer"] = _as_list(d.get("answer"))
        if d.get("recalls") is not None:
            d["recalls"] = [Recall.from_dict(r) for r in d["recalls"]]
        return cls(**d)

    @property
    def primary_answer(self) -> str:
        # The form that the exercise teaches: the one word for
        # chains_by_answer and word_bank, and the only answer shown with
        # the topic setting show_primary_answer_only
        return self.answer[0]

    @property
    def level_key(self) -> float | None:
        # A number for sorting: A1 is 1, C2 is 6, and two levels get their
        # mean
        if self.level is None:
            return None
        return sum(CEFR_LEVELS.index(level) + 1 for level in self.level) / len(
            self.level
        )

    @property
    def cue_key(self) -> str:
        # A hash of `question`, not a stored field — this is the one place
        # the derivation lives, so wiederholen.school.authoring.cues (the
        # worker, which uploads under this key) and
        # wiederholen.school.cue_store (which
        # looks it up at render time) can never disagree about what an
        # exercise's key is. Deliberately keyed by `question`, not e.g.
        # `word`+`topic`: several exercises in the same _meaning topic can
        # share a word while each describing a distinct, separately-
        # illustrated sentence (see docs/authoring.md).
        # A consequence worth accepting rather than working around: editing
        # `question` later (as the word_bank migration did) changes this
        # hash, silently orphaning whatever cue was generated for the old
        # wording — safe (never a mismatched cue), just means a re-run of
        # the worker is needed after a content edit that touches wording.
        # A scene in `cue` is part of the key for the same reason: a new
        # scene gets a new illustration, and the other cues keep their keys
        # (ADR 0030).
        if isinstance(self.cue, str):
            return hashlib.sha256(f"{self.question}\n{self.cue}".encode()).hexdigest()
        return hashlib.sha256(self.question.encode()).hexdigest()

    @cached_property
    def content_key(self) -> str:
        # A hash of every field, so a lesson can refer to an exercise in the
        # course (see wiederholen.school.tutoring.lesson). Not cue_key: a
        # question can repeat across topics (a bare verb in partizip_ii and
        # in praeteritum) and even within one pair with different answers.
        # Any edit to the exercise changes the key, and a lesson then skips
        # the exercise rather than show an outdated version. Cached, because
        # Tutor indexes the whole course by it on every request, and the
        # course and its exercises are loaded once.
        content = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()


_SHUFFLE_ATTEMPTS: Final = 100


def shuffle_word_bank(word_bank: Sequence[str], answers: Sequence[str]) -> list[str]:
    # Shared by wiederholen.bot (re-inserted as a "(a / b / c)" parenthetical
    # after the question) and wiederholen.web (rendered as tap-to-arrange
    # tiles) — one shuffle-with-reshuffle-guard implementation rather than
    # each frontend keeping its own copy. A single-chunk word_bank has no
    # other permutation to land on, so it's returned as-is without
    # reshuffling.
    if len(word_bank) < 2:
        return list(word_bank)
    solved = {fold_case(answer) for answer in answers}
    shuffled = list(word_bank)
    # Reshuffle on the chance (real for a short sentence) that shuffle()
    # lands on an order that is an answer — the learner should never be
    # handed an already-solved word bank. The attempts are limited, because
    # every order can be an answer, as for [Ja, ja] with the answer "Ja ja"
    for _ in range(_SHUFFLE_ATTEMPTS):
        random.shuffle(shuffled)
        if fold_case(" ".join(shuffled)) not in solved:
            break
    return shuffled


def _check_id(kind: str, item_id: object) -> None:
    if not isinstance(item_id, str):
        raise TypeError(f"{kind} id {item_id!r} must be a string, put it in quotes")
    # A /start link carries the ids after the language: "ru-verbs-nouns"
    if "-" in item_id:
        raise ValueError(f"{kind} id {item_id!r} must not contain '-'")
    if item_id in LANGUAGES:
        raise ValueError(f"{kind} id {item_id!r} must not be a language of the bot")


@dataclass(frozen=True)
class Area:
    title: dict[Language, str]
    opt_in: bool = False

    def __post_init__(self) -> None:
        _check_language_keys("area title", self.title)


@dataclass(frozen=True)
class TopicGroup:
    # A learner-facing bundle of topics, chosen as one unit (e.g. via the
    # bot's /topics) — a topic and the topics it chains/gates into belong
    # together, so a learner never picks a gated topic without its source.
    title: dict[Language, str]
    topics: frozenset[Topic]
    hide_score: bool = False
    area: str = field(kw_only=True)

    def __post_init__(self) -> None:
        _check_language_keys("topic group title", self.title)


_AREA_KEYS: Final = frozenset({"title", "opt_in", "groups"})
_GROUP_KEYS: Final = frozenset({"title", "topics", "hide_score"})
_TOPIC_SETTINGS: Final = frozenset(
    {
        "chains",
        "gates",
        "chains_by_answer",
        "instruction",
        "cue_generation",
        "show_primary_answer_only",
    }
)


class _LanguagesConfig(TypedDict):
    languages: tuple[Language, ...]
    default_language: Language


class _TopicsConfig(TypedDict):
    areas: dict[str, Area]
    topic_groups: dict[str, TopicGroup]
    word_chained_topics: dict[str, list[str]]
    answer_chained_topics: dict[str, list[str]]
    gated_topics: frozenset[str]
    topic_instructions: dict[str, dict[Language, str]]
    cue_generatable_topics: frozenset[str]
    primary_answer_only_topics: frozenset[str]


@dataclass(frozen=True)
class Course:
    exercises: Sequence[Exercise]
    topic_groups: Mapping[str, TopicGroup] = field(default_factory=dict, kw_only=True)
    word_chained_topics: Mapping[str, Sequence[str]] = field(
        default_factory=dict,
        kw_only=True,
    )
    answer_chained_topics: Mapping[str, Sequence[str]] = field(
        default_factory=dict,
        kw_only=True,
    )
    gated_topics: frozenset[str] = field(default_factory=frozenset, kw_only=True)
    topic_instructions: Mapping[str, Mapping[Language, str]] = field(
        default_factory=dict,
        kw_only=True,
    )
    cue_generatable_topics: frozenset[str] = field(
        default_factory=frozenset, kw_only=True
    )
    primary_answer_only_topics: frozenset[str] = field(
        default_factory=frozenset, kw_only=True
    )
    # The course's guide for a lesson recall: how to write the task and how
    # to check a translation (ADR 0031). None if the course has no
    # lesson_recall.md
    lesson_recall_guide: str | None = field(default=None, kw_only=True)
    # The rules of the guide for the learners of one language, from
    # lesson_recall.<language>.md. Optional for each language
    lesson_recall_guide_parts: Mapping[Language, str] = field(
        default_factory=dict, kw_only=True
    )
    # The languages of the interface that the course has texts for, from
    # course.yaml, in the order of the /language menu. The defaults are only
    # for a course built in code
    languages: tuple[Language, ...] = field(default=("ru", "en"), kw_only=True)
    # One of languages, for a learner whose language the course doesn't have
    default_language: Language = field(default="ru", kw_only=True)
    # In the order of /topics
    areas: Mapping[str, Area] = field(default_factory=dict, kw_only=True)

    def __post_init__(self) -> None:
        if not self.languages:
            raise ValueError("languages must not be empty")
        if len(set(self.languages)) != len(self.languages):
            raise ValueError(f"languages {self.languages} must not repeat a language")
        if not set(self.languages).issubset(LANGUAGES):
            raise ValueError(
                f"languages must be a subset of {LANGUAGES}, got {self.languages}"
            )
        if self.default_language not in self.languages:
            raise ValueError(
                f"default_language {self.default_language!r} must be one of "
                f"languages {self.languages}"
            )
        if self.lesson_recall_guide_parts and self.lesson_recall_guide is None:
            raise ValueError("a language part of the guide needs lesson_recall.md")
        if extra := set(self.lesson_recall_guide_parts) - set(self.languages):
            raise ValueError(
                f"the guide has language parts for {sorted(extra)}, which aren't "
                f"in languages {self.languages}"
            )

    def lesson_recall_guide_for(self, language: Language) -> tuple[str, ...]:
        # The common part, then the part of the language if the course has
        # one. Each becomes a cached block of the system prompt, so the
        # languages share the cached common part (docs/authoring.md)
        if self.lesson_recall_guide is None:
            raise ValueError("the course has no lesson_recall.md")
        part = self.lesson_recall_guide_parts.get(language)
        if part is None:
            return (self.lesson_recall_guide,)
        return (self.lesson_recall_guide, part)

    def _check_texts(self) -> None:
        # Only at loading, because restricted_to() makes a new Course for
        # every request
        for exercise in self.exercises:
            name = f"exercise {exercise.question!r}"
            _check_course_language_keys(
                f"{name} explanation", exercise.explanation, self.languages
            )
            if exercise.description is not None:
                _check_course_language_keys(
                    f"{name} description", exercise.description, self.languages
                )
        for group_id, group in self.topic_groups.items():
            _check_course_language_keys(
                f"topic group {group_id!r} title", group.title, self.languages
            )
        for area_id, area in self.areas.items():
            _check_course_language_keys(
                f"area {area_id!r} title", area.title, self.languages
            )
        for topic, instruction in self.topic_instructions.items():
            _check_language_keys(f"topic {topic!r} instruction", instruction)
            _check_course_language_keys(
                f"topic {topic!r} instruction", instruction, self.languages
            )

    def _check_areas(self) -> None:
        # Only at loading, as _check_texts()
        for group_id in self.topic_groups:
            if group_id in self.areas:
                raise ValueError(f"topic group id {group_id!r} is also an area id")
        for area_id in self.areas:
            if not any(group.area == area_id for group in self.topic_groups.values()):
                raise ValueError(f"area {area_id!r} has no topic group")
        if all(area.opt_in for area in self.areas.values()):
            raise ValueError("at least one area must not be opt_in")

    @cached_property
    def empty_selection_groups(self) -> tuple[str, ...]:
        return tuple(
            group_id
            for group_id, group in self.topic_groups.items()
            if not self.areas[group.area].opt_in
        )

    @cached_property
    def empty_selection(self) -> Self:
        # What a learner who chose no topic group practices
        return self.restricted_to_groups(self.empty_selection_groups)

    def restricted_to_groups(self, groups: Collection[str]) -> Self:
        if set(groups) == set(self.topic_groups):
            return self
        return self.restricted_to(
            topic for group_id in groups for topic in self.topic_groups[group_id].topics
        )

    @staticmethod
    def _load_exercises(
        path: Path, topic_groups: Mapping[str, TopicGroup]
    ) -> list[Exercise]:
        if not path.is_dir():
            raise ValueError(
                f"{path.name}/ must be a directory with a file for each topic "
                "group (see docs/course-format.md)"
            )
        # Otherwise the exercises of a misnamed file never reach a learner
        group_files = {f"{group_id}.yaml" for group_id in topic_groups}
        if unknown := sorted(
            entry.name
            for entry in path.iterdir()
            if not entry.name.startswith(".") and entry.name not in group_files
        ):
            raise ValueError(
                f"{path.name}/ has {unknown}, but each file must be named after "
                "a topic group of topics.yaml, such as verb_forms.yaml"
            )
        exercises: list[Exercise] = []
        for group_id, group in topic_groups.items():
            group_file = path / f"{group_id}.yaml"
            if not group_file.exists():
                continue
            name = f"{path.name}/{group_file.name}"
            with open(group_file) as f:
                items = yaml.safe_load(f) or []
            if not isinstance(items, list):
                raise TypeError(f"{name} must be a list of exercises")
            for item in items:
                exercise = Exercise.from_dict(item)
                if exercise.topic not in group.topics:
                    raise ValueError(
                        f"exercise {exercise.question!r} in {name} has topic "
                        f"{exercise.topic!r}, which isn't in topic group "
                        f"{group_id!r}"
                    )
                exercises.append(exercise)
        return exercises

    @staticmethod
    def _load_areas_and_groups(
        path: Path, data: object
    ) -> tuple[dict[str, Area], list[tuple[str, dict, str]]]:
        if not isinstance(data, dict) or set(data) != {"areas"}:
            keys = sorted(data) if isinstance(data, dict) else []
            raise ValueError(
                f"{path.name} must have only the key areas at the top level, "
                f"got {keys}. Put the topic groups under groups of an area "
                "(see docs/course-format.md)"
            )
        if not isinstance(data["areas"], dict):
            raise TypeError(f"{path.name} areas must be a mapping of area ids")
        if not data["areas"]:
            raise ValueError(f"{path.name} areas must not be empty")
        areas: dict[str, Area] = {}
        groups: list[tuple[str, dict, str]] = []
        area_by_group: dict[str, str] = {}
        for area_id, area in data["areas"].items():
            _check_id("area", area_id)
            area = area or {}
            if not isinstance(area, dict):
                raise TypeError(f"area {area_id!r} must be a mapping of its keys")
            if unknown := set(area) - _AREA_KEYS:
                raise ValueError(f"area {area_id!r} has unknown keys {sorted(unknown)}")
            if "title" not in area:
                raise ValueError(f"area {area_id!r} must have a title")
            opt_in = area.get("opt_in", False)
            if not isinstance(opt_in, bool):
                raise TypeError(f"opt_in of area {area_id!r} must be true or false")
            areas[area_id] = Area(title=area["title"], opt_in=opt_in)
            area_groups = area.get("groups") or {}
            if not isinstance(area_groups, dict):
                raise TypeError(
                    f"groups of area {area_id!r} must be a mapping of topic group ids"
                )
            for group_id, group in area_groups.items():
                # The stored selection and /start links name a topic group
                # without its area
                if group_id in area_by_group:
                    raise ValueError(
                        f"topic group {group_id!r} is in both "
                        f"{area_by_group[group_id]!r} and {area_id!r} areas"
                    )
                area_by_group[group_id] = area_id
                groups.append((group_id, group, area_id))
        return areas, groups

    @classmethod
    def _load_topics(cls, path: Path) -> _TopicsConfig:
        with open(path) as f:
            data = yaml.safe_load(f)
        topic_groups: dict[str, TopicGroup] = {}
        group_by_topic: dict[Topic, str] = {}
        word_chained_topics: dict[str, list[str]] = {}
        gated_topics: set[str] = set()
        gates_by_source: dict[str, list[str]] = {}
        answer_chained_topics: dict[str, list[str]] = {}
        topic_instructions: dict[str, dict[Language, str]] = {}
        cue_generatable_topics: set[str] = set()
        primary_answer_only_topics: set[str] = set()
        areas, groups = cls._load_areas_and_groups(path, data)
        for group_id, group, area_id in groups:
            _check_id("topic group", group_id)
            if not isinstance(group, dict):
                raise TypeError(
                    f"topic group {group_id!r} must be a mapping of its keys"
                )
            if unknown := set(group) - _GROUP_KEYS:
                raise ValueError(
                    f"topic group '{group_id}' has unknown keys {sorted(unknown)}"
                )
            topics = group.get("topics") or {}
            hide_score = group.get("hide_score", False)
            if not isinstance(hide_score, bool):
                raise TypeError(
                    f"hide_score of topic group '{group_id}' must be true or false"
                )
            topic_groups[group_id] = TopicGroup(
                title=group["title"],
                topics=frozenset(topics),
                hide_score=hide_score,
                area=area_id,
            )
            for source, relations in topics.items():
                if source in group_by_topic:
                    raise ValueError(
                        f"topic '{source}' is in both '{group_by_topic[source]}' "
                        f"and '{group_id}' topic groups"
                    )
                group_by_topic[source] = group_id
                relations = relations or {}
                if unknown := set(relations) - _TOPIC_SETTINGS:
                    raise ValueError(
                        f"topic '{source}' has unknown settings {sorted(unknown)}"
                    )
                chains = relations.get("chains", [])
                gates = relations.get("gates", [])
                word_chained_topics[source] = list(dict.fromkeys([*chains, *gates]))
                gated_topics.update(gates)
                gates_by_source[source] = gates
                if chains_by_answer := relations.get("chains_by_answer", []):
                    answer_chained_topics[source] = list(
                        dict.fromkeys(chains_by_answer)
                    )
                if instruction := relations.get("instruction"):
                    topic_instructions[source] = instruction
                if relations.get("cue_generation"):
                    cue_generatable_topics.add(source)
                if relations.get("show_primary_answer_only"):
                    primary_answer_only_topics.add(source)
        # A gated topic only ever unlocks via its source, so selecting its
        # group without the source's would leave it locked forever — chains
        # crossing groups are fine (an unselected dependent is just never
        # expedited, see restricted_to()), gates aren't.
        for source, gates in gates_by_source.items():
            for gated in gates:
                if group_by_topic.get(gated) != group_by_topic[source]:
                    raise ValueError(
                        f"gated topic '{gated}' must be in the same topic group as "
                        f"its source '{source}' ('{group_by_topic[source]}')"
                    )
        return _TopicsConfig(
            areas=areas,
            topic_groups=topic_groups,
            word_chained_topics=word_chained_topics,
            answer_chained_topics=answer_chained_topics,
            gated_topics=frozenset(gated_topics),
            topic_instructions=topic_instructions,
            cue_generatable_topics=frozenset(cue_generatable_topics),
            primary_answer_only_topics=frozenset(primary_answer_only_topics),
        )

    @staticmethod
    def _load_languages(path: Path) -> _LanguagesConfig:
        # Required, so a course never gets languages it has no texts for.
        # Course checks the values
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        for key in ("languages", "default_language"):
            if key not in data:
                raise ValueError(f"{path.name} must set {key}")
        languages = data["languages"]
        if not isinstance(languages, list) or not all(
            isinstance(language, str) for language in languages
        ):
            raise ValueError(
                f"{path.name} languages must be a list of language codes, "
                f"got {languages!r}"
            )
        return _LanguagesConfig(
            languages=tuple(languages),
            default_language=data["default_language"],
        )

    @staticmethod
    def _load_lesson_recall_guide(path: Path) -> str | None:
        if not path.exists():
            return None
        guide = path.read_text(encoding="utf-8").strip()
        # An empty guide would reach the model as no method at all
        if not guide:
            raise ValueError(f"{path.name} is empty")
        return guide

    @classmethod
    def _load_lesson_recall_guide_parts(cls, path: Path) -> dict[Language, str]:
        # Any file of the pattern must be a part, so a typo in its name
        # fails the load instead of leaving the part unused
        parts: dict[Language, str] = {}
        for file in sorted(path.glob("lesson_recall.*.md")):
            code = file.name.removeprefix("lesson_recall.").removesuffix(".md")
            if code not in LANGUAGES:
                raise ValueError(f"{file.name}: {code!r} isn't a language")
            part = cls._load_lesson_recall_guide(file)
            assert part is not None
            parts[code] = part
        return parts

    @classmethod
    def load(cls, path: Path) -> Self:
        topics_config = cls._load_topics(path / "topics.yaml")
        exercises = cls._load_exercises(
            path / "exercises", topics_config["topic_groups"]
        )
        for exercise in exercises:
            # The generator never looks at such an exercise, so the author
            # would wait for an illustration that never comes
            if (
                exercise.cue is not None
                and exercise.topic not in topics_config["cue_generatable_topics"]
            ):
                raise ValueError(
                    f"cue is set for {exercise.question!r}, but its topic "
                    f"{exercise.topic!r} has no cue_generation"
                )
        course = cls(
            exercises,
            **topics_config,
            lesson_recall_guide=cls._load_lesson_recall_guide(
                path / "lesson_recall.md"
            ),
            lesson_recall_guide_parts=cls._load_lesson_recall_guide_parts(path),
            **cls._load_languages(path / "course.yaml"),
        )
        course._check_texts()
        course._check_areas()
        return course

    def restricted_to(self, topics: Iterable[Topic]) -> Self:
        # A narrower view of this course, e.g. for a web widget embedded on
        # a page about specific grammar topics — same student_record works
        # against either view, since schedule entries are keyed by
        # (word, topic), not by which Course object selected them.
        #
        # areas/topic_groups/word_chained_topics/answer_chained_topics/
        # gated_topics/topic_instructions/cue_generatable_topics/
        # primary_answer_only_topics
        # are deliberately left untouched rather than filtered down too: a
        # chain/gate pointing at a topic excluded here just never finds an
        # exercise to expedite
        # (Tutor._schedule_linked_pair() already treats "dependent topic has
        # no exercises" as a no-op, the same case a topic with genuinely no
        # exercises in the full course hits), and the rest are inert,
        # unused data for a topic that can never appear in this view's
        # exercises anyway. lesson_recall_guide and lesson_recall_guide_parts
        # stay too: they describe the whole course, and a lesson recall gets
        # only the lesson's exercises.
        allowed = frozenset(topics)
        return replace(
            self,
            exercises=[
                exercise for exercise in self.exercises if exercise.topic in allowed
            ],
        )

    @cached_property
    def pair_levels(self) -> Mapping[tuple[str, str], float]:
        # The lowest level key among the exercises of each pair, for the
        # pairs that have a level. Computed once for each Course object, so a
        # restricted_to() view computes it again
        levels: dict[tuple[str, str], float] = {}
        for exercise in self.exercises:
            if (level_key := exercise.level_key) is None:
                continue
            pair = (exercise.word, exercise.topic)
            levels[pair] = min(levels.get(pair, level_key), level_key)
        return levels

    def shown_answers(self, exercise: Exercise) -> list[str]:
        # The answers a frontend shows: as options of a multiple-choice
        # exercise, and after a mistake. The answer check still accepts
        # every answer
        if exercise.topic in self.primary_answer_only_topics:
            return [exercise.primary_answer]
        return list(exercise.answer)

    def shown_answer_text(self, exercise: Exercise) -> str:
        # The line that a frontend shows after a mistake
        return " / ".join(self.shown_answers(exercise))
