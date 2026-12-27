import random
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from functools import cached_property
from typing import Final, Literal

from wiederholen.school.curriculum import (
    Course,
    Exercise,
    Pair,
    Recall,
    Topic,
    TopicGroup,
    fold_case,
)
from wiederholen.school.tutoring.ability import estimate_ability
from wiederholen.school.tutoring.events import (
    ExerciseAnswered,
    ExerciseSelected,
    LessonFinished,
    LessonRecallMistake,
    LessonStarted,
    NewWordLimitExtended,
    NoExerciseAvailable,
    PracticeStreakBroken,
    PracticeStreakExtended,
    RecallAnswered,
    RecallMode,
    RecallRequested,
    StreakBroken,
    StreakExtended,
    TopicUnlocked,
    emit,
)
from wiederholen.school.tutoring.lesson import Lesson
from wiederholen.school.tutoring.selection import SelectablePairs
from wiederholen.school.tutoring.student_record import (
    LastExercise,
    PracticeStreakEntry,
    StudentRecord,
)


@dataclass(frozen=True)
class FinishedLesson:
    size: int
    correct: int
    # This lesson added a day to the streak or started a new one
    extends_streak: bool
    # The Exercise.content_key values of the exercises that the lesson gave,
    # in their order, of those answered wrong and of those with the first
    # answer to their pair, for a lesson recall (ADR 0031). Each is empty for
    # a lesson started before it was kept
    given_exercise_keys: tuple[str, ...]
    wrong_exercise_keys: tuple[str, ...]
    first_answer_exercise_keys: tuple[str, ...]


@dataclass(frozen=True)
class Mark:
    is_correct: bool
    # The first answer to the pair
    is_new: bool
    recall: RecallMode
    # Set when this answer finished a lesson
    finished_lesson: FinishedLesson | None = None


@dataclass(frozen=True)
class LessonProgress:
    # The shown exercise is the position-th of size
    position: int
    size: int


@dataclass(frozen=True)
class GroupLevel:
    group_id: str
    # Whether the learner answered a pair of the group
    is_started: bool
    # From 0 (below the easiest exercises of the group) to 1 (above the
    # hardest), None until the group has enough answers
    level: float | None


@dataclass(frozen=True)
class Progress:
    answered_today: int
    correct_today: int
    group_levels: tuple[GroupLevel, ...]


@dataclass(frozen=True)
class Streak:
    days: int
    breaks_at: datetime
    # The last days of the streak, in a row, with an answered sentence of a
    # lesson recall. Never more than days
    practice_days: int


class ReminderKind(StrEnum):
    usual = "usual"
    streak = "streak"
    snoozed = "snoozed"
    comeback = "comeback"


class SnoozeResult(StrEnum):
    started = "started"
    # A snooze for the last reminder already started, for example after a
    # double tap
    already_started = "already_started"
    # The learner answered after the last reminder
    not_started = "not_started"


def _is_answer_correct(exercise: Exercise, answer: str) -> bool:
    if not exercise.distractors:
        return any(
            fold_case(answer) == fold_case(correct) for correct in exercise.answer
        )
    # Case can change the meaning, so two options can differ only in case, and an
    # exact match with an option wins. An answer typed instead of chosen, which a
    # phone may capitalize, matches without case only if no other option does
    options = [*exercise.answer, *exercise.distractors]
    if answer.strip() in (option.strip() for option in options):
        return answer.strip() in (correct.strip() for correct in exercise.answer)
    matches = [option for option in options if fold_case(option) == fold_case(answer)]
    return len(matches) == 1 and matches[0] in exercise.answer


def _get_recall_mode(last_exercise: LastExercise) -> RecallMode:
    # A recall follows an answer that has recalls, so the mode is never none
    if last_exercise["is_recall_optional"]:
        return RecallMode.optional
    return RecallMode.required


