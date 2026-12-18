# Observability

The bot, the reminder and the web app record OpenTelemetry traces. This page describes what they record, what they don't record, and how to add more. The project has no metrics. Logs go to the container's output through Python's `logging`.

Tracing is off until you set an OTLP endpoint. [Configuration](configuration.md#tracing) describes how to enable it.

## What gets traced

Each unit of work has one root span. Redis calls inside it become child spans, and `Tutor` events become span events.

| Span | Process | Attributes |
|---|---|---|
| `telegram.message` | bot | `telegram.chat_id`, `telegram.handled`, `telegram.language`, and `telegram.command` (the first word, such as `/wiederholen`) if the text starts with `/`. For `/start`, also `telegram.start.new_chat`. If a link set up a new chat, also `telegram.start.language`, `telegram.start.topic_groups` if the link selected groups (see below), and `telegram.start.language_offer` if the greeting offered the app language (see [The offer in /start](bot.md#the-offer-in-start)). `exercise.answer_input` for an answer to an exercise (see below). `lesson_recall.finished` after the last translation of a lesson recall. `lesson_recall.too_long` for a translation over the length limit (see [Lesson recall](bot.md#the-states)). `lesson_recall.limit_reached` after the last answer of a lesson that gets no lesson recall because of the daily limit. `telegram.fallback` if no other handler took the message (see [Other messages](bot.md#other-messages)). `telegram.language_offer` if the summary of a lesson offered the app language (see [The delayed offer](bot.md#the-delayed-offer)) |
| `telegram.callback_query` | bot | `telegram.callback_data`, `telegram.handled`, and `telegram.chat_id` and `telegram.language` unless the button belongs to an old message that Telegram no longer returns. `lesson_recall.skipped` for "Skip" in a lesson recall, and `lesson_recall.finished` if it skipped the last sentence |
| `telegram.widget_query` | bot | `telegram.chat_id`, `telegram.handled`. The data of the query isn't recorded, because it holds the learner's answer. `lesson_recall.limit_reached` and `telegram.language_offer` as for `telegram.message` |
| `telegram.my_chat_member` | bot | `telegram.chat_id`, `telegram.handled`, `telegram.language`, `telegram.chat_member.status` (`kicked` when the learner blocks the bot, `member` when they unblock it) |
| `telegram.update` | bot | `telegram.handled` only (any other kind of update) |
| `lesson_recall.generate` | bot (child of `telegram.callback_query`) | `lesson_recall.exercises`, `lesson_recall.wrong_exercises`, and `lesson_recall.sentences` with a `LessonRecallExercise` event for each exercise of the lesson (see below), or `lesson_recall.failure` |
| `lesson_recall.check` | bot (child of `telegram.message`, or of `telegram.callback_query` for "Check again") | `lesson_recall.sentence_topics` (the topics of the exercises that the sentence uses, one or more), and `lesson_recall.verdict` (`correct` or `wrong`) or `lesson_recall.failure`. For a wrong translation, `lesson_recall.corrected` is `true` if the bot showed the correction and `false` if it showed the reference. After a verdict that the learner sees, also `lesson_recall.mistakes` (see below). The `PracticeStreakExtended` and `LessonRecallMistake` events of the answer are on this span, not on the update's span |
| `anthropic.messages.create` | bot (child of `lesson_recall.generate` or `lesson_recall.check`) | made by the Anthropic SDK, a client span for each call to the model, with `gen_ai.*` attributes: the model, `gen_ai.usage.*` token counts with the cache, `gen_ai.response.finish_reasons` and others (see below) |
| `reminder.tick` | reminder | none (one sweep over all chats) |
| `reminder.check_chat` | reminder (child of `reminder.tick`) | `telegram.chat_id`, `reminder.kind` (`usual`, `streak`, `comeback` or `snoozed`, when a reminder is due), `reminder.sent` (the reminder went out), `reminder.bot_blocked` (the learner had blocked the bot, or Telegram refused the message for that reason) |
| an HTTP server span per request | web | the standard HTTP attributes from Litestar's OpenTelemetry plugin, and `client.error.step` and `client.error.status` for `POST /api/client-error` |
| a span per Redis command | all three | from `opentelemetry-instrumentation-redis` |

`telegram.message`, `telegram.callback_query`, `telegram.widget_query` and `telegram.my_chat_member` also have `telegram.user.language_code` if Telegram sent the `language_code` of the sender (see below).

The web widget reports its own failures to `POST /api/client-error`. It sends the step that failed and the HTTP status, if there was a response, so you can query browser-side errors next to the server's traces.

The traces never contain text that a learner typed. A message span records only the command. Callback data is always a value that the bot made itself. It is a button id, sometimes with a topic group id or a reminder interval after it (`__topic_group__:verbs`, `__remind_after__:8`). The traces can contain text from the course. `ExerciseSelected` records the question text.

When code inside a span raises an exception, OpenTelemetry records it on that span. In the reminder, an error in one chat is recorded on that chat's `reminder.check_chat` span. The sweep then logs the error and continues with the next chat.

`telegram.start.topic_groups` has only group ids that the course has. The bot never records the payload itself, because a learner can type any text after `/start`. With `telegram.start.new_chat`, `telegram.start.topic_groups` shows how many new chats came from a page with groups. `telegram.start.language` is the language from the link. A link can carry a language without groups, and groups without a language of the course. So count new chats from links by either attribute. A link with no language and no group of the course leaves neither of them. `telegram.start.language_offer` is the offered language. A tap on the offer has `telegram.callback_data` with the prefix `__start_language__:` and the language. Together they show how often learners take the offer.

`telegram.language_offer` is the language that the summary of a lesson offered. The offer has no button, so a choice in the `/language` menu after it shows that the learner took the offer.

`telegram.user.language_code` is `language_code` of the sender in the Bot API, the IETF tag of the language of the sender's Telegram app, such as `de-at`, in lower case (see [The language of a new chat](bot.md#the-language-of-a-new-chat)). `TracingMiddleware` records it only if it looks like a language tag, because a client can send any text there. With `telegram.language`, it shows how many learners use the bot in a language other than the language of their app. On `telegram.my_chat_member`, it shows the app languages of the learners who block the bot. This includes the app languages that the bot doesn't have.

`telegram.language` is the chat's language, such as `ru` or `en`. A chat that never stored a language gets the default. It lets you compare the learners of different languages, for example in lesson recalls. `TracingMiddleware` reads it from the FSM data after the handler, so after `/language` the span has the new language. This is one more Redis read for each update. A failed read doesn't fail the update, because the handler has already replied. The span then has no language.

The two `lesson_recall.*` spans never contain a sentence, a translation or an explanation. `lesson_recall.failure` is the message of `AIGenerationError`, a fixed text from the code.

The Anthropic SDK makes the `anthropic.messages.create` span of each model call. It follows the OpenTelemetry GenAI conventions, so the code makes no spans or token attributes of its own for these calls. It shows what a lesson recall costs, whether the prompt cache works (`gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`) and how long the model takes. `gen_ai.usage.input_tokens` includes the cached tokens. Honeycomb adds an estimated cost as `io.honeycomb.gen_ai.cost.*`. To get the tokens of a `lesson_recall.*` span, query its child, for example `child.gen_ai.usage.output_tokens`. The span never has the content of a request or a reply, because `load_anthropic_client()` sets `content_mode` to `metadata_only` in code, and the client then ignores the `ANTHROPIC_OPEN_TELEMETRY_*` variables. The client also doesn't send the trace context to Anthropic, because no service of the project receives these requests. Two other ways weren't chosen. Own spans with `gen_ai.*` attributes would repeat the SDK's span. The `anthropicusage` receiver of the collector would need a custom collector build and an Admin API key on the server, and it gives only the usage of the whole organization by day, which the Anthropic Console already shows.

`lesson_recall.finished` and `lesson_recall.generate` show how many learners stay to the end of a lesson recall. Divide the number of updates with `lesson_recall.finished` by the number of `lesson_recall.generate` spans without `lesson_recall.failure`.

`exercise.answer_input` shows how the learner answered an exercise. It is `option` when the answer is one of the options that the bot showed, `typed_over_options` when the bot showed options but the learner typed other text, and `typed` when the exercise has no options. An answer on a word-order card comes as `telegram.widget_query` and has no such attribute. The bot compares the answer with the options and records only the result, never the text. With `is_correct` of `ExerciseAnswered`, it shows whether new learners give wrong answers because they don't use the options, or because the exercises are too hard for them.

`lesson_recall.limit_reached` shows how often learners reach the daily limit. If many learners reach it, the limit is too low for them.

`lesson_recall.too_long` shows how often learners write more than the length limit allows. If it happens often, the limit is too low or the sentences are too long.

A successful `lesson_recall.generate` has a `LessonRecallExercise` event for each exercise of the lesson, in the lesson's order. Its attributes are `word`, `topic`, `used` (a sentence of the task uses the exercise) and `answered_wrong` (the learner answered the exercise wrong in the lesson). `used` comes from the sentences that the bot keeps, not from the model's list of left-out exercises. Each exercise is an event of its own, so a query can group by `topic` and count the events with `used` false. Compare this share before and after a change of the guide. A high share isn't always a problem, because the guide tells the model to leave out an exercise whose form the task can't show. With `answered_wrong`, the events show if the model uses the learner's weak points first, as the guide says.

`lesson_recall.sentence_topics` and `lesson_recall.verdict` on `lesson_recall.check` show the wrong translations by topic. The attribute is a list, so group by it as a whole. A sentence usually uses one exercise. If a topic gets many more wrong verdicts than the others, compare its sentences and the guide's rules for it.

`lesson_recall.corrected` shows how often a wrong translation gets the reference instead of a correction. If this happens often, the guide's rule for the correction doesn't work well.

`lesson_recall.mistakes` is the number of mistakes that the check listed, each as a pair of a word and a topic (see [AI-generated content](authoring.md#lesson-recalls)). It is set only for a result that the learner sees, also when it is 0. `Tutor` reports a `LessonRecallMistake` event for each of them (see [Events from the repetition engine](#events-from-the-repetition-engine)). The events show which mistakes introduced a new pair (see [Repetition schedule](repetition-schedule.md#mistakes-in-a-lesson-recall)). If the bot can't open the student record for them, the span gets the exception instead of the events, and the learner still gets the verdict.

`telegram.handled` is `false` when no handler matched the update. For a button press, this means that the learner got no reply. A message from the learner always has a handler, because the fallback takes it if no other handler does. Service messages and some other kinds, such as a location, still get `false`. Some updates need no reply, but they also get `false`. An edited message is one example. It gets a `telegram.message` span too, so the span name doesn't separate the two cases. A handler that raises an exception leaves the attribute unset.

`telegram.fallback` marks the messages that only the fallback took (see [Other messages](bot.md#other-messages)). It shows how often learners write to the bot outside an exercise, and with the following spans of the chat, what they do next.

A `telegram.flood_wait` event marks a wait after a flood limit of the Bot API (see [Flood limits](bot.md#flood-limits)). Its attributes are `telegram.method`, such as `sendMessage`, and `telegram.retry_after`, the wait in seconds. Count the events to see how often the bot reaches the limit. In the reminder, the event is on `reminder.check_chat`. A wait outside a span, such as one of `getUpdates` while polling, has no event.

### Events from the repetition engine

`Tutor`, the repetition engine, adds span events to the current span. In the bot this is the update's span. In the web app it is the request's span.

| Event | When | Attributes |
|---|---|---|
| `ExerciseSelected` | `next_exercise()` takes an exercise from the lesson | `word`, `topic`, `question` (the question text from the course), `is_new` (the learner never answered this pair), `level` (the level key of the exercise, see [Repetition schedule](repetition-schedule.md#picking-the-next-exercise). It is not set for an exercise without a level) |
| `ExerciseAnswered` | every `check_answer()` | `word`, `topic`, `is_correct`, `is_new`, `recall_mode` (`none`, `optional`, `required`), `prev_repetition_interval` (not set on a pair's first answer), `next_repetition_interval`, `level` (as in `ExerciseSelected`, from the exercise in the course) |
| `TopicUnlocked` | `Tutor` schedules a linked topic for a word (see [Course format](course-format.md#linking-topics)) | `source_topic`, `dependent_topic`, `via` (`chain` or `gate`) |
| `NoExerciseAvailable` | `next_exercise()` finds nothing to show | `reason` (`daily_cap_reached` when only new words are left and today's limit is used up, otherwise `nothing_available`) |
| `StreakExtended` | a finished lesson adds a day to the streak or starts a new one (see [Repetition schedule](repetition-schedule.md#streak)) | `days`, the new length. It is 1 for a new streak |
| `StreakBroken` | the first finished lesson after a break of more than 36 hours | `days`, the length of the lost streak |
| `PracticeStreakExtended` | the first answered sentence of a lesson recall in a day of the streak (see [Repetition schedule](repetition-schedule.md#streak-with-practice)) | `days`, the new length of the streak with practice |
| `PracticeStreakBroken` | a finished lesson starts a new day of the streak, and the closed day resets the streak with practice. Or the lesson starts a new streak after a break. Not for a streak with practice of 0 days | `days`, the length of the lost streak with practice |
| `LessonStarted` | `next_exercise()` starts a new lesson (see [Repetition schedule](repetition-schedule.md#lessons)) | `size`, the number of exercises in the lesson |
| `LessonFinished` | the answer to the last exercise of a lesson | `size`, the number of exercises in the lesson, and `correct`, the number of correct answers in it. `size` is smaller than in `LessonStarted` if the lesson skipped exercises that the course no longer has |
| `RecallRequested` | `request_recall()` picks a recall, also after "Try again" (see [Course format](course-format.md#recalls)) | `word`, `topic`, `question` (the text of the recall), `recall_mode` (the mode of the answer's `ExerciseAnswered`), `attempt` (1 for the first recall after an answer, 2 or more after "Try again"). `recall_mode` and `attempt` are not set if the learner answered another exercise in the other frontend after the recall (see [Repetition schedule](repetition-schedule.md#recalls)) |
| `RecallAnswered` | every `check_recall()` | `word`, `topic`, `question`, `is_correct`, `recall_mode`, `attempt`. `recall_mode` and `attempt` are not set in the same case |
| `LessonRecallMistake` | `record_lesson_recall_mistakes()`, once for each mistake that the check of a lesson recall translation listed | `in_course` (the topic groups that the learner selected have an exercise of the pair), `introduced` (the learner had answered the pair before), `introduces` (the mistake introduced the pair), `word` (only if the course has the word) and `topic` (only if the course has the topic) |

A word or a topic of a `LessonRecallMistake` that the course doesn't have can come from the learner's translation, so the event leaves it out. Here the course is restricted to the topic groups that the learner selected in `/topics`. An event with `in_course` false has one of these sets of attributes:

- `word` and `topic`. The course has the word and the topic, but not as a pair.
- Only `word`. The course has no such topic, or the learner deselected its group. Otherwise the guide probably names the topic differently from `exercises.yaml`.
- Only `topic`. The model wrote the word in a form other than that of the exercises, for example a Partizip instead of the infinitive. Or the course doesn't have the word, for example a verb that the learner used on their own. The traces can't tell these two causes apart, so check them by hand before you change the guide.
- Neither. The course has neither the word nor the topic.

`ExerciseSelected` records the exercise that `Tutor` took from the lesson. To find where a learner stopped, look for their last `ExerciseSelected` without an `ExerciseAnswered` after it.



The recall events give two measures:

- **How often learners tap "Drill" after a right answer.** Divide the number of `RecallRequested` events where `recall_mode` is `optional` and `attempt` is 1 by the number of `ExerciseAnswered` events where `recall_mode` is `optional`.
- **The share of right recall answers at the first attempt.** Take the `RecallAnswered` events where `attempt` is 1, and find the share of them where `is_correct` is true.

### What isn't traced

- **Outgoing HTTP calls.** The instrumentation covers only Redis and incoming web requests. Calls to the Telegram Bot API, R2 and Workers AI have no spans of their own. The time spent in them appears as a gap inside the parent span. Calls to Anthropic are the exception, because the Anthropic SDK traces them (see above).
- **The cue generator.** It doesn't call `configure_tracing()`.
- **Bot startup.** The bot sets its commands and profile before polling starts, outside any span.

## How tracing is set up

[`wiederholen.tracing`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/tracing.py) holds the setup that all three processes share:

- **`configure_tracing()`** installs a `TracerProvider` that exports over OTLP/HTTP. If neither `OTEL_EXPORTER_OTLP_ENDPOINT` nor `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` is set, it does nothing. The code adds only `service.version`, from the `APP_VERSION` variable that the published image sets. The service name and the other attributes come from `OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES`.
- **`instrument_redis()`** patches the Redis client globally, so every store's commands are traced without changes at the call sites. A second call only logs a warning.
- **`default_tracer`** is created at import time. Until a provider is installed, it makes no-op spans. After `configure_tracing()` installs a provider, it records spans.

The `main()` functions of the bot, the reminder and the web app call `configure_tracing()` and `instrument_redis()`. Nothing calls them at import time, so an import, for example in tests, never configures export.

An earlier version had a fallback service name in the code. It was removed because a process without its `OTEL_*` variables then appeared under another process's name. Without a fallback, such a process appears as `unknown_service`, which is easy to notice.

### Root spans per process

Each process opens its own root spans:

- **Bot.** [`TracingMiddleware`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/tracing.py) opens a span per update.
- **Reminder.** [`reminder.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder.py) opens its spans directly. It opens `reminder.tick` for each sweep and `reminder.check_chat` for each chat.
- **Web.** `create_app()` registers Litestar's `OpenTelemetryPlugin`, which opens a span per request.

Without these root spans, every Redis call would be a root span of its own.

> **Register `TracingMiddleware` before aiogram's FSM middleware.** The FSM middleware reads the chat's state from Redis before aiogram routes the update. Middlewares wrap each other in registration order. If tracing comes second, that Redis read appears as a separate root span instead of part of the update's span. For this reason, [`wiederholen/bot/__init__.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/__init__.py) creates the dispatcher with `Dispatcher(disable_fsm=True)`. This stops aiogram from registering its FSM middleware itself. The code then registers both middlewares on `dispatcher.update`, tracing first and `dispatcher.fsm` second.

### How `Tutor` emits events

[`wiederholen.school.tutoring.events`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/tutoring/events.py) defines the events as frozen dataclasses. `emit(event)` adds an event to `trace.get_current_span()` and names it after the dataclass. First, `_to_otel_attributes()` converts the dataclass fields to span attributes. It replaces enum values with their `.value` and omits `None` fields, because neither is a valid attribute value.

`Tutor` adds events to the span instead of returning them, and the events are dataclasses instead of dict literals. [ADR 0002](adr/0002-tutoring-events-on-the-current-span.md) explains both choices.

Because of `emit()`, `tutoring` depends on the OpenTelemetry API, but not on the SDK. Without a configured provider, the API does nothing, so `Tutor`'s tests need no tracing setup.

The events are internal to `tutoring`. The package exports only `RecallMode`, because the bot needs it for its recall flow.

## Adding a span or attribute

- **Get the tracer from `wiederholen.tracing`** and call `default_tracer.start_as_current_span(...)`. Don't create a tracer of your own. With one tracer, all the project's spans have the same instrumentation scope.
- **Name spans `area.action`**, like `reminder.check_chat`. Put attributes in a namespace, such as `telegram.*`, `reminder.*` or `client.error.*`.
- **Prefer an attribute on the current span** (`trace.get_current_span().set_attribute(...)`) to a new span when you only record a fact. `/api/client-error` does this.
- **For a decision that `Tutor` makes, add an event.** Make it a frozen dataclass in `events.py`. Emit it with `emit()` at the point where `Tutor` makes the decision.
- **Never record text that a learner typed.**
- **Test it** with the `tracer` and `exporter` fixtures (see [Testing](#testing)). Check the span's attributes or events.

## Testing

- **Tests export nothing.** `tests/plugins/tracing.py::pytest_configure` sets `OTEL_SDK_DISABLED=true` for the whole session. Tests run in the `bot` service (`docker compose run --rm bot pytest`) and get its environment. Without this setting, a test run would send spans to any OTLP endpoint in that environment.
- **Tests check span content with an in-memory exporter.** The shared `tracer` and `exporter` fixtures build a recording `TracerProvider` with an `InMemorySpanExporter`. They enable the SDK again for that provider only. `tests/bot/test_tracing.py` uses them for `TracingMiddleware`. `tests/school/tutoring/test_tutoring_events.py` uses them for the events. It runs `check_answer()` or `next_exercise()` inside `tracer.start_as_current_span(...)` and reads `span.events`.
- **Tests never use the global provider.** `trace.set_tracer_provider()` works only once per process and silently ignores later calls, so tests create their providers directly. `tests/test_tracing.py` tests `configure_tracing()` and `instrument_redis()` themselves.

## Local setup

To send traces from a local run, put the `OTEL_*` variables in a gitignored `compose.override.yaml` next to `compose.yaml` (see [Contributing](https://github.com/pauk-slon/immer-wiederholen/blob/main/CONTRIBUTING.md#setup)). Compose merges `environment` per service, so each of `bot`, `reminder` and `web` needs its own block with its own `OTEL_SERVICE_NAME`.

Compose accepts a stray `=` in a key, like `OTEL_RESOURCE_ATTRIBUTES=: ...`, without an error. The `=` silently becomes part of the value. For `OTEL_RESOURCE_ATTRIBUTES`, OpenTelemetry then logs an `invalid key` warning. `docker compose config` shows the values that the variables actually get.

## Decisions

- [The repetition engine reports events on the current span](adr/0002-tutoring-events-on-the-current-span.md) (ADR 0002)
