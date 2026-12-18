# Architecture decision records

An architecture decision record (ADR) is a short document about one significant decision. It describes the problem, the choice, the alternatives and the consequences. The reference pages in `docs/` describe how the project works now. ADRs keep the reasons and the history, so the reference pages don't have to.

## When to write one

Write an ADR for a decision that had real alternatives and would be costly or risky to reverse. Without an ADR, a newcomer could "fix" such a decision without knowing the reason for it. A short lesson from a bug, such as a CSS rule or a fixed size, doesn't need an ADR. It belongs next to the behavior that it protects, in the reference page or in a code comment.

Add the ADR for a new decision in the same pull request that makes the decision.

## Format

Each file is named `NNNN-short-title.md`. The numbers follow the order of writing. Each ADR has a status line and four sections:

- **Status.** `Accepted` after the pull request that makes the decision is merged, `Amended by NNNN` if a later ADR changes part of the decision, or `Superseded by NNNN` if a later ADR replaces it. The status has the date and a link to that pull request.
- **Context.** The situation and the problem.
- **Decision.** The choice that was made.
- **Alternatives considered.** The other options and the reasons why they weren't chosen.
- **Consequences.** The results of the decision, good and bad.

Don't rewrite an accepted ADR, because it records the reasons at the time of the decision. When a decision changes, write a new ADR and mark the old one `Superseded by NNNN`. When a new ADR changes only part of a decision, mark the old one `Amended by NNNN`. An ADR about a decision that turned out to be cheap to reverse is an exception. When such a decision changes, delete its ADR, its line in the index and the links to it. Move the reasons that still apply to the reference page.

The decisions from before the project had ADRs are recorded afterwards. Each such ADR is based on the pull requests and issues of that time and has the date of the decision.

## Index

The date is the day of the decision.

### Process

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | 2026-10-24 | Accepted |
| [0018](0018-docs-site-built-with-zensical.md) | The docs site is built with Zensical | 2026-10-24 | Accepted |
| [0020](0020-calendar-version-per-commit.md) | Each commit on main gets a calendar version | 2026-10-25 | Accepted |
| [0023](0023-registry-keeps-30-versions.md) | The registry keeps the images of the last 30 versions | 2026-10-25 | Accepted |

### Repetition engine and course format

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0002](0002-tutoring-events-on-the-current-span.md) | The repetition engine reports events on the current span | 2026-08-23 | Accepted |
| [0004](0004-links-only-schedule-unstarted-pairs.md) | Topic links only schedule pairs that haven't started | 2026-07-29 | Accepted |
| [0012](0012-gates-declared-explicitly.md) | Gates are declared explicitly | 2026-07-22 | Accepted |
| [0013](0013-word-bank-as-data.md) | Word banks are data, not text in the question | 2026-08-26 | Amended by [0036](0036-frontend-chooses-how-to-show-a-word-bank.md) |
| [0021](0021-streaks-from-intervals-between-answers.md) | Streaks count intervals between answers, not calendar days | 2026-10-25 | Superseded by [0027](0027-streaks-count-finished-lessons.md) |
| [0022](0022-several-equal-answers.md) | An exercise can have several equal answers | 2026-10-25 | Amended by [0024](0024-primary-answer-per-topic.md) |
| [0024](0024-primary-answer-per-topic.md) | A topic can show only the primary answer | 2026-10-29 | Accepted |
| [0027](0027-streaks-count-finished-lessons.md) | Streaks count finished lessons, not answers | 2026-11-14 | Accepted |
| [0028](0028-lessons-expire-after-two-idle-hours.md) | A lesson expires after two hours without activity, not at the end of a day | 2026-11-14 | Accepted |
| [0037](0037-streak-with-practice.md) | A second streak counts the days with a lesson recall | 2026-12-17 | Accepted |
| [0036](0036-frontend-chooses-how-to-show-a-word-bank.md) | The frontend chooses how to show a word bank | 2026-12-13 | Accepted |

