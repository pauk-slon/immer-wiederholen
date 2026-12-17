# 0037. A second streak counts the days with a lesson recall

**Status:** Accepted, 2026-12-17 ([#478](https://github.com/pauk-slon/immer-wiederholen/pull/478)). The feature is discussed in [#477](https://github.com/pauk-slon/immer-wiederholen/issues/477). Adds to [ADR 0027](0027-streaks-count-finished-lessons.md) and doesn't replace it.

## Context

The streak counts the days with a finished lesson (see [ADR 0027](0027-streaks-count-finished-lessons.md)). A lesson recall after a lesson practices the words of the lesson in translation (see [ADR 0031](0031-model-writes-and-checks-a-lesson-recall.md)), but the streak doesn't show it. A learner who does the lesson recalls gets no goal of their own.

Not every day can have a lesson recall. A lesson of fewer than 3 exercises gets none, and neither does a lesson after the [daily limit](0033-lesson-recall-for-every-chat-with-a-daily-limit.md). The daily limit counts the last 24 hours, and a day of the streak can start 18 hours after the previous one. So a learner who used up the limit can get a new day of the streak without a lesson recall. The generation of a lesson recall can also fail.

## Decision

A second number, the streak with practice, counts how many of the last days of the streak, in a row, had practice. A day of the streak is the time from the lesson that added it (`counted_at`) to the lesson that adds the next day.

- **A day with practice.** The learner answered at least one sentence of a lesson recall in the day. The verdict doesn't matter, and an answer whose check failed because of a model error counts too. An answer that the learner left during the check doesn't count.
- **A day without possible practice.** No lesson of the day was offered a lesson recall, or the generation of a lesson recall failed in it.
- **The streak with practice grows at the first answered sentence of a day,** so the summary of the lesson recall shows the new number.
- **A day closes when the next day of the streak starts.** A closed day resets the streak with practice to 0 if a lesson of the day was offered a lesson recall, the learner answered no sentence and no generation failed. The current day doesn't reset it, because it can still get practice.
- **It breaks with the streak.** A new streak starts with 0. An answer after the streak broke doesn't count. The streak with practice has no timer of its own.

The student record keeps the number and three marks of the current day under `practice_streak`, next to `streak`. `Tutor` clears the marks when it adds a day. The bot tells `Tutor` with `record_lesson_recall_offered()` that a finished lesson gets a lesson recall, in the same write as the answer, because the bot decides this from the lesson size and the daily limit. `streak()` returns both numbers, so a number from a broken streak never shows. The bot shows the streak with practice only when it is 1 or more days. A streak with practice of 0 would read as a reproach, also above the "Practice" button of a new streak.

## Alternatives considered

- **Count calendar days or 24 hours for practice.** Not chosen, because the bot doesn't know the learner's time zone, and a second timer next to the streak would confuse the learner.
- **Count only a finished lesson recall.** Not chosen, because a learner who answers one sentence and then must stop has practiced. "Skip" needs no model call, so a finished lesson recall proves no more than one answer.
- **Reset on every day without practice.** Not chosen, because the learner can't change the daily limit, a small lesson or a model error. Such a day would cost them the streak with practice.
- **Mark the answer before the model call.** Not chosen, because each answer would add a write of the student record, and the write could race with other handlers ([#249](https://github.com/pauk-slon/immer-wiederholen/issues/249)).

## Consequences

- A record without `practice_streak` has a streak with practice of 0 and no marks, so no migration is needed.
- The first answered sentence of a lesson recall and a failed generation open `check_out()`, in addition to the mistakes of a check.
- A day can have a lesson recall that the learner left and a smaller lesson without one. This day resets the streak with practice, because the learner had a lesson recall.
- `/reset` keeps the streak with practice, as it keeps the streak.
- `Tutor` reports `PracticeStreakExtended` and `PracticeStreakBroken`.
