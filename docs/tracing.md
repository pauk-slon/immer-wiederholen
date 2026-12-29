# Observability

The bot, the reminder and the web app record OpenTelemetry traces. This page describes what they record, what they don't record, and how to add more. The project has no metrics. Logs go to the container's output through Python's `logging`.

Tracing is off until you set an OTLP endpoint. [Configuration](configuration.md#tracing) describes how to enable it.

## What gets traced

Each unit of work has one root span. Redis calls inside it become child spans, and `Tutor` events become span events.

| Span | Process | Attributes |
|---|---|---|
| `telegram.message` | bot | `telegram.chat_id`, `telegram.handled`, `telegram.language`, and `telegram.command` (the first word, such as `/wiederholen`) if the text starts with `/`. When they apply, also `telegram.start.*`, `exercise.answer_input`, `lesson_recall.finished`, `lesson_recall.too_long`, `lesson_recall.limit_reached`, `telegram.fallback` and `telegram.language_offer`. The paragraphs below the table describe them |
| `telegram.callback_query` | bot | `telegram.callback_data`, `telegram.handled`, and `telegram.chat_id` and `telegram.language` unless the button belongs to an old message that Telegram no longer returns. `lesson_recall.skipped` and `lesson_recall.sentence_topics` for "I don't know" in a lesson recall, and `lesson_recall.finished` if the sentence was the last one |
| `telegram.widget_query` | bot | `telegram.chat_id`, `telegram.handled`. The data of the query isn't recorded, because it holds the learner's answer. `lesson_recall.limit_reached` and `telegram.language_offer` as for `telegram.message` |
| `telegram.my_chat_member` | bot | `telegram.chat_id`, `telegram.handled`, `telegram.language`, `telegram.chat_member.status` (`kicked` when the learner blocks the bot, `member` when they unblock it) |
| `telegram.update` | bot | `telegram.handled` only (any other kind of update) |
| `lesson_recall.generate` | bot (child of `telegram.callback_query`) | `lesson_recall.exercises`, `lesson_recall.wrong_exercises`, `lesson_recall.first_answer_exercises`, and `lesson_recall.sentences` with a `LessonRecallExercise` event for each exercise of the lesson (see below), or `lesson_recall.failure` |
| `lesson_recall.check` | bot (child of `telegram.message`, or of `telegram.callback_query` for "Check again") | `lesson_recall.sentence_topics` (the topics of the exercises that the sentence uses, one or more), and `lesson_recall.verdict` (`correct` or `wrong`) or `lesson_recall.failure`. For a wrong translation, `lesson_recall.corrected` is `true` if the bot showed the correction and `false` if it showed the reference. If the completion differs from the answer in more than case and punctuation, `lesson_recall.completed` is `true` if the bot showed it and `false` if it changed or moved a word of the answer. After a verdict that the learner sees, also `lesson_recall.mistakes` (see below). The `PracticeStreakExtended` and `LessonRecallMistake` events of the answer are on this span, not on the update's span |
| `anthropic.messages.create` | bot (child of `lesson_recall.generate` or `lesson_recall.check`) | made by the Anthropic SDK, a client span for each call to the model, with `gen_ai.*` attributes: the model, `gen_ai.usage.*` token counts with the cache, `gen_ai.response.finish_reasons` and others (see below) |
| `reminder.tick` | reminder | none (one sweep over all chats) |
| `reminder.check_chat` | reminder (child of `reminder.tick`) | `telegram.chat_id`, `reminder.kind` (`usual`, `streak`, `comeback` or `snoozed`, when a reminder is due), `reminder.sent` (the reminder went out), `reminder.bot_blocked` (the learner had blocked the bot, or Telegram refused the message for that reason) |
| an HTTP server span per request | web | the standard HTTP attributes from Litestar's OpenTelemetry plugin, and `client.error.step` and `client.error.status` for `POST /api/client-error` (see [Error reports](web-frontend.md#error-reports)) |
| a span per Redis command | all three | from `opentelemetry-instrumentation-redis` |

`telegram.message`, `telegram.callback_query`, `telegram.widget_query` and `telegram.my_chat_member` also have `telegram.user.language_code` if Telegram sent the `language_code` of the sender (see below).

The traces never contain text that a learner typed. A message span records only the command. Callback data is always a value that the bot made itself. It is a button id, sometimes with a topic group id or a reminder interval after it (`__topic_group__:verbs`, `__remind_after__:8`). The traces can contain text from the course. `ExerciseSelected` records the question text.

When code inside a span raises an exception, OpenTelemetry records it on that span. In the reminder, an error in one chat is recorded on that chat's `reminder.check_chat` span. The sweep then logs the error and continues with the next chat.

[Reading the traces](#reading-the-traces) shows how to answer common questions with these attributes.

### Attributes of the bot

`telegram.handled` is `false` when no handler matched the update. For a button press, this means that the learner got no reply. A message from the learner always has a handler, because the fallback takes it if no other handler does. Service messages and some other kinds, such as a location, still get `false`. Some updates need no reply, but they also get `false`. An edited message is one example. It gets a `telegram.message` span too, so the span name doesn't separate the two cases. A handler that raises an exception leaves the attribute unset.

`telegram.fallback` marks the messages that only the fallback took (see [Other messages](bot.md#other-messages)).

`telegram.language` is the chat's language, such as `ru` or `en`. A chat that never stored a language gets the default. `TracingMiddleware` reads it from the FSM data after the handler, so after `/language` the span has the new language. This is one more Redis read for each update. A failed read doesn't fail the update, because the handler has already replied. The span then has no language.

`telegram.user.language_code` is `language_code` of the sender in the Bot API, the IETF tag of the language of the sender's Telegram app, such as `de-at`, in lower case (see [The language of a new chat](bot.md#the-language-of-a-new-chat)). `TracingMiddleware` records it only if it looks like a language tag, because a client can send any text there.

`/start` sets `telegram.start.new_chat`. If a link set up a new chat, it also sets `telegram.start.language`, `telegram.start.topic_groups` if the link selected groups, and `telegram.start.language_offer` if the greeting offered the app language (see [The offer in /start](bot.md#the-offer-in-start)). `telegram.start.language` is the language from the link. `telegram.start.topic_groups` has only group ids that the course has. The bot never records the payload itself, because a learner can type any text after `/start`. `telegram.start.language_offer` is the offered language. A tap on the offer has `telegram.callback_data` with the prefix `__start_language__:` and the language.

`telegram.language_offer` is the language that the summary of a lesson offered (see [The delayed offer](bot.md#the-delayed-offer)).

`exercise.answer_input` shows how the learner answered an exercise. It is `option` when the answer is one of the options that the bot showed, `typed_over_options` when the bot showed options but the learner typed other text, and `typed` when the exercise has no options. An answer on a word-order card comes as `telegram.widget_query` and has no such attribute. The bot compares the answer with the options and records only the result, never the text.

A `telegram.flood_wait` event marks a wait after a flood limit of the Bot API (see [Flood limits](bot.md#flood-limits)). Its attributes are `telegram.method`, such as `sendMessage`, and `telegram.retry_after`, the wait in seconds. In the reminder, the event is on `reminder.check_chat`. A wait outside a span, such as one of `getUpdates` while polling, has no event.

### Attributes of lesson recalls

The `lesson_recall.*` spans and attributes never contain a sentence, a translation or an explanation. `lesson_recall.failure` is the message of `AIGenerationError`, a fixed text from the code.

`lesson_recall.finished` marks the last translation of a lesson recall, or "I don't know" on its last sentence. `lesson_recall.limit_reached` marks the last answer of a lesson that gets no lesson recall because of the daily limit of lesson recalls. `lesson_recall.too_long` marks a translation over the length limit (see [Lesson recall](bot.md#the-states)). `lesson_recall.skipped` has the name of the earlier "Skip" button. The name stays, so the data before and after the new label can be compared.

`lesson_recall.sentence_topics` on `lesson_recall.check` lists the topics of the exercises that the sentence uses. A sentence usually uses one exercise. "I don't know" records the same list on the update's span. `lesson_recall.corrected` is `true` if the bot showed the correction of a wrong translation and `false` if it showed the reference.

`lesson_recall.mistakes` is the number of mistakes that the check listed, each as a pair of a word and a topic (see [AI-generated content](authoring.md#lesson-recalls)). It is set only for a result that the learner sees, also when it is 0. `Tutor` reports a `LessonRecallMistake` event for each of them (see [Events from the repetition engine](#events-from-the-repetition-engine)). If the bot can't open the student record for them, the span gets the exception instead of the events, and the learner still gets the verdict.

A successful `lesson_recall.generate` has a `LessonRecallExercise` event for each exercise of the lesson, in the lesson's order. Its attributes are `word`, `topic`, `used` (a sentence of the task uses the exercise), `answered_wrong` (the learner answered the exercise wrong in the lesson) and `first_answer` (the learner gave the first answer to the pair in the course in this lesson). The span counts the two marks as `lesson_recall.wrong_exercises` and `lesson_recall.first_answer_exercises`. `used` comes from the sentences that the bot keeps, not from the model's list of left-out exercises.

### Model calls

The Anthropic SDK makes the `anthropic.messages.create` span of each model call. It follows the OpenTelemetry GenAI conventions, so the code makes no spans or token attributes of its own for these calls. `gen_ai.usage.input_tokens` includes the cached tokens. A backend can add more. For example, Honeycomb adds an estimated cost as `io.honeycomb.gen_ai.cost.*`.

The span never has the content of a request or a reply, because `load_anthropic_client()` sets `content_mode` to `metadata_only` in code, and the client then ignores the `ANTHROPIC_OPEN_TELEMETRY_*` variables. The client also doesn't send the trace context to Anthropic, because no service of the project receives these requests.

Two other ways weren't chosen. Own spans with `gen_ai.*` attributes would repeat the SDK's span. The `anthropicusage` receiver of the collector would need a custom collector build and an Admin API key on the server, and it gives only the usage of the whole organization by day, which the Anthropic Console already shows.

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
| `LessonStarted` | `next_exercise()` starts a new lesson (see [Repetition schedule](repetition-schedule.md#lessons)) | `size` (the number of exercises in the lesson), `new_word_limit` (today's limit on new words, grants included), `review_words` (the number of review words, see [Repetition schedule](repetition-schedule.md#the-daily-limit-on-new-words)) |
| `LessonFinished` | the answer to the last exercise of a lesson | `size`, the number of exercises in the lesson, `correct`, the number of correct answers in it, and `new`, the number of answers that were the first ones to their pairs. `size` is smaller than in `LessonStarted` if the lesson skipped exercises that the course no longer has |
| `RecallRequested` | `request_recall()` picks a recall, also after "Try again" (see [Course format](course-format.md#recalls)) | `word`, `topic`, `question` (the text of the recall), `recall_mode` (the mode of the answer's `ExerciseAnswered`), `attempt` (1 for the first recall after an answer, 2 or more after "Try again"). `recall_mode` and `attempt` are not set if the learner answered another exercise in the other frontend after the recall (see [Repetition schedule](repetition-schedule.md#recalls)) |
| `RecallAnswered` | every `check_recall()` | `word`, `topic`, `question`, `is_correct`, `recall_mode`, `attempt`. `recall_mode` and `attempt` are not set in the same case |
| `LessonRecallMistake` | `record_lesson_recall_mistakes()`, once for each mistake that the check of a lesson recall translation listed | `in_course` (the topic groups that the learner selected have an exercise of the pair), `introduced` (the learner had answered the pair before), `introduces` (the mistake introduced the pair), `word` (only if the course has the word) and `topic` (only if the course has the topic) |

A word or a topic of a `LessonRecallMistake` that the course doesn't have can come from the learner's translation, so the event leaves it out. Here the course is restricted to the topic groups that the learner selected in `/topics`. An event with `in_course` false has one of these sets of attributes:

- `word` and `topic`. The course has the word and the topic, but not as a pair.
- Only `word`. The course has no such topic, or the learner deselected its group. Otherwise the guide probably names the topic differently from the `topic` field of the exercises.
- Only `topic`. The model wrote the word in a form other than that of the exercises, for example a Partizip instead of the infinitive. Or the course doesn't have the word, for example a verb that the learner used on their own. The traces can't tell these two causes apart, so check them by hand before you change the guide.
- Neither. The course has neither the word nor the topic.

### What isn't traced

- **Outgoing HTTP calls.** The instrumentation covers only Redis and incoming web requests. Calls to the Telegram Bot API, R2 and Workers AI have no spans of their own. The time spent in them appears as a gap inside the parent span. Calls to Anthropic are the exception, because the Anthropic SDK traces them (see above).
- **The cue generator.** It doesn't call `configure_tracing()`.
- **Bot startup.** The bot sets its commands and profile before polling starts, outside any span.

## Reading the traces

These queries answer common questions. They work with any backend that can filter and count spans and span events.

### Learners and languages

- **How many new chats came from a link.** Count the spans with `telegram.start.new_chat` and either `telegram.start.language` or `telegram.start.topic_groups`. A link can carry a language without groups, and groups without a language of the course. A link with no language and no group of the course leaves neither attribute.
- **How many new chats came from a page with groups.** Count the spans with `telegram.start.new_chat` and `telegram.start.topic_groups`.
- **How often learners take the offer of the app language.** For the offer in `/start`, compare the spans with `telegram.start.language_offer` with the taps whose `telegram.callback_data` starts with `__start_language__:`. The delayed offer has no button. So look for a choice in the `/language` menu after a span with `telegram.language_offer`.
- **How many learners use the bot in a language other than the language of their app.** Compare `telegram.language` with `telegram.user.language_code`.
- **Which app languages the learners who block the bot have.** Group the `telegram.my_chat_member` spans with the status `kicked` by `telegram.user.language_code`. This includes the app languages that the bot doesn't have.
- **How often learners write outside an exercise.** Count the spans with `telegram.fallback`. The following spans of the chat show what the learners do next.
- **How often the bot reaches a flood limit.** Count the `telegram.flood_wait` events.

### Exercises and recalls

- **Where a learner stopped.** Find the learner's last `ExerciseSelected` without an `ExerciseAnswered` after it.
- **Why new learners give wrong answers.** Compare `exercise.answer_input` with `is_correct` of `ExerciseAnswered`. Many wrong `typed_over_options` answers mean that the learners don't use the options. Many wrong `option` answers mean that the exercises are too hard.
- **How often learners tap "Drill" after a right answer.** Divide the number of `RecallRequested` events where `recall_mode` is `optional` and `attempt` is 1 by the number of `ExerciseAnswered` events where `recall_mode` is `optional`.
- **The share of right recall answers at the first attempt.** Take the `RecallAnswered` events where `attempt` is 1, and find the share of them where `is_correct` is true.

### Lesson recalls

Group by `telegram.language` to compare the learners of different languages.

- **How many learners stay to the end of a lesson recall.** Divide the number of updates with `lesson_recall.finished` by the number of `lesson_recall.generate` spans without `lesson_recall.failure`.
- **On which topics learners don't know the translation.** Group the `telegram.callback_query` spans with `lesson_recall.skipped` by `lesson_recall.sentence_topics`, and compare them with the `lesson_recall.check` spans of the same topics. A learner who chose the right form among the options in the lesson may still not build it in a sentence.
- **How often learners skip a lesson recall.** Divide the number of taps whose `telegram.callback_data` is `__skip_lesson_recall__` by the number of taps on `__lesson_recall__` and `__skip_lesson_recall__` together. If almost every learner skips it, the mistakes of most lessons get no practice (see [Lesson recall](bot.md#lesson-recall)). `lesson_recall.skipped` doesn't count here, because it marks a skipped sentence, not a skipped lesson recall.
- **Whether the daily limit of lesson recalls is too low.** Count the spans with `lesson_recall.limit_reached`. If many learners reach the limit, it is too low for them.
- **Whether the length limit of a translation is too low.** Count the spans with `lesson_recall.too_long`. If it happens often, the limit is too low or the sentences are too long.
- **Which exercises the model leaves out.** Group the `LessonRecallExercise` events by `topic` and count the events with `used` false. Compare this share before and after a change of the guide. A high share isn't always a problem, because the guide tells the model to leave out an exercise whose form the task can't show.
- **Whether the model uses first the exercises that the guide puts first.** Compare `used` with `answered_wrong` and `first_answer` in the `LessonRecallExercise` events.
- **Which topics get wrong translations.** Group `lesson_recall.check` by `lesson_recall.sentence_topics` and `lesson_recall.verdict`. The attribute is a list, so group by it as a whole. If a topic gets many more wrong verdicts than the others, compare its sentences and the guide's rules for it.
- **Whether the rule for the correction works.** Count the wrong translations with `lesson_recall.corrected` false. If there are many, the guide's rule for the correction doesn't work well.
- **Whether the completion works.** Count the right translations with `lesson_recall.completed`. Many with `false` mean that the model changes the learner's words. A high share of right translations with `true` means that the guide's rule is too wide, and learners rarely see a plain right answer.
- **Which mistakes introduced a new pair.** Look at the `LessonRecallMistake` events with `introduces` true. The events with `in_course` false show where the guide and the course disagree (see [Events from the repetition engine](#events-from-the-repetition-engine)).
- **What a lesson recall costs and whether the prompt cache works.** Query the child `anthropic.messages.create` span of a `lesson_recall.*` span, for example `child.gen_ai.usage.output_tokens`, and `gen_ai.usage.cache_read.input_tokens` and `gen_ai.usage.cache_write.input_tokens`.

## How tracing is set up

[`wiederholen.tracing`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/tracing.py) holds the setup that all three processes share:

- **`configure_tracing()`** installs a `TracerProvider` that exports over OTLP/HTTP. If neither `OTEL_EXPORTER_OTLP_ENDPOINT` nor `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` is set, it does nothing. The code adds only `service.version`, from the `APP_VERSION` variable that the published image sets. The service name and the other attributes come from `OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES`.
- **`instrument_redis()`** patches the Redis client globally, so every store's commands are traced without changes at the call sites. A second call only logs a warning.
- **`default_tracer`** is created at import time. Until a provider is installed, it makes no-op spans. After `configure_tracing()` installs a provider, it records spans.

The `main()` functions of the bot, the reminder and the web app call `configure_tracing()` and `instrument_redis()`. Nothing calls them at import time, so an import, for example in tests, never configures export.

The code has no fallback service name. A process without its `OTEL_*` variables appears as `unknown_service`, which is easy to notice. With a fallback, it would appear under the name of another process.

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
