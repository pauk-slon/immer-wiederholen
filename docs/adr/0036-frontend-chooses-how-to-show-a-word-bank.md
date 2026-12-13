# 0036. The frontend chooses how to show a word bank

**Status:** Accepted, 2026-12-13 ([#461](https://github.com/pauk-slon/immer-wiederholen/pull/461))

## Context

In a word-order exercise, the web widget shows the `word_bank` chunks as tiles, and the learner arranges them with taps. The bot can't show tiles. It shows the chunks in parentheses after the question, and the learner types the whole sentence. All chunks are given, so typing adds no task to the exercise. It only makes the exercise slow on a phone.

The cards of [issue #320](https://github.com/pauk-slon/immer-wiederholen/issues/320) were to bring the tiles to the bot as Telegram widgets. Telegram rejects them for this bot with `INPUT_MEDIA_WIDGET_NOT_ALLOWED`, so the `word_order_cards` flag is off.

## Decision

A `word_bank` exercise can have `distractors`. Each distractor is a wrong order of the same chunks. The loader checks that a distractor uses the same chunks and isn't an answer, but only the course author can make sure that it is wrong. The course author writes them. The engine doesn't generate them.

The exercise says what it has, and each frontend chooses the form that it can show best. The web widget shows the tiles, and `/api/exercise/next` sends no `choices` for a `word_bank` exercise. The bot shows the distractors and the answers as options, without the chunks in parentheses. A `word_bank` exercise without distractors stays a typed exercise in the bot.

This extends [ADR 0013](0013-word-bank-as-data.md). There, a non-empty `word_bank` alone said how to show an exercise.

## Alternatives considered

- **Generate distractors from the chunks in the engine.** Not chosen. A random order is wrong in an obvious way and teaches nothing. A useful distractor breaks one rule of the topic. German allows many orders with a different emphasis, so only an author can tell a wrong order from a correct one.
- **A topic setting for how to show word-order exercises in the bot.** Not chosen. The distractors already say that the exercise can be multiple choice, as for other exercises. An author can add them one exercise at a time.
- **Keep typing in the bot until the cards work.** Not chosen. It isn't known when Telegram allows widgets for the bot.

## Consequences

- An exercise can look different in the bot and in the web app. Picking an order from options is easier than arranging tiles, but the two forms share one schedule. So the interval of a pair can grow faster in the bot than the learner's command of the rule. The lesson recall, where the learner writes whole sentences, still practices word order in the bot.
- The loader can check only that a distractor uses the same chunks and isn't an answer. It can't check that a distractor is wrong. This stays with the author (see [Course format](../course-format.md#word-order-with-options)).
- If the cards work later, a chat with cards gets the tiles, and the distractors stay unused there.
