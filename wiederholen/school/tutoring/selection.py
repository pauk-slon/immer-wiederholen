import heapq
import random
from collections import Counter
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass


def _level_weight(level: float, base: float) -> float:
    # The lowest level is the base with the weight 1, and the weight halves
    # with each half level above it
    return 2 ** (-2 * (level - base))


def _sample_by_level(
    words: list[str], count: int, word_levels: Mapping[str, float]
) -> list[str]:
    # A weighted sample without replacement by the method of Efraimidis and
    # Spirakis. Each word gets the key random() ** (1 / weight), and the largest keys win.
    # A word without a level has the weight 1
    base = min(word_levels[word] for word in words if word in word_levels)

    def key(word: str) -> float:
        weight = _level_weight(word_levels.get(word, base), base)
        return random.random() ** (1 / weight)

    return heapq.nlargest(count, words, key=key)


def _exclude(candidates: set[str], excluded: AbstractSet[str]) -> set[str]:
    remaining = {word for word in candidates if word not in excluded}
    return remaining or candidates


@dataclass(frozen=True)
class SelectablePairs:
    # Today's three-way partition for next_exercise()'s word/topic pick —
    # split first by whether a pair is due today, then, for due pairs, by
    # introduced status. not_scheduled pairs are always not introduced too
    # (there's no way to be introduced without a schedule entry), so there's
    # no fourth "not scheduled and introduced" cell.
    due_introduced: set[tuple[str, str]]
    due_not_introduced: set[tuple[str, str]]
    not_scheduled: set[tuple[str, str]]

    @property
    def all_pairs(self) -> set[tuple[str, str]]:
        return self.due_introduced | self.due_not_introduced | self.not_scheduled

    @property
    def not_introduced(self) -> set[tuple[str, str]]:
        return self.due_not_introduced | self.not_scheduled

    def __bool__(self) -> bool:
        return bool(self.all_pairs)

    def _get_word_tiers(
        self,
        introduced_words: set[str],
    ) -> tuple[set[str], set[str], set[str]]:
        # Three tiers, by how "free" a word is to select without spending the
        # daily new-word budget:
        # - free: introduced via some topic already (StudentRecord.get_words_already_introduced()
        #   — a single scan of the record, not a per-word lookup) — regardless of
        #   whether that's the topic that's due/available today.
        # - queued: never introduced, but has a due schedule entry from a
        #   chain/gate. A link schedules its entry for the next day (see
        #   _schedule_linked_pair()), so the word is queued only from then on.
        # - fresh: neither introduced nor queued.
        today_relevant_words = {word for word, _ in self.all_pairs}
        free_words = today_relevant_words & introduced_words
        remaining_words = today_relevant_words - free_words
        queued_words = {word for word, _ in self.due_not_introduced} - introduced_words
        fresh_words = remaining_words - queued_words
        return free_words, queued_words, fresh_words

    def select_word(
        self,
        introduced_words: set[str],
        budget: int,
        last_pair: tuple[str, str] | None,
        word_levels: Mapping[str, float],
        lesson_words: AbstractSet[str] = frozenset(),
    ) -> str | None:
        # word_levels has the word level of each fresh word, which is the
        # lowest level among its new, available pairs. Without a level for
        # any fresh word, the sample is equal, as for a course without levels
        free_words, queued_words, fresh_words = self._get_word_tiers(introduced_words)
        queued_list = list(queued_words)
        taken_queued = (
            queued_list
            if len(queued_list) <= budget
            else random.sample(queued_list, budget)
        )
        remaining_budget = max(budget - len(taken_queued), 0)
        fresh_list = list(fresh_words)
        if len(fresh_list) <= remaining_budget:
            taken_fresh = fresh_list
        elif any(word in word_levels for word in fresh_list):
            taken_fresh = _sample_by_level(fresh_list, remaining_budget, word_levels)
        else:
            taken_fresh = random.sample(fresh_list, remaining_budget)
        candidates = free_words | set(taken_queued) | set(taken_fresh)
        if last_pair is not None:
            last_word, _ = last_pair
            candidates = _exclude(candidates, {last_word})
        candidates = _exclude(candidates, lesson_words)
        if not candidates:
            return None
        due_pairs_by_word = Counter(
            word for word, _ in self.due_introduced | self.due_not_introduced
        )
        words = sorted(candidates)
        weights = [max(due_pairs_by_word[word], 1) for word in words]
        return random.choices(words, weights)[0]

    def select_topic(
        self,
        word: str,
        last_pair: tuple[str, str] | None,
        pair_levels: Mapping[tuple[str, str], float],
    ) -> str:
        # Sorted, so the same seed gives the same choice in every process
        due_topics = sorted(topic for w, topic in self.due_introduced if w == word)
        candidate_topics = due_topics or sorted(
            topic for w, topic in self.not_introduced if w == word
        )
        if last_pair is not None and last_pair[0] == word:
            without_last_topic = [t for t in candidate_topics if t != last_pair[1]]
            if without_last_topic:
                candidate_topics = without_last_topic
        # A topic that a link queued keeps the weight 1 whatever its level,
        # as a queued word does, so the link still brings it
        unscheduled_levels = {
            topic: pair_levels[(word, topic)]
            for topic in candidate_topics
            if (word, topic) in self.not_scheduled and (word, topic) in pair_levels
        }
        if due_topics or not unscheduled_levels:
            return random.choice(candidate_topics)
        base = min(unscheduled_levels.values())
        weights = [
            _level_weight(unscheduled_levels.get(topic, base), base)
            for topic in candidate_topics
        ]
        return random.choices(candidate_topics, weights)[0]
