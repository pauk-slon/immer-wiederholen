# Repetition schedule

This page describes how `wiederholen.school.tutoring` decides what a learner practices and when. It covers the schedule, the growth of intervals, the choice of the next exercise, lessons, the daily limit on new words, the scheduling of linked topics, the numbers of `/progress` and the streak. [Course format](course-format.md#linking-topics) describes how to declare links in `topics.yaml`.

The repetition engine consists of three classes in [`tutoring/`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/school/tutoring):

- **`Tutor`** (`session.py`) makes the decisions with `next_exercise()`, `check_answer()`, `request_recall()`, `check_recall()`, `due_reminder()`, `snooze()`, `can_snooze()`, `progress()`, `streak()` and `get_hint()`. The frontend creates it for each request as `Tutor(course, student_record, lesson=lesson)`. More methods record what happens around a lesson recall. `record_lesson_recall_mistakes()` introduces the new pairs of its mistakes (see [Mistakes in a lesson recall](#mistakes-in-a-lesson-recall)). `record_lesson_recall_offered()`, `record_lesson_recall_answer()` and `record_lesson_recall_failure()` mark an offered lesson recall, an answered sentence and a failed generation for the [streak with practice](#streak-with-practice).
- **`StudentRecord`** (`student_record.py`) reads and writes the learner's record. The record is a plain dict that the frontend loaded from storage (see [Storage and identity](storage.md#student-records)). `StudentRecord` knows nothing about the course.
- **`Lesson`** (`lesson.py`) reads and writes the learner's current lesson. The lesson is also a plain dict, but it is the frontend's conversation state, not part of the record (see [Lessons](#lessons)).

`SelectablePairs` (`selection.py`) chooses the word and the topic for `next_exercise()`. [Conventions](#conventions) lists the rules for changes to these classes.

## The schedule

**Days are UTC days.** "Today", "due today", the daily limit and `/progress` all change at midnight UTC. For a learner in UTC+9, this is 9 in the morning.

The schedule is per **pair** of word and topic. For example, `singen` in `partizip_ii` and `singen` in `partizip_ii_meaning` have separate schedules. Several exercises of one pair share the entry of the pair.

```json
{
  "word_schedule": {
    "singen": {
      "partizip_ii": {"repetition_interval": 4, "due_date": "2026-10-28", "introduced_at": "2026-10-20", "recent_answers": [["2026-10-20", true], ["2026-10-20", true], ["2026-10-21", true], ["2026-10-24", true]]}
    }
  }
}
```

| Field | Meaning |
|---|---|
| `repetition_interval` | the number of days until the pair is due again after a correct answer. It grows with each correct answer |
| `due_date` | the day when the pair is due next |
| `introduced_at` | the day of the first answer to the pair. The field is absent until then. It is set once and never changes |
| `recent_answers` | the last 8 answers to the exercises of the pair (`RECENT_ANSWERS_KEPT`), the oldest first. Each answer is the UTC day and whether it was right |

A pair can have an entry without `introduced_at`. This happens when a link schedules a topic for a word before the learner has seen it (see [Linked topics](#linked-topics)).

A wrong answer resets the interval to 0, so the interval shows only the answers since the last mistake. `recent_answers`, the history of the pair, keeps each answer with its day. `/progress` takes the first answer of the last day of a pair from it (see [Progress](#progress)). The history keeps only the last answers, because the record is read and written whole on every request, and a full history would grow without limit. The days are enough, because the schedule counts in days. Only `check_answer()` adds to the history. An answer to a [recall](#recalls) or a mistake in a [lesson recall](#mistakes-in-a-lesson-recall) doesn't, because these are different tasks. An entry that a link created, or an entry from before the history, has no history. `/reset` deletes the history with the schedule.

`StudentRecord` doesn't validate `recent_answers` with the rest of the entry. It reads only the well-formed answers, so a malformed history never makes the schedule of the pair invalid. The next answer also removes the `answers` and `mistakes` counters that an earlier release kept.

The record also has these keys:

| Key | Meaning |
|---|---|
| `last_exercise` | the last answered exercise, with its question, word, topic, time, the recall shown for it and the number of recalls. `Tutor` uses it to avoid repeats and to decide on reminders |
| `today_answers` | today's count of answers and correct answers |
| `new_word_budget` | the extra new words that "One more lesson" added today |
| `last_reminded_at` | the time of the last reminder |
| `snoozed_until` | the end of the last snooze of a reminder (see [Snooze](bot.md#snooze)) |
| `last_lesson_finished_at` | the time of the last finished lesson (see [Streak](#streak)) |
| `streak` | the number of days in the current streak and the time of the finished lesson that added the last day (see [Streak](#streak)) |
| `practice_streak` | the number of days in the streak with practice, and whether the current day of the streak has practice, a lesson with an offered lesson recall and a failed generation (see [Streak with practice](#streak-with-practice)) |

`today_answers` and `new_word_budget` store their date, and their count is valid only on that day, so no cleanup is needed the next morning.

## Intervals

After each answer to a main exercise, `check_answer()` sets the new interval of the pair:

- **Correct answer.** The interval doubles, with a minimum of 1 and a maximum of 60 days (`MAX_REPETITION_INTERVAL_DAYS`).
- **Wrong answer.** The interval goes back to 0.
- **First answer, right or wrong.** The interval is 0.

A pair with only correct answers goes `0 → 1 → 2 → 4 → 8 → …`. A wrong answer at any point starts the pair again from 0.

The pair is due again on these days:

- **After a first answer or a wrong answer.** The pair is due today. Otherwise a new learner, or a learner right after `/reset`, would have no material left partway through the first day, because every correct first answer would move its pair to tomorrow.
- **After other answers.** The pair is due in `repetition_interval` days.

Lateness doesn't matter. If the learner answers a pair correctly days after it was due, the interval doubles from its recorded value, as if the answer was on time.

The first answer sets 0, not 1, so the next correct answer is the one that reaches 1. This way the engine doubles an interval only if the learner was actually tested at it. A start at 1 would move pairs two days ahead after their first day and leave the next day with nothing due.

## Picking the next exercise

`next_exercise()` picks a **word**, then one of its **topics**, then one of the exercises of that pair at random. The word comes first, so a pair with many exercises doesn't appear more often than a pair with one exercise.

### What can be picked

A pair is a candidate in two cases:

- **Due.** The pair has an entry with a `due_date` of today or earlier.
- **New and available.** The pair has no entry yet, and its topic isn't gated (see [Linked topics](#linked-topics)).

The words of the candidates fall into three tiers:

| Tier | Words | New-word limit |
|---|---|---|
| **free** | introduced through any topic | not counted |
| **queued** | not introduced, but with a due entry from a link | counted, taken first |
| **fresh** | neither introduced nor queued | counted, fill the rest |

A word is free after the learner answers any of its topics. For example, if the learner is learning `warten` in one topic, the untouched other topics of `warten` appear without using the new-word limit. The same is true for a topic of such a word that a link unlocked, from the day when it is due.

`SelectablePairs.select_word()` takes as many queued words as today's remaining limit allows. It fills the rest with a random sample of fresh words. Then it picks among the free words and the taken words. The sample of fresh words is limited *before* the pick, so a course with hundreds of untouched words doesn't lower the chance of a few due words.

Each candidate word has a weight, the number of its due pairs. The chance of a word in the pick is in the ratio of its weight ([#543](https://github.com/pauk-slon/immer-wiederholen/issues/543)). A word without due pairs has the weight 1. This is a fresh word, or an introduced word with only new topics left.

- **A word with many due pairs doesn't wait for the end of the day.** With an equal chance, such a word comes as often as a word with one due pair. Its pairs then fill the last lessons of the day, and these lessons hold several pairs of one word.
- **New topics don't add weight.** A new topic of a known word has no due date, and it is better on another day than together with other pairs of the word. With a weight by new topics, new words would also take the first lessons of the day, and the reviews would move to the end of the day.
- **A pair that an answer made due again today counts like any due pair.** So a word with a wrong answer is likely in one of the next lessons.

The sample of fresh words prefers easy words, so new material comes in about the order of a textbook ([#474](https://github.com/pauk-slon/immer-wiederholen/issues/474)). An exercise can have a CEFR [`level`](course-format.md#exercises). `Course.pair_levels` has the lowest level key of the exercises of each pair, with A1 as 1, C2 as 6 and the mean for two levels, such as 2.5 for `[A2, B1]`. The **word level** of a fresh word is the lowest key among its new, available pairs. `Tutor` gives the word levels to `select_word()`. The sample is weighted and without replacement, by the method of Efraimidis and Spirakis. Each word gets the key `random() ** (1 / weight)`, and the words with the largest keys are taken.

- The lowest word level among the fresh words is the base. A word at the base has the weight 1, and the weight halves with each 0.5 above it. So easy words come first most of the time, and a harder word can still come.
- The base moves up by itself. When the learner has met the A1 words, the A2 words are the easiest fresh words.
- A word without a level has the weight 1, the same as the easiest words, so a new exercise without a level doesn't wait at the end.
- When no fresh word has a level, the sample is equal, as with `random.sample()`. So a course without levels gives the same choices for the same seed as before.

`select_topic()` then prefers a topic of the chosen word that is **due for review**, which means that the learner answered it before and it is due today. If there is no such topic, it picks among the new topics of the word. These include the topics that a link scheduled on an earlier day and that the learner hasn't answered yet. A review has a deadline, and new material doesn't.

The pick among the new topics uses the level too. The weight of a topic is the weight of its pair level (`Course.pair_levels`), with the same rule as for fresh words. The base is the lowest level among the new topics of the word that no link scheduled, and a topic without a level has the weight 1. A word comes early because of its easiest pair, so without this rule it often brings a harder topic with it. For example, a verb with a new `partizip_ii` pair at A1 and a new `praeteritum` pair at B1 would give the B1 exercise half of the time. With the rule, the B1 exercise comes in about 1 of 17 picks. It still comes, so a hard topic of a word doesn't wait until the easy topics of all words are done. When none of these topics has a level, the pick is equal, as before the rule.

A topic that a link scheduled keeps the weight 1, whatever its level. A link schedules a topic so that it comes soon after its source, and the source is often easier. With a weight by level, the link wouldn't bring a harder topic. A queued word is taken whatever its level for the same reason.

Reviews, queued words and the choice of an exercise in a pair don't use the level.

### Lessons

`Tutor` gives exercises in lessons. A lesson is a short group of exercises that `Tutor` chooses together from the schedule. The learner answers them one after another. A new lesson starts only when the current lesson has no exercises left. The default size is `LESSON_SIZE`, which is 1. A frontend can give another size as `lesson_size`. The web app uses the default, and the bot gives lessons of 3, 5 or 7 exercises, as the learner chooses (see [Telegram bot](bot.md#lessons) and [#325](https://github.com/pauk-slon/immer-wiederholen/issues/325)). A frontend can also give `first_lesson_size`. `Tutor` then uses it instead of `lesson_size` while the student record has no finished lesson (`last_lesson_finished_at`). The bot uses it to make the first lesson short (see [The /lesson setting](bot.md#the-lesson-setting)).

`next_exercise()` takes the next exercise from the lesson. If the lesson has no exercises left, or if it expired, `next_exercise()` starts a new lesson first:

- It repeats the pick of one exercise that [Picking the next exercise](#picking-the-next-exercise) describes. Each chosen exercise counts as the last answer for the next pick, so the [exclusions](#avoiding-repeats) space the exercises of one word and keep the pairs of one word in separate lessons.
- A pair is taken at most once.
- A new word uses today's limit as soon as it is taken, so a lesson never has more new words than the limit allows.
- The lesson can be shorter than the size, if less material is available. If nothing is available, there's no lesson, and `next_exercise()` returns `None`.

A lesson stores `Exercise.content_key` values, a SHA-256 hash of all fields of each exercise. An unset `cue` isn't part of the hash, because `Exercise.to_dict()` leaves it out. So an exercise without `cue` keeps the key that it had before the field (ADR 0030). `to_dict()` never has `level`, because the selection reads the level from the course. So an exercise keeps its key when it gets a level, and a version before the field can read the stored exercises. Before it takes the next key, `next_exercise()` removes the keys that the course doesn't have, and the lesson size becomes smaller by their number. Such an exercise was edited or removed, or the learner no longer selects its topic. So the size counts only the exercises that the learner gets, and "3/5" and the summary stay correct.

A lesson expires after 2 hours without activity (`Lesson.EXPIRES_AFTER`). Activity is the start of the lesson, an exercise that it gives and an answer. An expired lesson gives no more exercises, and its pairs that the learner didn't answer come back as due reviews. The time doesn't depend on the UTC day, so a lesson can continue after midnight (see [ADR 0028](adr/0028-lessons-expire-after-two-idle-hours.md)). A lesson saved before ADR 0028 has `date` instead of `active_at` and counts as expired.

The answer to the last exercise of a lesson finishes it, also if the lesson expired. `check_answer()` reports this once per lesson. It then returns a `Mark` with `finished_lesson`, which has the size of the lesson, the number of correct answers and whether the lesson added a day to the [streak](#streak). Every finished lesson counts as practice for the streak.

`finished_lesson` also has the keys of the exercises that the lesson gave, in their order, and the keys of the exercises with a wrong answer. A lesson recall uses these keys ([ADR 0031](adr/0031-model-writes-and-checks-a-lesson-recall.md)).

`take_exercise_key()` removes each key that it gives from `exercise_keys`, so the lesson keeps the keys in two more lists. `start()` creates these lists, and a lesson started before them never gets them. So such a lesson reports no keys, not only the keys that it gave after the deployment.

A wrong answer marks the exercise that the lesson gave last. A given exercise can have no answer, if `/topics` deselected its topic while it was shown.

`lesson_progress()` returns the position of the exercise that `next_exercise()` gave last, and the size of its lesson. The bot shows them as "3/5".

A lesson isn't part of the student record. Each frontend keeps its own lesson next to the exercise that it shows (see [Storage and identity](storage.md#chat-state) and [ADR 0026](adr/0026-lessons-in-conversation-state.md)).

```json
{"active_at": "2026-11-14T18:05:12+00:00", "size": 5, "exercise_keys": ["3f9a…", "b21c…"], "given_exercise_keys": ["07de…", "5c18…", "e4a2…"], "wrong_exercise_keys": ["5c18…"], "first_answer_exercise_keys": ["5c18…", "e4a2…"], "correct": 2}
```

| Field | Meaning |
|---|---|
| `active_at` | the time of the last activity of the lesson |
| `size` | the number of exercises in the lesson |
| `exercise_keys` | the keys of the exercises that the lesson hasn't given yet |
| `given_exercise_keys` | the keys of the exercises that the lesson gave, the shown one included |
| `wrong_exercise_keys` | the keys of the given exercises with a wrong answer |
| `first_answer_exercise_keys` | the keys of the given exercises with the first answer to their pair |
| `correct` | the number of correct answers in the lesson. It is absent before the first correct answer |
| `finished` | `true` after the answer to the last exercise. It is absent before |

### The daily limit on new words

A learner gets 7 new **words** a day (`NEW_WORDS_PER_DAY`) and up to 7 more when the learner has fewer than 7 review words. In the code, today's remaining limit is the `budget` that `select_word()` gets. A "One more lesson" grant is `NEW_WORD_BUDGET_GRANT`. When the limit is used up, `Tutor` emits the `daily_cap_reached` event.

**Fewer review words give more new words.** Each review word takes one of the 7 extra words. So a learner without reviews gets 14 new words, and a learner with 7 or more review words gets 7. Without this rule, a learner with few reviews stops after a few lessons. This happens at the start of the course and after `/reset`. It also happens when `/topics` selects one topic group, because then a word has only one pair.

A review word has a pair that was due at the start of today (`StudentRecord.iter_reviews_of_today()`). The pair was introduced before today, and it is due today or has an answer today. So a review word stays a review word after its answer. A new word doesn't become a review word when its first answer makes it due again today. Only the topic groups that the learner selected in `/topics` count, because `Tutor` gets the restricted course.

A due pair that a link scheduled also makes a review word if its word was introduced before today. The word is free, so the pair takes a place in a lesson without the limit. After its answer, the record can't tell the pair from a pair introduced today. So the limit can grow by one word during the day, but it never gets smaller.

The `LessonStarted` event has today's limit and the number of review words (see [Observability](tracing.md#events-from-the-repetition-engine)).

**Reviews have no limit.** A learner who comes back after a week gets all overdue reviews at once. Only new words are limited.

The limit counts words, not pairs. If the learner starts `sprechen` in two topics on one day, this is one new word.

A word counts as new today if it has at least one introduced topic and all its introduced topics were introduced today. A word that the learner started days ago doesn't count, even if another of its topics gets its first answer today. A word with only a queued entry and no answer doesn't count either. Without the first condition, such a word would count, because "all its introduced dates are today" is true for an empty set.

When the limit is the only reason that no more material is shown, the bot's "One more lesson" button calls `Tutor.grant_new_word_budget()`. This adds 3 words to today's limit (`NEW_WORD_BUDGET_GRANT`). Grants add up, because a learner who taps the button again explicitly wants more. A tap does nothing unless new words wait over the limit (`has_new_words_over_limit()`), because then a grant gives nothing. Telegram keeps old buttons active, and a tap on yesterday's button shouldn't raise today's limit. `/reset` doesn't change today's grants, because they expire the next day.

### Avoiding repeats

After a first answer, a pair is due again the same day. Without extra rules, the same word could come back at once or appear twice in one lesson. `next_exercise()` uses four exclusions:

1. The word of the last answer isn't picked.
2. A word that the lesson already has isn't picked.
3. If the same word is picked anyway, its last topic isn't picked.
4. Among the exercises of the pair, the last question isn't picked.

It drops an exclusion if the exclusion would leave nothing to pick.

A lesson takes a few minutes. So the learner answers a second pair of one word in a lesson from working memory, wherever the pair is in the lesson. For example, a learner who wrote *sprach* for `sprechen` in `praeteritum` only repeats it in `praeteritum_meaning`. For the same reason, a linked pair is due only the next day (see [Linked topics](#linked-topics)). A rule without exceptions would be wrong too. When the day's due pairs are mostly of one word, the last lesson of the day would get only them. The weight by due pairs keeps such words from waiting for the end of the day, so the exclusion of the lesson's words rarely has to be dropped.

### When there's nothing to show

`next_exercise()` returns `None` in two cases. It reports each case as a `NoExerciseAvailable` span event (see [Observability](tracing.md#events-from-the-repetition-engine)):

- **`nothing_available`.** Nothing is due, and nothing new is available. The learner has answered all exercises, or the rest are locked behind gates.
- **`daily_cap_reached`.** Only new words are left, and the limit is used up.

In both cases the bot says that the day is done. Only in the second case it shows "One more lesson". `Tutor.has_new_words_over_limit()` tells the cases apart after `next_exercise()` returned `None`. Without this precondition, its answer says nothing about the reason. `next_exercise()` itself returns no reason (see [ADR 0002](adr/0002-tutoring-events-on-the-current-span.md)). In the first case, a grant gives nothing, and the button would only bring the same message back.

## Linked topics

After every answer, right or wrong, `check_answer()` calls `_schedule_linked_topics()`. It finds these pairs:

- For each topic in `chains` and `gates` of the answered topic, the pair *(same word, that topic)*.
- For each topic in `chains_by_answer`, the pair *(the exercise's primary answer, that topic)*. The other answers don't take part in links.

`_schedule_linked_pair()` gives such a pair an entry that is due the next day (`LINKED_PAIR_DUE_AFTER_DAYS`), with interval 0. It does this only if the pair has no entry yet and the course has an exercise for it. A pair that already has an entry keeps it. After a linked topic has its own schedule, a link doesn't change it. Otherwise topics that link to each other would reset each other's due dates forever (see [ADR 0004](adr/0004-links-only-schedule-unstarted-pairs.md)). `Tutor` reports each scheduled pair as a `TopicUnlocked` event.

The pair waits a day for these reasons ([#413](https://github.com/pauk-slon/immer-wiederholen/issues/413)):

- **Recall, not a copy.** On the same day, the learner answers the linked topic from short-term memory. For example, `partizip_ii_meaning` asks for the verb and its Partizip II after a scenario. A learner who wrote `gebacken` a minute ago only repeats it. On the next day, the learner must recall it.
- **Spacing.** A gap between two topics of a word helps the learner remember both.
- **Fewer new pairs at once.** A topic that chains to many topics, such as a hub of pronouns, gives its pairs on the next day, not on the day of the first answer.

Until its due date, the pair isn't a candidate. This is true also for a chained topic that isn't gated, although without the entry its pair would be new and available. So a link also delays new material, not only brings it forward. A lesson is the exception. A lesson chooses all its exercises when it starts, so it can hold a source pair and a chained pair that isn't gated. If it does, the learner answers both pairs on the same day. A gated pair can't be in a lesson before a link unlocks it, so a gated pair always comes on a later day than its source pair.

"The next day" is the next UTC day (see [The schedule](#the-schedule)). So after an answer late in the UTC day, the pair can be due a few minutes later.

The web widget usually shows a restricted course to a visitor who comes once. Such a visitor doesn't see a linked topic. This is acceptable, because the widget gives a short sample of the course, and the bot continues it.

The pairs of a gated topic without an entry aren't "new and available", so they can't be picked until a link gives them an entry. After that, they are due like any other pair. Locked pairs don't change `/progress`, because they have no entry to count.

`Course` merges `chains` and `gates` into `word_chained_topics`. It keeps `chains_by_answer` as `answer_chained_topics`. Gates are not derived from chains (see [ADR 0012](adr/0012-gates-declared-explicitly.md)). A `gates` entry under another topic can still gate an answer-chained topic. Gating looks only at the topic, not at how its pair was scheduled.

### Restricted courses

`Course.restricted_to(topics)` limits the exercises to some topics, such as the `topics` of the web widget or the bot's `/topics` selection. It keeps the links as they are. A link into an excluded topic finds no exercise and does nothing. The same record works with any restriction, and the progress in an excluded topic stays as it was.

## Recalls

`request_recall(exercise)` picks one of the exercise's recalls at random. It avoids the recall that the learner saw last for this exercise and stores the chosen recall in `last_exercise`. It also counts the recalls that it gave since the last answer as `recall_attempt` in `last_exercise`. The recall events report this number as `attempt` (see [Tracing](tracing.md#events-from-the-repetition-engine)). The next answer replaces `last_exercise`, so nothing needs a reset between exercises.

A recall is **required** after a wrong answer to a pair that has `introduced_at`. After a right answer, or a wrong first answer, it is **optional** ([ADR 0034](adr/0034-no-required-recall-on-a-new-pair.md)). A pair that a link scheduled has no `introduced_at` before its first answer, so it counts as new.

An optional recall after a right answer halves the interval of the pair, with a minimum of 1. This happens only the first time that the learner asks for a recall after that answer, and the due date changes to match. A recall after a wrong answer changes nothing. The interval is already 0, and halving would make it 1, so the pair wouldn't come back today. `last_exercise` keeps `is_answer_correct` for this check. A `last_exercise` without this field counts as a right answer, because such a record gave an optional recall only after a right answer.

The bot and the web app share `last_exercise`. After the bot shows a recall, the learner can answer another exercise in the web app, or the other way round. Then `last_exercise` belongs to that answer. A "Try again" would take its mode and could move the failed pair to the next day (see [#339](https://github.com/pauk-slon/immer-wiederholen/issues/339)). So `request_recall()` uses `last_exercise` only if its question, word and topic are those of the exercise. The question alone isn't enough, because it can repeat across topics. Otherwise, `request_recall()` gives a recall but doesn't change the schedule or `last_exercise`.

`check_recall()` only compares the answer. Recall answers don't change the schedule and don't count as activity for reminders.

## Mistakes in a lesson recall

The check of a lesson recall translation can list mistakes as pairs of a word and a topic (see [AI-generated content](authoring.md#lesson-recalls)). A mistake counts with any verdict. `record_lesson_recall_mistakes()` introduces a listed pair if the course has an exercise of the pair and the pair has no `introduced_at` ([ADR 0035](adr/0035-lesson-recall-mistake-introduces-a-new-pair.md)). The bot gives `Tutor` the course restricted to the topic groups that the learner selected in `/topics`, so a deselected group gets no pair.

The learner answered no exercise, so only the schedule changes as after a wrong first answer. The pair gets `introduced_at` and the interval 0, and it is due today. The topics that `chains` and `gates` link to the same word are scheduled. `chains_by_answer` isn't followed, because the exercises of a pair can have different answers. `last_exercise`, the answers of the day, the lesson and the streak stay the same.

A mistake in a pair with `introduced_at` changes nothing. The list of mistakes can be wrong, and a reset would cost the learner a pair that they know.

The pair makes its word new today, so it counts in the [daily limit on new words](#the-daily-limit-on-new-words). One check introduces at most 3 pairs (`LESSON_RECALL_PAIRS_TO_INTRODUCE`). So a wrong list or a prompt injection can't fill the schedule.

## Progress

`progress()` reports what `/progress` shows and changes nothing:

| Field | Meaning |
|---|---|
| `answered_today`, `correct_today` | today's answers to main exercises and the number of right ones. These count attempts, not pairs |
| `group_levels` | the level of the learner in each topic group, as a `GroupLevel` |

The level of a group is an estimate of the learner's current ability, not a count of mastered pairs. `GroupLevel.level` goes from 0 to 1. At 0, the learner is below the easiest exercises of the group. At 1, the learner is above the hardest ones. The bot shows the level as a score, a whole number from 0 to 100. A right answer never lowers the level, and a wrong answer never raises it, except for a pair with a full history of one day (see below). Without new answers, the level stays the same.

### The model

The estimate uses the Rasch model of test theory with a fixed difficulty for each pair (`ability.py`). The difficulty of a pair is its key in `Course.pair_levels`, such as 1 for A1 and 2.5 for `[A2, B1]`. The chance of a right answer grows with the difference between the ability and the difficulty (`DISCRIMINATION`). Guessing gives some right answers without knowledge (`GUESSING`). `estimate_ability()` finds the most likely ability, with a weak prior at the middle of the range (`PRIOR_SD`).

The range of a group goes from half a level below its easiest pair to half a level above its hardest pair. So a group of one level still has a range. The estimate can go down to the lower end of the range.

### Results of pairs

A result is the current state of a pair, so each pair gives one result at most. With a history, it is the last day with answers, and the day is right only if all its answers are right. A right retry after a mistake comes from short-term memory, so it doesn't make up for the mistake. A mistake after a right answer on the same day shows that the pair isn't known yet. This happens on the day of the first meeting, when a first answer was a guess.

The first meeting counts like any other day, because a first answer shows what the learner knew before the course. When a full history has only answers of one day, the first answer of that day can be out of the history already. Then the pair gives a wrong result, because so many answers in one day come only with mistakes.

A pair without a history, such as an entry from before the history, gives a right result only with an interval of 2 or more. Such an interval follows a day without mistakes. An interval of 0 or 1 tells nothing. A first answer sets 0 even when it's right, and a right retry after a mistake sets 1.

### Enough pairs

A group has a level with 5 or more pairs with a result (`GROUP_LEVEL_MIN_PAIRS`). A group of fewer than 10 pairs with a level needs only half of them, or a small group would never have a level.

The level is for interest, not a test, so it shows early. In a simulation with 5 pairs, the typical error was 11 points out of 100, and the error was 27 points or less in 90% of cases. With 20 pairs, it was 6 and 15 points. The number of pairs with a result only grows, so a level doesn't go away again.

### The upper limit

The estimate goes up only to half a level above the hardest level with a confirmed pair. A confirmed pair is right now and has an interval of 4 or more (`CONFIRMED_PAIR_MIN_INTERVAL`), or 3 or more days with a right first answer in its history (`CONFIRMED_PAIR_MIN_RIGHT_DAYS`). Both mean 2 right days besides the first meeting, which can be a guess, and besides a right retry after a mistake, which can make an interval of 2. A drill halves the interval, so the history confirms a pair that the drill took below 4.

A right retry isn't the first answer of its day, so it doesn't count. A retry just after midnight UTC is the first answer of a new day, and the history can't tell it from a review on the next day, because it keeps only days. This is rare, and the next review of the pair tests it again. When the history is full, its oldest day doesn't count, because its first answer can be out of the history already.

A right first answer can be a guess, but two guesses on different days are rare. Right answers on A1 pairs say nothing about B1 pairs, so they can't put the learner at B1. Pairs that the learner didn't meet yet, and wrong pairs, don't change this limit, so one more pair never lowers it. One confirmed pair can raise the limit by several levels at once. The level itself still comes from all results, and the next answers on that level move it again. Without such a level, the estimate goes up to half a level above the easiest level of the group, so the first level of a new learner starts low.

### Groups

`group_levels` has every group with levels, except a group with `hide_score`, in the order of the course, so a new learner sees what the course has. A group is started (`is_started`) when the learner answered one of its pairs (`introduced_at`). A pair that a link scheduled doesn't start a group. A group with too few pairs with a result has no level. `/topics` doesn't change the list (see [Topic selection](bot.md#topic-selection)), with one exception. A group of an area with `opt_in` is in the list only if the learner selected it (`progress()` gets the selected groups) or started it. Otherwise a learner who practices only grammar would see a block of vocabulary groups that never start. A group stays in the list after the learner deselects it, if it is started, so the progress doesn't disappear.

A group with `hide_score` in `topics.yaml` isn't in `group_levels` (see [topics.yaml](course-format.md#topicsyaml)). The author of the course decides which groups `/progress` shows, because a group with few pairs gives a level with a large error.

### Why a score per group

The level shows the ability, not the coverage of the course. A count of known pairs of each CEFR level grew slowly, and it showed nothing of the higher levels until a lower one was complete. The result isn't a CEFR level, because the levels of the exercises are estimates of the author and the results are few. A number on the scale of a group promises less than a name such as B1.

The score isn't rounded to steps, although it is more precise than the estimate. Each result moves the estimate less when a group has more pairs with a result. In a simulation, 3 more results changed the whole score in 60% of cases at 100 pairs with a result, and in 31% at 200. With steps of 5, it changed in 12% and 5% of cases. A number that moves after practice gives the learner a reason to come back. A bar of 5 segments, which this replaced, could stay the same for weeks.

The level is per group, not for the whole course. A learner can know verb forms at B1 and still mix up prepositions at A2. A single level would hide this. A mean of all pairs would show mostly the largest group. The level isn't per topic, because many topics have one level and only a few pairs.

`/progress` shows no counts of due or new pairs and no totals of words. They told the learner little about the learning. A count of mastered words stays at 0 for months, because a word is mastered only when all its topics reach the 60-day interval.

## Streak

The streak is the number of days that a learner practices without a break. `Tutor.streak()` returns it as a `Streak` with `days` and `breaks_at`, or `None` if there's no streak now. It changes nothing.

- **Practice.** A finished [lesson](#lessons) counts. Its answers can be right or wrong. A lesson that is shorter than the lesson size also counts. An answer that doesn't finish a lesson changes nothing. Recall answers don't count.
- **Break.** The streak breaks when more than 36 hours (`STREAK_BREAKS_AFTER`) pass without a finished lesson. `breaks_at` is the time of the last finished lesson (`last_lesson_finished_at`) plus 36 hours. After that time, `streak()` returns `None`, and the next finished lesson starts a new streak of 1 day.
- **Days.** The record stores the number of days and the time of the finished lesson that added the last day (`counted_at`). A lesson adds a day if it is finished at least 18 hours (`STREAK_DAY_AFTER`) after `counted_at`. Then its time becomes the new `counted_at`. Other lessons change nothing.

The bot doesn't know the learner's time zone, so it can't count calendar days (see [ADR 0021](adr/0021-streaks-from-intervals-between-answers.md) and [ADR 0027](adr/0027-streaks-count-finished-lessons.md)). In the table, each time is a finished lesson. The 18 hours give these results:

| Practice | Result |
|---|---|
| every day at about the same time | 1 day a day |
| twice a day, for example 8:00 and 20:00 | 1 day a day, because 20:00 is only 12 hours after 8:00 |
| every day a little earlier, for example 9:00, 8:00, 7:00 | 1 day a day, while the time moves by less than 6 hours a day |
| a switch from evenings to mornings, for example 20:00, then 9:00 every day | 1 day less, because 9:00 is only 13 hours after 20:00. The day isn't added later |
| two lessons on one day at least 18 hours apart, for example 5:00 and 23:30 | 1 day too many |
| a lesson every 35 hours | the streak continues, although some calendar days have no practice. This works like a built-in streak freeze |
| 0:30, then 23:30 on the next day | the streak breaks, because the lessons are 47 hours apart |

`check_answer()` reads the time of the previous finished lesson before `record_mark()` replaces `last_exercise`. For a record without `last_lesson_finished_at`, this time comes from `last_exercise`, so `check_answer()` reads it first. When the answer finishes a lesson, `check_answer()` stores its time in `last_lesson_finished_at` and updates the streak.

A record from before [ADR 0027](adr/0027-streaks-count-finished-lessons.md) has no `last_lesson_finished_at`. `Tutor` then uses the time of the last answer from `last_exercise`. Before ADR 0027, every answer was practice, so this is the same time.

A record from before streaks has `last_exercise` but no `streak`. It has no streak until the next finished lesson, and `Tutor` reports no break for it.

The bot shows the streak in `/progress`, when the day is done and in the reminder (see [Telegram bot](bot.md)). Without a streak, these messages have no streak line. The widget doesn't show the streak, but its answers count too, because the streak is in the student record.

`Tutor` reports `StreakExtended` when a finished lesson adds a day, with `days` 1 for a new streak. The first finished lesson after a break also reports `StreakBroken` with the length of the lost streak (see [Observability](tracing.md#events-from-the-repetition-engine)).

### Streak with practice

The streak with practice is the number of the last days of the streak, in a row, with practice (see [ADR 0037](adr/0037-streak-with-practice.md)). Practice is a [lesson recall](bot.md#lesson-recall). `Streak.practice_days` holds the number. After a break, `streak()` returns `None`, so a number from a broken streak never shows. It is never more than `days`.

- **A day with practice.** The learner answered at least one sentence of a lesson recall in the current day of the streak. The verdict doesn't matter. `record_lesson_recall_answer()` marks the day and adds 1 at its first answer, so the summary of the lesson recall can show the new number. It returns the new `Streak`, or `None` without a streak. An answer after the streak broke counts for nothing.
- **Practice at stake.** `Streak.practice_at_stake` is true when the current day resets a streak with practice of 1 or more days at its close, unless it gets practice. So the day has an offered lesson recall, no practice and no failed generation. A frontend can tell the learner this before the learner skips a lesson recall.
- **A day without possible practice.** No finished lesson of the day had an offered lesson recall, or a generation failed in it (`record_lesson_recall_failure()`). The frontend decides whether a finished lesson gets a lesson recall. If it does, the frontend calls `record_lesson_recall_offered()` after `check_answer()`, in the same write. The bot uses the same decision as for the button that starts the lesson recall, so the mark and the button can't disagree. The web app never offers one.
- **Closing a day.** When a finished lesson adds a day to the streak, `Tutor` closes the previous day and clears the marks. A day with an offered lesson recall, without practice and without a failed generation resets the number to 0. Other days keep it. The current day can still get practice, so it never resets the number.
- **Break.** A new streak starts with 0. Its first day can get practice.

A record without `practice_streak` has 0 and no marks. `Tutor` reports `PracticeStreakExtended` at the first answer of a day, and `PracticeStreakBroken` when a closed day or a break of the streak loses a streak with practice of 1 or more days.

## Resetting

`/reset` calls `StudentRecord.reset_progress(student_record)`. It deletes the schedule with the history of each pair. It also deletes today's answer counts. Without the reset of the counts, `/progress` would still show today's answers right after a reset.

It keeps the rest of the record, which is today's "One more lesson" grants, `last_exercise`, `last_reminded_at`, `snoozed_until`, `last_lesson_finished_at`, `streak` and `practice_streak`. A reset changes the schedule, not the practice habit, so the streak and the streak with practice continue. A reset also doesn't cancel a reminder that the learner asked for with a snooze.

The reminders also count from practice before the reset, because a reset doesn't undo the practice. The usual and comeback reminders count from the last answer in `last_exercise`, and the streak reminder from `last_lesson_finished_at` (see [When a reminder is due](bot.md#when-a-reminder-is-due)). A learner who resets and doesn't practice gets one usual reminder when the interval of `/reminders` has passed since that answer, unless reminders are off (see [#258](https://github.com/pauk-slon/immer-wiederholen/issues/258)).

The bot also ends the current lesson and the exercise state, such as a shown exercise or a lesson recall that isn't finished. The lesson isn't part of the record (see [Lessons](#lessons)), but its exercises were chosen from the schedule before the reset, and its summary would count answers from before the reset. The next exercise starts a new lesson from the empty schedule. `/reset` is a bot command, so it doesn't end the lesson of the web app (see [ADR 0026](adr/0026-lessons-in-conversation-state.md)).

## Example: a learner's first day

The [demo course](https://github.com/pauk-slon/immer-wiederholen/tree/main/demo) has these links. `partizip_ii` chains to `perfekt_wortstellung` and gates `partizip_ii_meaning`. A learner's first day goes like this:

1. **Start.** Nothing is scheduled. The candidates are all new pairs that aren't gated. These are `singen` and `trinken` in `partizip_ii` and `perfekt_wortstellung`, `warten` in `verb_preposition`, and `auf` in `preposition_meaning`. `partizip_ii_meaning` is gated, so it isn't a candidate. All four words are fresh and fit the limit of 7. Suppose the engine picks `singen` in `partizip_ii`.
2. **Wrong answer.** `singen`/`partizip_ii` gets interval 0, is due today and is introduced today. This is the first answer to the pair, so the recall is optional. The links run. `singen`/`perfekt_wortstellung` and `singen`/`partizip_ii_meaning` get entries that are due tomorrow, so the second pair is now unlocked. `singen` counts as 1 new word.
3. **Next exercise.** The engine excludes `singen` as the last word, so another word appears, for example `warten`. The answer schedules `auf`/`preposition_meaning` for tomorrow through `chains_by_answer`.
4. **`singen` again.** It is a free word now. Its `partizip_ii` is due for review. Its two linked topics wait until tomorrow, so this is the only topic of `singen` today. A correct answer doubles 0 to 1, so the pair is due tomorrow.
5. **Later today.** The other new words of the demo course appear within the limit. Their links schedule more pairs for tomorrow.
6. **Tomorrow.** `singen`/`partizip_ii` is due for review. `perfekt_wortstellung` and `partizip_ii_meaning` of `singen` appear as new topics of a free word and don't use the limit. Each gets interval 0 and is due again that day after its first answer. `auf` is a queued word, so it is taken first within the limit.

## Conventions

- **"Today" is set once.** `Tutor.__init__` sets it in UTC and passes it to `StudentRecord`. Every date comparison uses it, so there is one place to change if days ever follow the learner's time zone. Times, such as the time of an answer or the reminder's inactivity window, use the current time directly.
- **`Tutor` never handles a raw schedule entry.** It reads with `StudentRecord.get_repetition_interval(word, topic)` and writes with `StudentRecord.schedule_pair(word, topic, *, repetition_interval, due_interval=None)`. `due_interval` is a number of days from today and defaults to the interval. `Tutor` passes it only for "due again today". `schedule_pair()` changes the two fields in place, so an `introduced_at` that was set just before stays.
- **`record_mark()` records an answer in one call.** It replaces `last_exercise`, updates `today_answers` and sets `introduced_at` on a new pair. It returns whether the pair was new and its previous interval. It reads the previous interval before it creates the entry, so the value is `None` for a pair without an entry and `0` for a pair with an unanswered entry. `check_answer()` takes `is_new` from this return value. A separate check afterwards would be wrong, because the answer is already recorded then. `introduce_pair()` sets only `introduced_at`, for a pair that a lesson recall introduces.
- **`StudentRecord` doesn't know the course.** A record can have words and topics that the course no longer has, so `Tutor` filters the results of `StudentRecord` against the pairs of the course.
- **Malformed entries are ignored.** pydantic validates the entries, and an entry that doesn't fit is treated as absent.
- **`SelectablePairs` doesn't use the record.** It splits the candidates into `due_introduced`, `due_not_introduced` and `not_scheduled`. `select_word()` and `select_topic()` get the few values that they need as parameters, such as the introduced words, today's remaining limit and the last pair.

## Decisions

- [The repetition engine reports events on the current span](adr/0002-tutoring-events-on-the-current-span.md) (ADR 0002)
- [Topic links only schedule pairs that haven't started](adr/0004-links-only-schedule-unstarted-pairs.md) (ADR 0004)
- [Gates are declared explicitly](adr/0012-gates-declared-explicitly.md) (ADR 0012)
- [Streaks count intervals between answers, not calendar days](adr/0021-streaks-from-intervals-between-answers.md) (ADR 0021)
- [Streaks count finished lessons, not answers](adr/0027-streaks-count-finished-lessons.md) (ADR 0027)
- [A second streak counts the days with a lesson recall](adr/0037-streak-with-practice.md) (ADR 0037)
- [A lesson expires after two hours without activity, not at the end of a day](adr/0028-lessons-expire-after-two-idle-hours.md) (ADR 0028)
- [Lessons are conversation state and refer to exercises by a content hash](adr/0026-lessons-in-conversation-state.md) (ADR 0026)
- [A mistake in a lesson recall introduces a new pair](adr/0035-lesson-recall-mistake-introduces-a-new-pair.md) (ADR 0035)
