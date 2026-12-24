# Architecture

This page is a map of the code. It describes the packages, the rules between them, the processes that they run as, and where each piece of state is stored.

Each subsystem has its own page, and the [home page](index.md#contributors) lists them.

[`CLAUDE.md`](https://github.com/pauk-slon/immer-wiederholen/blob/main/CLAUDE.md) has short rules for AI agents, with links to these pages. The [Architecture decision records](adr/README.md) explain the reasons for the main design choices.

This page uses the word *learner*. In the code, a learner is a *student* (`StudentID`, `StudentRecord`).

## Packages

```mermaid
flowchart TD
    bot["wiederholen.bot<br>Telegram"] --> school
    web["wiederholen.web<br>web widget"] --> school
    whatsapp["wiederholen.whatsapp<br>WhatsApp"] --> school
    bot --> tracing
    web --> tracing
    whatsapp --> tracing
    school["wiederholen.school<br>learning, transport-agnostic"]
    tracing["wiederholen.tracing<br>OpenTelemetry setup"]
```

- **`wiederholen.school`** contains the course model, the repetition schedule and the learners' records. It knows nothing about Telegram or HTTP, so all frontends can share it.
- **`wiederholen.bot`**, **`wiederholen.web`** and **`wiederholen.whatsapp`** are the three frontends. They depend on `school`. `school` never depends on them, and they never depend on each other.
- **`wiederholen.tracing`** is the OpenTelemetry setup that all frontends share. It is a separate package, so `web` and `whatsapp` don't have to import it from `bot`.

### wiederholen.school

| Module | What it holds |
|---|---|
| [`curriculum`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/curriculum.py) | the course model (`Exercise`, `Recall`, `TopicGroup`, `Course`) and its loading from YAML (see [Course format](course-format.md)) |
| [`tutoring`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/school/tutoring) | the repetition engine. `Tutor` works on a `StudentRecord`. It picks the next exercise, checks answers and decides on reminders. `SelectablePairs` chooses the word and topic. `ability` estimates the level of the learner for `/progress`. `events` reports what happened to the current trace |
| [`authoring`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/school/authoring) | content from generative AI. `lesson_recall` is a translation task that Claude writes after a lesson and checks. `cues` are illustrations from Workers AI, and `cues/__main__.py` is their generator |
| [`student_record_book`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/student_record_book.py) | `StudentRecordBook`, the storage for learners' records, and its Redis implementation |
| [`student_identity_store`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/student_identity_store.py) | `StudentIdentityStore`, which maps logins (a Telegram chat, a browser) to learners |
| [`cue_store`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/cue_store.py) | `CueStore`, which stores and finds illustrations in Cloudflare R2, with an in-process cache |
| [`topic_selection`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/topic_selection.py) | the topic groups that a chat chose, how a choice is stored, and the course limited to them. The Telegram bot and the WhatsApp bot share it |
| [`i18n`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/i18n.py) | the supported languages and their names |

`wiederholen.school` re-exports its public API from `__init__.py`, so frontends import from `wiederholen.school` directly.

### wiederholen.bot

| Module | What it holds |
|---|---|
| [`__init__`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/__init__.py) | the aiogram `dispatcher` with its middlewares and routers. Their order matters. The tracing middleware comes first, so its span also covers the FSM read of the chat state |
| [`commands/`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/bot/commands) | one module per command, `/start`, `/wiederholen` (exercises, answers, recalls), `/progress`, `/topics`, `/lesson`, `/reminders`, `/language` and `/reset`, and `lesson_recall` for the lesson recall after a lesson |
| [`__main__`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/__main__.py), [`bootstrap`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/bootstrap.py) | startup. These modules read the configuration, build the stores, set the bot's Telegram profile and start polling |
| [`reminder`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder.py), [`reminder_settings`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder_settings.py) | the reminder process and the reminder interval of each chat |
| [`lesson_settings`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/lesson_settings.py) | the lesson size of each chat |
| [`chat_membership`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/chat_membership.py) | noticing that a learner blocked or unblocked the bot |
| [`flood_wait`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/flood_wait.py) | sending a request to the Bot API again after a flood limit |
| [`pending_buttons`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/pending_buttons.py) | removing inline buttons from older messages when they no longer apply |
| [`feature_flags`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/feature_flags.py) | changing a feature for specific chats |
| [`lesson_recall_limit`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/lesson_recall_limit.py) | the daily limit of lesson recalls for each chat |
| [`l10n`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/l10n.py) | the bot's texts in Russian, English, Turkish and Arabic |
| [`tracing`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/tracing.py) | a span per Telegram update |

### wiederholen.web

`wiederholen.web` is a [Litestar](https://litestar.dev/) app with a JSON API and two static frontends. One is the embeddable `<german-exercise-widget>` (`static/widget.js`). The other is a standalone page built on the widget (`static/app/`). [Web frontend](web-frontend.md) describes both.

### wiederholen.whatsapp

| Module | What it holds |
|---|---|
| [`app`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/app.py) | the Litestar app with the webhook, and `MessageDispatcher`, which handles each message in a background task |
| [`chat`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/chat.py) | `Frontend`, which turns a message into the replies and changes the chat state |
| [`chat_store`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/chat_store.py) | `WhatsAppChatStore`, the state of each chat |
| [`cloud_api`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/cloud_api.py) | the client of the WhatsApp Cloud API |
| [`new_chat_language`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/new_chat_language.py) | the language of a new chat, from the country of its phone number |
| [`texts`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/texts.py) | the texts of the WhatsApp bot in Russian, English, Turkish and Arabic |

[WhatsApp bot](whatsapp.md) describes the frontend.

## Rules

- **`school` doesn't know about frontends.** No module in it imports a frontend, handles chat ids or HTTP, or reads environment variables. The frontends give `school` the data that it needs. The one exception is the cue generator's `__main__`. It is a command-line entry point, and no module imports it.
- **`tutoring` does no I/O.** `Tutor` works on a plain `dict` that it gets from the caller. It never uses Redis, the network or the environment, so its tests need no mocks. Besides the standard library, `tutoring` uses only pydantic (to validate records) and the OpenTelemetry API (which does nothing unless tracing is configured).
- **Frontends don't depend on each other.** Code that two frontends need goes into `school`, or into `wiederholen.tracing` for tracing.
- **AI calls stay in `authoring`.** `authoring` is a sibling of `tutoring`, not a part of it, so the repetition engine never gets a network dependency.

## Processes and state

```mermaid
flowchart LR
    tg((Telegram)) <--> bot
    tg <--> reminder
    browser((Browser)) <--> web
    meta((WhatsApp)) <--> whatsapp
    bot --> records[(student records)]
    bot --> identities[(identities)]
    bot --> fsm[(chat state)]
    reminder --> records
    reminder --> identities
    reminder --> fsm
    web --> records
    web --> identities
    web --> sessions[(web sessions)]
    whatsapp --> records
    whatsapp --> identities
    whatsapp --> chats[(WhatsApp chats)]
    bot -. lookups .-> r2[(R2: illustrations)]
    tg -. fetches images .-> r2
    generator[cue generator] -.-> r2
    generator -.-> ai((Workers AI))
    bot -.-> claude((Anthropic))
```

Dashed lines are optional integrations. The bot only checks whether an illustration exists and sends its public URL to Telegram. Telegram then gets the image from R2 itself. [Configuration](configuration.md) describes how to run and configure each process.

| State | Store | Shared by |
|---|---|---|
| a learner's repetition schedule and progress | `StudentRecordBook` | all frontends |
| which logins belong to which learner | `StudentIdentityStore` | all frontends |
| a Telegram chat's settings (language, topics, reminders) and the exercise that the learner is answering | aiogram's FSM storage | bot and reminder |
| the exercise shown in a web session | `WebSessionStore` | web only |
| a WhatsApp chat's settings (language, topics), its lesson and the exercise that the learner is answering | `WhatsAppChatStore` | WhatsApp only |

State goes into a shared store only if another frontend would need it. A learner's progress is shared, because a learner who practices in Telegram and then logs in on the web should continue from the same point. A chat's language and the message with pending buttons are not shared, because only the bot uses them.

## How an answer is handled

When a learner answers an exercise in Telegram, these steps happen:

1. `TracingMiddleware` opens a span for the update. Then aiogram loads the chat's FSM state, which holds the exercise that the learner saw.
2. The handler resolves the chat to a learner through `StudentIdentityStore`.
3. The handler opens the learner's record with `StudentRecordBook.check_out()` and creates a `Tutor` for it.
4. `Tutor.check_answer()` marks the answer, schedules the pair again and schedules linked topics. It records what happened as span events.
5. The handler replies with the explanation and the next step, a recall or a "next" button.
6. The handler clears the exercise state but keeps the lasting chat state, such as the language and the selected topics (see [Storage and identity](storage.md#chat-state)). Clearing all of the FSM data would reset the settings after every exercise.
7. When the `check_out()` block ends, `StudentRecordBook` saves the record, but only if it changed.

The web app follows the same steps, with three differences:

- An HTTP request takes the place of a Telegram update. Litestar's OpenTelemetry plugin traces it.
- A browser cookie takes the place of a chat id.
- `WebSessionStore` holds the exercise that the learner saw, in place of aiogram's FSM storage.

The WhatsApp bot follows them too. A webhook takes the place of a Telegram update, the phone number takes the place of a chat id, and `WhatsAppChatStore` takes the place of aiogram's FSM storage. The webhook replies to Meta before the message is handled (see [WhatsApp bot](whatsapp.md#how-a-message-is-handled)).

## Decisions

The [ADR index](adr/README.md) has the full list. These ADRs matter most for this page:

- [The repetition engine reports events on the current span](adr/0002-tutoring-events-on-the-current-span.md) (ADR 0002)
- [Separate learners from the ways they log in](adr/0003-separate-accounts-from-logins.md) (ADR 0003)
- [Save a student record only when it changes](adr/0007-save-records-only-when-changed.md) (ADR 0007)
- [Keep the student record separate from chat state](adr/0008-student-record-separate-from-chat-state.md) (ADR 0008)
- [One environment variable per store](adr/0009-one-environment-variable-per-store.md) (ADR 0009)
- [Reminders run as a separate process](adr/0010-reminders-as-a-separate-process.md) (ADR 0010)
