# 0035. A mistake in a lesson recall introduces a new pair

**Status:** Accepted, 2026-11-30 ([#411](https://github.com/pauk-slon/immer-wiederholen/issues/411)).

## Context

The check of a lesson recall translation lists mistakes as pairs of a word and a topic (see [AI-generated content](../authoring.md#lesson-recalls)). Since [#412](https://github.com/pauk-slon/immer-wiederholen/pull/412), the bot only records them in traces. [ADR 0031](0031-model-writes-and-checks-a-lesson-recall.md) postponed schedule changes from a lesson recall until a separate ADR.

A free translation shows mistakes that the exercises can't show. For example, the exercises of `verb_preposition_case` keep the gender in their options, but in a translation the learner chooses the article. The course's guide now lists only mistakes in the gender and in the plural of a noun.

Such a mistake is often in a pair that the learner hasn't answered yet. The course reaches the pair weeks later, or never, because the daily limit takes the words in the order of the course. In the traces of the first weeks, 10 of the 15 listed mistakes had an exercise in the course, and 4 of these 10 were in pairs that the learner hadn't answered.

A pair that the learner has answered is already in the schedule. A wrong answer in an exercise resets its interval, but a model's mistake shouldn't do this. The verdict of the model can be wrong, and a learner can write a prompt injection into a translation.

## Decision

`Tutor.record_lesson_recall_mistakes()` introduces each listed pair that the course has an exercise for and that has no `introduced_at`. It does what a wrong first answer does to the schedule. It sets `introduced_at` to today, the interval to 0 and the due date to today, and it schedules the linked topics. It doesn't change `last_exercise`, the answers of the day, the lesson or the streak, because the learner didn't answer an exercise.

A mistake in a pair with `introduced_at` changes nothing.

One check introduces at most 3 pairs (`LESSON_RECALL_PAIRS_TO_INTRODUCE`).

## Alternatives considered

- **Treat every mistake as a wrong answer.** Not chosen. A wrong verdict would reset the interval of a pair that the learner knows well, for example from 32 days to 0.
- **Make an answered pair due today, without a change of its interval.** This was the first proposal in [#411](https://github.com/pauk-slon/immer-wiederholen/issues/411). Not chosen. A correct answer before the due date doubles the interval, so the mistake could make the next repetition later. A fix needs a mark on the schedule entry.
- **A topic setting for pairs that only a mistake introduces.** Not chosen for now. It needs a new field in `topics.yaml` and a rule for the selection. The decision here works without it.

## Consequences

- The course order doesn't hold for a pair from a mistake. This is acceptable, because the learner wrote the word in their own translation.
- A pair from a mistake makes its word new today, so it counts in the daily limit on new words. The day can then have fewer new words from the course.
- A prompt injection can introduce at most 3 pairs of the course for each translation, only in the learner's own schedule.
- The lesson recall handler now changes the student record. It still opens `check_out()` only for a check with mistakes and a result that the learner sees.
- `LessonRecallMistake` reports `introduces`, so the traces show how many pairs the mistakes introduce.