class Tutor:
    MAX_REPETITION_INTERVAL_DAYS: Final = 60
    GROUP_LEVEL_MIN_PAIRS: Final = 5
    # Both mean 2 right days besides the first meeting and a retry after a
    # mistake
    CONFIRMED_PAIR_MIN_INTERVAL: Final = 4
    CONFIRMED_PAIR_MIN_RIGHT_DAYS: Final = 3
    LINKED_PAIR_DUE_AFTER_DAYS: Final = 1
    REMIND_AFTER: Final = timedelta(hours=24)
    NEW_WORDS_PER_DAY: Final = 7
    # A wrong list of mistakes can't fill the schedule with new pairs
    LESSON_RECALL_PAIRS_TO_INTRODUCE: Final = 3
    NEW_WORD_BUDGET_GRANT: Final = 3
    DAILY_ANSWERS_TARGET: Final = 30
    EXTENDED_NEW_WORDS_PER_DAY_MAX: Final = 20
    STREAK_BREAKS_AFTER: Final = timedelta(hours=36)
    STREAK_DAY_AFTER: Final = timedelta(hours=18)
    STREAK_REMIND_AFTER: Final = timedelta(hours=24)
    STREAK_REMIND_WINDOW: Final = timedelta(hours=1)
    MIN_GAP_BETWEEN_REMINDERS: Final = timedelta(hours=6)
    STREAK_REMIND_MIN_DAYS: Final = 2
    COMEBACK_REMIND_AFTER: Final = timedelta(days=7)
    COMEBACK_REMIND_UNTIL: Final = timedelta(days=60)
    COMEBACK_HOUR_WINDOW: Final = timedelta(hours=1)
    LESSON_SIZE: Final = 1

    def __init__(
        self,
        course: Course,
        student_record: dict,
        *,
        lesson: dict | None = None,
        lesson_size: int = LESSON_SIZE,
        first_lesson_size: int | None = None,
    ) -> None:
        # lesson is the frontend's own dict, changed in place like
        # student_record. Without one, a lesson lasts only as long as this
        # Tutor, which is enough for callers that never show exercises
        if lesson_size < 1:
            raise ValueError(f"lesson_size must be at least 1, got {lesson_size}")
        if first_lesson_size is not None and first_lesson_size < 1:
            raise ValueError(
                f"first_lesson_size must be at least 1, got {first_lesson_size}"
            )
        self._course = course
        self._today = datetime.now(UTC).date()
        self._student_record = StudentRecord(student_record, today=self._today)
        self._lesson = Lesson(
            lesson if lesson is not None else {}, now=datetime.now(UTC)
        )
        self._lesson_size = lesson_size
        self._first_lesson_size = first_lesson_size

    @cached_property
    def _exercises_by_word_topic(self) -> dict[str, dict[str, list[Exercise]]]:
        result: dict[str, dict[str, list[Exercise]]] = {}
        for exercise in self._course.exercises:
            result.setdefault(exercise.word, {}).setdefault(exercise.topic, []).append(
                exercise
            )
        return result

    @cached_property
    def _exercises_by_content_key(self) -> dict[str, Exercise]:
        return {exercise.content_key: exercise for exercise in self._course.exercises}

    @cached_property
    def _course_pairs(self) -> set[tuple[str, str]]:
        return {
            (word, topic)
            for word, topics in self._exercises_by_word_topic.items()
            for topic in topics
        }

    @cached_property
    def _course_topics(self) -> set[str]:
        return {topic for _word, topic in self._course_pairs}

    def _get_words_introduced_today(self) -> set[str]:
        course_words = {word for word, _ in self._course_pairs}
        return self._student_record.get_words_introduced_today() & course_words

    def _get_new_word_budget(self) -> int:
        return max(self.NEW_WORDS_PER_DAY - len(self._get_words_introduced_today()), 0)

    def _may_extend_new_word_limit(self, new_words_in_lesson: int) -> bool:
        # A grant counts the words of every topic group, so another
        # selection in /topics doesn't open more words
        started_in_all_groups = (
            len(self._student_record.get_words_introduced_today()) + new_words_in_lesson
        )
        if started_in_all_groups < self._student_record.get_new_words_granted_until():
            return True
        answered_today, _correct = self._student_record.get_answer_stats_today()
        started = len(self._get_words_introduced_today()) + new_words_in_lesson
        return (
            answered_today < self.DAILY_ANSWERS_TARGET
            and started < self.EXTENDED_NEW_WORDS_PER_DAY_MAX
        )

    def has_new_words_over_limit(self) -> bool:
        if self._get_new_word_budget() > 0 or self._may_extend_new_word_limit(0):
            return False
        return bool(
            self._get_available_not_scheduled_pairs()
            or self._get_due_pairs(is_introduced=False)
        )

    def grant_new_word_budget(self) -> None:
        if not self.has_new_words_over_limit():
            # Likely a stale "One more lesson" tap after the cap already reset
            # or after the last new word, so a grant would give nothing
            return
        started = len(self._student_record.get_words_introduced_today())
        granted_until = self._student_record.get_new_words_granted_until()
        self._student_record.set_new_words_granted_until(
            max(granted_until, started) + self.NEW_WORD_BUDGET_GRANT
        )

    def _get_due_pairs(self, is_introduced: bool | None = None) -> set[tuple[str, str]]:
        return {
            pair
            for pair in self._student_record.iter_scheduled_pairs(
                only_due_today=True,
                is_introduced=is_introduced,
            )
            if pair in self._course_pairs
        }

    def _get_available_not_scheduled_pairs(self) -> set[tuple[str, str]]:
        scheduled_pairs = set(self._student_record.iter_scheduled_pairs())
        not_scheduled_pairs = self._course_pairs - scheduled_pairs
        return {
            (word, topic)
            for word, topic in not_scheduled_pairs
            if topic not in self._course.gated_topics
        }

    def _get_last_answered_at(self) -> datetime | None:
        if (last_exercise := self._student_record.get_last_exercise()) is None:
            return None
        return datetime.fromisoformat(last_exercise["answered_at"])

    def _get_last_practiced_at(self) -> datetime | None:
        # A finished lesson is practice for the streak (see ADR 0027). A
        # record from before lessons has no last_lesson_finished_at. Until
        # then every answer finished a lesson of one exercise, so its last
        # answer is the same time
        last_lesson_finished_at = self._student_record.last_lesson_finished_at
        if last_lesson_finished_at is not None:
            return last_lesson_finished_at
        return self._get_last_answered_at()

    def streak(self) -> Streak | None:
        last_practiced_at = self._get_last_practiced_at()
        stored_streak = self._student_record.get_streak()
        if last_practiced_at is None or stored_streak is None:
            return None
        breaks_at = last_practiced_at + self.STREAK_BREAKS_AFTER
        if datetime.now(UTC) > breaks_at:
            return None
        days, _counted_at = stored_streak
        return Streak(
            days=days,
            breaks_at=breaks_at,
            practice_days=self._student_record.get_practice_streak()["days"],
        )

    def _update_streak(
        self, previous_practiced_at: datetime | None, practiced_at: datetime
    ) -> bool:
        # Without the learner's time zone, a day is counted when a lesson is
        # finished at least STREAK_DAY_AFTER after the lesson that counted
        # the previous day. So two sessions a day, such as 8:00 and 20:00,
        # add one day, not two
        stored_streak = self._student_record.get_streak()
        if (
            stored_streak is None
            or previous_practiced_at is None
            or practiced_at - previous_practiced_at > self.STREAK_BREAKS_AFTER
        ):
            if stored_streak is not None:
                emit(StreakBroken(days=stored_streak[0]))
            self._break_practice_streak()
            self._student_record.set_streak(1, practiced_at)
            emit(StreakExtended(days=1))
            return True
        days, counted_at = stored_streak
        if practiced_at - counted_at < self.STREAK_DAY_AFTER:
            return False
        self._close_practice_streak_day()
        self._student_record.set_streak(days + 1, practiced_at)
        emit(StreakExtended(days=days + 1))
        return True

    def _close_practice_streak_day(self) -> None:
        # A day without practice resets the streak with practice, unless the
        # learner had no lesson recall to practice with: none was offered,
        # or its generation failed
        practice = self._student_record.get_practice_streak()
        if (
            practice["lesson_recall_offered"]
            and not practice["practiced"]
            and not practice["lesson_recall_failed"]
        ):
            self._break_practice_streak()
        else:
            self._start_practice_streak_day(practice["days"])

    def _break_practice_streak(self) -> None:
        if (days := self._student_record.get_practice_streak()["days"]) > 0:
            emit(PracticeStreakBroken(days=days))
        self._start_practice_streak_day(0)

    def _start_practice_streak_day(self, days: int) -> None:
        self._student_record.set_practice_streak(
            PracticeStreakEntry(
                days=days,
                practiced=False,
                lesson_recall_offered=False,
                lesson_recall_failed=False,
            )
        )

    def record_lesson_recall_offered(self) -> None:
        # The frontend decides whether a finished lesson gets a lesson
        # recall, and calls this in the same write as check_answer()
        if self.streak() is None:
            return
        practice = self._student_record.get_practice_streak()
        practice["lesson_recall_offered"] = True
        self._student_record.set_practice_streak(practice)

    def record_lesson_recall_answer(self) -> Streak | None:
        # An answered sentence makes the current day of the streak a day
        # with practice, whatever the verdict. After a break it counts for
        # no streak
        if self.streak() is None:
            return None
        practice = self._student_record.get_practice_streak()
        if not practice["practiced"]:
            practice["days"] += 1
            practice["practiced"] = True
            self._student_record.set_practice_streak(practice)
            emit(PracticeStreakExtended(days=practice["days"]))
        return self.streak()

    def record_lesson_recall_failure(self) -> None:
        # A failed generation leaves the learner nothing to practice with,
        # so the current day can't reset the streak with practice
        if self.streak() is None:
            return
        practice = self._student_record.get_practice_streak()
        practice["lesson_recall_failed"] = True
        self._student_record.set_practice_streak(practice)

    def _get_last_pair(self) -> tuple[str, str] | None:
        last_exercise = self._student_record.get_last_exercise()
        if last_exercise is None:
            return None
        word = last_exercise.get("word")
        topic = last_exercise.get("topic")
        if word is None or topic is None:
            return None
        return (word, topic)

    def _get_word_levels(self, pairs: set[tuple[str, str]]) -> dict[str, float]:
        # The lowest pair level of each word. For the new, available pairs,
        # this is the word level of a fresh word
        pair_levels = self._course.pair_levels
        word_levels: dict[str, float] = {}
        for pair in pairs:
            if (level := pair_levels.get(pair)) is None:
                continue
            word = pair[0]
            word_levels[word] = min(word_levels.get(word, level), level)
        return word_levels

    def _get_level_key(self, exercise: Exercise) -> float | None:
        # A frontend answers with its stored copy, which never has the level
        if (
            in_course := self._exercises_by_content_key.get(exercise.content_key)
        ) is None:
            return None
        return in_course.level_key

    def _get_lesson_size(self) -> int:
        if (
            self._first_lesson_size is not None
            and self._student_record.last_lesson_finished_at is None
        ):
            return self._first_lesson_size
        return self._lesson_size

    def _select_lesson_exercises(self) -> list[Exercise]:
        # The single-exercise pick, repeated: each exercise counts as the
        # last answer for the next pick, a pair is taken at most once, and
        # a new word spends the daily budget as soon as it is taken
        due_introduced = self._get_due_pairs(is_introduced=True)
        due_not_introduced = self._get_due_pairs(is_introduced=False)
        not_scheduled = self._get_available_not_scheduled_pairs()
        # Once per lesson. A word taken into the lesson is no longer fresh,
        # so its level isn't needed after that
        word_levels = self._get_word_levels(not_scheduled)
        introduced_words = self._student_record.get_words_already_introduced()
        budget = self._get_new_word_budget()
        new_words_in_lesson = 0
        extended_words = 0
        last_pair = self._get_last_pair()
        last_exercise = self._student_record.get_last_exercise()
        last_question = last_exercise["question"] if last_exercise is not None else None
        selected: list[Exercise] = []
        lesson_size = self._get_lesson_size()
        while len(selected) < lesson_size:
            taken_pairs = {(exercise.word, exercise.topic) for exercise in selected}
            selectable_pairs = SelectablePairs(
                due_introduced=due_introduced - taken_pairs,
                due_not_introduced=due_not_introduced - taken_pairs,
                not_scheduled=not_scheduled - taken_pairs,
            )
            if not selectable_pairs:
                if not selected:
                    emit(NoExerciseAvailable(reason="nothing_available"))
                break
            selected_word = selectable_pairs.select_word(
                introduced_words,
                budget,
                last_pair,
                word_levels,
            )
            # None means that no review or free pair is left, so one more
            # new word can't take their place
            if selected_word is None and self._may_extend_new_word_limit(
                new_words_in_lesson
            ):
                budget += 1
                extended_words += 1
                selected_word = selectable_pairs.select_word(
                    introduced_words,
                    budget,
                    last_pair,
                    word_levels,
                )
            if selected_word is None:
                if not selected:
                    emit(NoExerciseAvailable(reason="daily_cap_reached"))
                break
            if selected_word not in introduced_words:
                introduced_words = introduced_words | {selected_word}
                budget -= 1
                new_words_in_lesson += 1
            selected_topic = selectable_pairs.select_topic(selected_word, last_pair)
            candidates = self._exercises_by_word_topic[selected_word][selected_topic]
            if filtered_exercises := [
                exercise
                for exercise in candidates
                if exercise.question != last_question
            ]:
                candidates = filtered_exercises
            exercise = random.choice(candidates)
            selected.append(exercise)
            last_pair = (selected_word, selected_topic)
            last_question = exercise.question
        if extended_words:
            emit(NewWordLimitExtended(words=extended_words))
        return selected

    def _take_lesson_exercise(self) -> Exercise | None:
        # A key that the course doesn't have is skipped: the exercise was
        # edited or removed, or its topic is no longer selected
        self._lesson.retain_exercise_keys(self._exercises_by_content_key)
        if (exercise_key := self._lesson.take_exercise_key()) is None:
            return None
        return self._exercises_by_content_key[exercise_key]

    def next_exercise(self) -> Exercise | None:
        exercise = self._take_lesson_exercise()
        if exercise is None:
            lesson_exercises = self._select_lesson_exercises()
            if not lesson_exercises:
                return None
            self._lesson.start([exercise.content_key for exercise in lesson_exercises])
            emit(LessonStarted(size=len(lesson_exercises)))
            exercise = self._take_lesson_exercise()
            assert exercise is not None
        introduced_pairs = set(
            self._student_record.iter_scheduled_pairs(is_introduced=True)
        )
        emit(
            ExerciseSelected(
                word=exercise.word,
                topic=exercise.topic,
                question=exercise.question,
                is_new=(exercise.word, exercise.topic) not in introduced_pairs,
                level=exercise.level_key,
            )
        )
        return exercise

    def progress(self, *, selected_groups: Collection[str]) -> Progress:
        answered_today, correct_today = self._student_record.get_answer_stats_today()
        return Progress(
            answered_today=answered_today,
            correct_today=correct_today,
            group_levels=tuple(
                group_level
                for group_id, group in self._course.topic_groups.items()
                if not group.hide_score
                and (group_level := self._get_group_level(group_id, group.topics))
                is not None
                and self._is_group_shown(group_level, group, selected_groups)
            ),
        )

    def _is_group_shown(
        self,
        group_level: GroupLevel,
        group: TopicGroup,
        selected_groups: Collection[str],
    ) -> bool:
        # A learner who never touched an opt_in area doesn't need its scores
        return (
            not self._course.areas[group.area].opt_in
            or group_level.group_id in selected_groups
            or group_level.is_started
        )

    def _get_group_level(
        self, group_id: str, topics: frozenset[Topic]
    ) -> GroupLevel | None:
        difficulties: list[float] = []
        results: list[tuple[float, bool]] = []
        confirmed: list[float] = []
        is_started = False
        for word, word_topics in self._exercises_by_word_topic.items():
            for topic in word_topics:
                if topic not in topics:
                    continue
                is_started = is_started or self._student_record.is_introduced(
                    word, topic
                )
                if (level_key := self._course.pair_levels.get((word, topic))) is None:
                    continue
                difficulties.append(level_key)
                if (is_known := self._is_pair_known(word, topic)) is not None:
                    results.append((level_key, is_known))
                if is_known and self._is_pair_confirmed(word, topic):
                    confirmed.append(level_key)
        if not difficulties:
            return None
        # A small group needs half of its pairs, or it would never have a level
        min_pairs = min(self.GROUP_LEVEL_MIN_PAIRS, max(len(difficulties) // 2, 1))
        if len(results) < min_pairs:
            return GroupLevel(group_id=group_id, is_started=is_started, level=None)
        # A level spans half a level on each side of its key, so a group of
        # one level still has a range
        lowest, highest = min(difficulties) - 0.5, max(difficulties) + 0.5
        # Right answers on easy pairs say nothing about the hard ones
        highest_confirmed = max(confirmed, default=min(difficulties))
        ability = estimate_ability(results, lowest, highest_confirmed + 0.5)
        return GroupLevel(
            group_id=group_id,
            is_started=True,
            level=(ability - lowest) / (highest - lowest),
        )

    def _is_pair_confirmed(self, word: str, topic: str) -> bool:
        # A right first answer can be a guess. A drill halves the interval, so
        # the history can confirm a pair that the interval doesn't
        repetition_interval = self._student_record.get_repetition_interval(word, topic)
        if (
            repetition_interval is not None
            and repetition_interval >= self.CONFIRMED_PAIR_MIN_INTERVAL
        ):
            return True
        recent_answers = self._student_record.get_recent_answers(word, topic)
        first_answers: dict[date, bool] = {}
        for answer in recent_answers:
            first_answers.setdefault(answer.day, answer.is_correct)
        # A full history may have lost the first answer of its oldest day
        if len(recent_answers) == StudentRecord.RECENT_ANSWERS_KEPT:
            first_answers.pop(recent_answers[0].day)
        return sum(first_answers.values()) >= self.CONFIRMED_PAIR_MIN_RIGHT_DAYS

    def _is_pair_known(self, word: str, topic: str) -> bool | None:
        if recent_answers := self._student_record.get_recent_answers(word, topic):
            last_day = recent_answers[-1].day
            # A right retry after a mistake comes from short-term memory, and a
            # mistake after a right answer shows the pair isn't known yet
            last_day_answers = [
                answer.is_correct for answer in recent_answers if answer.day == last_day
            ]
            # The first answer of such a day may be out of the history, but so
            # many answers in a day come only with mistakes
            if len(last_day_answers) == StudentRecord.RECENT_ANSWERS_KEPT:
                return False
            return all(last_day_answers)
        # Without a history, only an interval of 2 or more tells: it follows a
        # day without mistakes. A first answer sets 0 even when it's right
        repetition_interval = self._student_record.get_repetition_interval(word, topic)
        if repetition_interval is not None and repetition_interval >= 2:
            return True
        return None

    def _calc_next_repetition_interval(
        self,
        *,
        prev_repetition_interval: int | None,
        is_answer_correct: bool,
    ) -> int:
        if not is_answer_correct or prev_repetition_interval is None:
            return 0
        return min(
            max(prev_repetition_interval * 2, 1),
            self.MAX_REPETITION_INTERVAL_DAYS,
        )

    def _schedule_linked_pair(self, word: str, topic: str) -> bool:
        if topic not in self._exercises_by_word_topic.get(word, {}):
            return False
        if self._student_record.get_repetition_interval(word, topic) is not None:
            return False
        self._student_record.schedule_pair(
            word,
            topic,
            repetition_interval=0,
            due_interval=self.LINKED_PAIR_DUE_AFTER_DAYS,
        )
        return True

    def _emit_topic_unlocked(self, source_topic: str, dependent_topic: str) -> None:
        via: Literal["chain", "gate"] = (
            "gate" if dependent_topic in self._course.gated_topics else "chain"
        )
        emit(
            TopicUnlocked(
                source_topic=source_topic,
                dependent_topic=dependent_topic,
                via=via,
            )
        )

    def _schedule_linked_topics(self, exercise: Exercise) -> None:
        self._schedule_word_linked_topics(exercise.word, exercise.topic)
        for dependent_topic in self._course.answer_chained_topics.get(
            exercise.topic,
            [],
        ):
            if self._schedule_linked_pair(exercise.primary_answer, dependent_topic):
                self._emit_topic_unlocked(exercise.topic, dependent_topic)

    def _schedule_word_linked_topics(self, word: str, topic: str) -> None:
        for dependent_topic in self._course.word_chained_topics.get(topic, []):
            if self._schedule_linked_pair(word, dependent_topic):
                self._emit_topic_unlocked(topic, dependent_topic)

    def check_answer(
        self,
        exercise: Exercise,
        answer: str,
    ) -> Mark:
        is_correct = _is_answer_correct(exercise, answer)
        if not exercise.recalls:
            recall_mode = RecallMode.none
        elif is_correct or not self._student_record.is_introduced(
            exercise.word, exercise.topic
        ):
            # A mistake in the first answer to a pair is a first meeting,
            # not forgetting, so the recall is up to the learner (ADR 0034)
            recall_mode = RecallMode.optional
        else:
            recall_mode = RecallMode.required
        # Read before record_mark() replaces last_exercise's answered_at,
        # which a record from before lessons falls back to
        previous_practiced_at = self._get_last_practiced_at()
        answered_at = datetime.now(UTC)
        is_new, prev_repetition_interval = self._student_record.record_mark(
            exercise.question,
            exercise.word,
            exercise.topic,
            is_answer_correct=is_correct,
            is_recall_optional=recall_mode == RecallMode.optional,
            answered_at=answered_at,
        )
        next_repetition_interval = self._calc_next_repetition_interval(
            prev_repetition_interval=prev_repetition_interval,
            is_answer_correct=is_correct,
        )
        self._student_record.schedule_pair(
            exercise.word,
            exercise.topic,
            repetition_interval=next_repetition_interval,
            # A same-day "learning step" before real spacing kicks in —
            # otherwise a correct first answer would leave nothing to
            # review again that same day (the first-day content shortage
            # new learners used to hit). A correct answer on an
            # already-started pair spaces out by schedule_pair()'s own
            # repetition_interval default instead.
            due_interval=0 if (is_new or not is_correct) else None,
        )
        emit(
            ExerciseAnswered(
                word=exercise.word,
                topic=exercise.topic,
                is_correct=is_correct,
                is_new=is_new,
                recall_mode=recall_mode,
                prev_repetition_interval=prev_repetition_interval,
                next_repetition_interval=next_repetition_interval,
                level=self._get_level_key(exercise),
            )
        )
        self._schedule_linked_topics(exercise)
        self._lesson.record_answer(is_correct=is_correct, is_new=is_new)
        if not self._lesson.finish():
            return Mark(is_correct=is_correct, is_new=is_new, recall=recall_mode)
        emit(
            LessonFinished(
                size=self._lesson.size,
                correct=self._lesson.correct,
                new=self._lesson.new,
            )
        )
        self._student_record.last_lesson_finished_at = answered_at
        extends_streak = self._update_streak(previous_practiced_at, answered_at)
        return Mark(
            is_correct=is_correct,
            is_new=is_new,
            recall=recall_mode,
            finished_lesson=FinishedLesson(
                size=self._lesson.size,
                correct=self._lesson.correct,
                extends_streak=extends_streak,
                given_exercise_keys=tuple(self._lesson.given_exercise_keys),
                wrong_exercise_keys=tuple(self._lesson.wrong_exercise_keys),
                first_answer_exercise_keys=tuple(
                    self._lesson.first_answer_exercise_keys
                ),
            ),
        )

    def lesson_progress(self) -> LessonProgress | None:
        # Where the exercise that next_exercise() gave last is in its lesson
        if not self._lesson.is_current() or self._lesson.size == 0:
            return None
        return LessonProgress(position=self._lesson.given, size=self._lesson.size)

    def check_recall(self, exercise: Exercise, recall: Recall, text: str) -> bool:
        def normalize(s: str) -> str:
            # A recall tests a form or the word order, never commas (#355). A
            # comma becomes a space, so "hätte,könnte" still has two words
            return " ".join(s.casefold().replace(",", " ").strip(".!? ").split())

        normalized = normalize(text)
        is_correct = any(normalize(a) == normalized for a in recall.answer)
        last_exercise = self._get_last_exercise_of(exercise)
        if last_exercise is not None and "recall_attempt" in last_exercise:
            recall_mode = _get_recall_mode(last_exercise)
            attempt = last_exercise["recall_attempt"]
        else:
            recall_mode, attempt = None, None
        emit(
            RecallAnswered(
                word=exercise.word,
                topic=exercise.topic,
                question=recall.question,
                is_correct=is_correct,
                recall_mode=recall_mode,
                attempt=attempt,
            )
        )
        return is_correct

    def record_lesson_recall_mistakes(self, mistakes: Iterable[Pair]) -> None:
        # A mistake introduces a new pair as a wrong first answer does. It
        # doesn't change a pair that the learner has answered (ADR 0035)
        introduced_count = 0
        for mistake in mistakes:
            in_course = (mistake.word, mistake.topic) in self._course_pairs
            introduced = self._student_record.is_introduced(mistake.word, mistake.topic)
            introduces = (
                in_course
                and not introduced
                and introduced_count < self.LESSON_RECALL_PAIRS_TO_INTRODUCE
            )
            emit(
                LessonRecallMistake(
                    in_course=in_course,
                    introduced=introduced,
                    introduces=introduces,
                    word=mistake.word
                    if mistake.word in self._exercises_by_word_topic
                    else None,
                    topic=mistake.topic
                    if mistake.topic in self._course_topics
                    else None,
                )
            )
            if introduces:
                self._introduce_pair(mistake.word, mistake.topic)
                introduced_count += 1

    def _introduce_pair(self, word: str, topic: str) -> None:
        self._student_record.introduce_pair(word, topic)
        self._student_record.schedule_pair(
            word, topic, repetition_interval=0, due_interval=0
        )
        # Not the links by answer: the learner answered no exercise, and the
        # exercises of a pair can have different answers
        self._schedule_word_linked_topics(word, topic)

    def request_recall(self, exercise: Exercise) -> Recall:
        last_exercise = self._get_last_exercise_of(exercise)
        if last_exercise is None:
            # The recall state belongs to another answer, so the learner gets a
            # recall, but the schedule and last_exercise stay as they are
            recall = random.choice(exercise.recalls)
            emit(
                RecallRequested(
                    word=exercise.word,
                    topic=exercise.topic,
                    question=recall.question,
                    recall_mode=None,
                    attempt=None,
                )
            )
            return recall
        if (
            last_exercise["is_recall_optional"]
            # After a wrong answer the interval is already 0, and halving
            # would make it 1, so the pair wouldn't come back today
            and last_exercise.get("is_answer_correct", True)
            and "recall_question" not in last_exercise
        ):
            repetition_interval = self._student_record.get_repetition_interval(
                exercise.word,
                exercise.topic,
            )
            self._student_record.schedule_pair(
                exercise.word,
                exercise.topic,
                repetition_interval=max((repetition_interval or 0) // 2, 1),
            )
        candidates = exercise.recalls
        if "recall_question" in last_exercise and (
            filtered_recalls := [
                recall
                for recall in candidates
                if recall.question != last_exercise["recall_question"]
            ]
        ):
            candidates = filtered_recalls
        recall = random.choice(candidates)
        last_exercise["recall_question"] = recall.question
        last_exercise["recall_attempt"] = last_exercise.get("recall_attempt", 0) + 1
        emit(
            RecallRequested(
                word=exercise.word,
                topic=exercise.topic,
                question=recall.question,
                recall_mode=_get_recall_mode(last_exercise),
                attempt=last_exercise["recall_attempt"],
            )
        )
        return recall

    def _get_last_exercise_of(self, exercise: Exercise) -> LastExercise | None:
        # The bot and the web app share last_exercise, so the other frontend
        # can replace it with an answer to another exercise after this one.
        # A question alone repeats across topics
        last_exercise = self._student_record.get_last_exercise()
        if last_exercise is None or (
            last_exercise["question"],
            last_exercise.get("word"),
            last_exercise.get("topic"),
        ) != (exercise.question, exercise.word, exercise.topic):
            return None
        return last_exercise

    def get_hint(self, exercise: Exercise) -> str | None:
        if not exercise.grammar_classes:
            return None
        classes = set(exercise.grammar_classes)
        candidate_words = {
            other.word
            for other in self._course.exercises
            if other.topic == exercise.topic
            and other.word != exercise.word
            and other.grammar_classes
            and classes & set(other.grammar_classes)
        }
        scored = [
            (word, interval)
            for word in candidate_words
            if (
                interval := self._student_record.get_repetition_interval(
                    word, exercise.topic
                )
            )
            is not None
            and interval > 1
        ]
        if not scored:
            return None
        best_interval = max(interval for _, interval in scored)
        return random.choice(
            [word for word, interval in scored if interval == best_interval]
        )

    def due_reminder(
        self, remind_after: timedelta = REMIND_AFTER
    ) -> ReminderKind | None:
        if not self._get_due_pairs() and not self._get_available_not_scheduled_pairs():
            return None
        if (last_answered_at := self._get_last_answered_at()) is None:
            return None
        now = datetime.now(UTC)
        last_reminded_at = self._student_record.last_reminded_at
        snoozed_until = self._get_pending_snooze_end()
        if snoozed_until is not None:
            # During an active snooze no other reminder comes, so a streak
            # reminder doesn't come shortly before the snoozed one
            return ReminderKind.snoozed if snoozed_until <= now else None
        # Before the usual rule, or a held-back usual reminder takes its place
        if self._is_comeback_due(now, last_answered_at):
            return ReminderKind.comeback
        if (
            last_reminded_at is None or last_reminded_at < last_answered_at
        ) and now - last_answered_at >= remind_after:
            return ReminderKind.usual
        # The streak reminder counts from the last finished lesson, as
        # breaks_at does, and the usual reminder from the last answer. So an
        # answer in an unfinished lesson doesn't put the streak reminder off
        streak = self.streak()
        last_practiced_at = self._get_last_practiced_at()
        if streak is None or last_practiced_at is None:
            return None
        streak_reminder_at = last_practiced_at + self.STREAK_REMIND_AFTER
        if (
            streak.days >= self.STREAK_REMIND_MIN_DAYS
            and streak_reminder_at
            <= now
            < streak_reminder_at + self.STREAK_REMIND_WINDOW
            and (
                last_reminded_at is None
                or last_reminded_at
                <= streak_reminder_at - self.MIN_GAP_BETWEEN_REMINDERS
            )
        ):
            return ReminderKind.streak
        return None

    def _is_comeback_due(self, now: datetime, last_answered_at: datetime) -> bool:
        silence = now - last_answered_at
        comeback_mark = last_answered_at + self.COMEBACK_REMIND_AFTER
        last_reminded_at = self._student_record.last_reminded_at
        is_comeback_hour = silence % timedelta(days=1) < self.COMEBACK_HOUR_WINDOW
        reminded_well_before_mark = (
            last_reminded_at is None
            or last_reminded_at <= comeback_mark - self.MIN_GAP_BETWEEN_REMINDERS
        )
        return (
            self.COMEBACK_REMIND_AFTER <= silence < self.COMEBACK_REMIND_UNTIL
            and is_comeback_hour
            and reminded_well_before_mark
        )

    def _get_pending_snooze_end(self) -> datetime | None:
        # The end of a snooze whose reminder wasn't sent yet and that no
        # answer cancelled. The send and an answer both end it, so nothing
        # clears snoozed_until
        snoozed_until = self._student_record.snoozed_until
        if snoozed_until is None or not self._has_unanswered_reminder():
            return None
        last_reminded_at = self._student_record.last_reminded_at
        assert last_reminded_at is not None
        return snoozed_until if snoozed_until > last_reminded_at else None

    def _has_unanswered_reminder(self) -> bool:
        # A reminder came, and no answer after it
        last_reminded_at = self._student_record.last_reminded_at
        last_answered_at = self._get_last_answered_at()
        return last_reminded_at is not None and (
            last_answered_at is None or last_answered_at < last_reminded_at
        )

    def snooze(self, interval: timedelta) -> SnoozeResult:
        if not self._has_unanswered_reminder():
            return SnoozeResult.not_started
        last_reminded_at = self._student_record.last_reminded_at
        assert last_reminded_at is not None
        snoozed_until = self._student_record.snoozed_until
        if snoozed_until is not None and snoozed_until > last_reminded_at:
            return SnoozeResult.already_started
        self._student_record.snoozed_until = datetime.now(UTC) + interval
        return SnoozeResult.started

    def can_snooze(self, margin: timedelta) -> bool:
        # A snoozed reminder after the end of the streak would come too late
        streak = self.streak()
        return streak is None or streak.breaks_at - datetime.now(UTC) >= margin

    def record_reminder_sent(self) -> None:
        self._student_record.last_reminded_at = datetime.now(UTC)