### Storage and identity

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0003](0003-separate-accounts-from-logins.md) | Separate learners from the ways they log in | 2026-09-19 | Accepted |
| [0007](0007-save-records-only-when-changed.md) | Save a student record only when it changes | 2026-08-23 | Accepted |
| [0008](0008-student-record-separate-from-chat-state.md) | Keep the student record separate from chat state | 2026-08-23 | Accepted |
| [0009](0009-one-environment-variable-per-store.md) | One environment variable per store | 2026-08-23 | Accepted |
| [0026](0026-lessons-in-conversation-state.md) | Lessons are conversation state and refer to exercises by a content hash | 2026-11-14 | Amended by [0027](0027-streaks-count-finished-lessons.md) and [0028](0028-lessons-expire-after-two-idle-hours.md) |

### Telegram bot

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0010](0010-reminders-as-a-separate-process.md) | Reminders run as a separate process | 2026-07-19 | Accepted |
| [0011](0011-remind-after-the-last-session.md) | Reminders count from the last session | 2026-10-15 | Amended by [0025](0025-second-reminder-for-a-streak.md) |
| [0025](0025-second-reminder-for-a-streak.md) | A streak of 2 days or more gets a second reminder | 2026-10-31 | Amended by [0027](0027-streaks-count-finished-lessons.md) |
| [0029](0029-start-payload-selects-topic-groups.md) | A /start payload can also select the topic groups of a new chat | 2026-11-15 | Amended by [0038](0038-start-payload-groups-apply-without-language.md) |
| [0038](0038-start-payload-groups-apply-without-language.md) | The groups of a /start payload apply without a language of the course | 2026-12-18 | Accepted |

### Web frontend

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0015](0015-web-component-not-iframe.md) | The web widget is a web component, not an iframe | 2026-08-23 | Accepted |
| [0016](0016-web-sessions-keyed-by-topics.md) | Web sessions are keyed by learner and topics | 2026-08-26 | Accepted |

### AI-generated content

| ADR | Decision | Date | Status |
|---|---|---|---|
| [0005](0005-shadow-exercises-keep-the-answer.md) | Shadow exercises keep the answer | 2026-08-14 | Superseded by [0032](0032-ai-mode-removed.md) |
| [0006](0006-ai-generation-fails-visibly.md) | AI generation fails visibly, without a fallback | 2026-08-10 | Accepted |
| [0014](0014-cues-generated-ahead.md) | Illustrations are generated ahead of time | 2026-10-17 | Accepted |
| [0017](0017-cues-keyed-by-question-hash.md) | Illustrations are keyed by the question's hash | 2026-10-17 | Amended by [0030](0030-cue-field-sets-the-scene-or-turns-it-off.md) |
| [0030](0030-cue-field-sets-the-scene-or-turns-it-off.md) | An exercise's `cue` field sets the scene of its illustration or turns it off | 2026-11-15 | Accepted |
| [0031](0031-model-writes-and-checks-a-lesson-recall.md) | A model writes a lesson recall and checks the translations | 2026-11-22 | Amended by [0033](0033-lesson-recall-for-every-chat-with-a-daily-limit.md) and [0035](0035-lesson-recall-mistake-introduces-a-new-pair.md) |
| [0032](0032-ai-mode-removed.md) | The /ai mode is removed | 2026-11-23 | Accepted |
| [0033](0033-lesson-recall-for-every-chat-with-a-daily-limit.md) | Every chat gets lesson recalls, with a daily limit | 2026-11-23 | Accepted |
| [0034](0034-no-required-recall-on-a-new-pair.md) | A wrong first answer to a pair doesn't require a recall | 2026-11-23 | Accepted |
| [0035](0035-lesson-recall-mistake-introduces-a-new-pair.md) | A mistake in a lesson recall introduces a new pair | 2026-11-30 | Accepted |
