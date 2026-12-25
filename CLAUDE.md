# immer-wiederholen

Telegram bot for practicing German with multiple choice questions (aiogram, Python), with a web app and a WhatsApp bot as two more frontends. Exercises and topic relations are loaded at startup from the directory set by `COURSE_PATH` env var (default: `data`) — `{COURSE_PATH}/exercises.yaml`, `{COURSE_PATH}/topics.yaml` (areas, topic groups and topic settings) and `{COURSE_PATH}/course.yaml` (the languages of the course), all required. Bot commands: `/start`, `/wiederholen` (show a exercise with answer options), `/progress` (an estimate of the learner's level in each topic group, today's answers, the streak and the streak with practice), `/language` (a menu of the course's languages, see `docs/bot.md`), `/lesson` (3, 5 or 7 exercises per lesson, see `docs/bot.md`), `/reminders` (how long after the last answer to send a reminder, or turn reminders off — see `docs/bot.md`), `/topics` (choose which topic groups exercises come from, see `docs/bot.md`), `/reset` (after an inline confirm/cancel prompt, wipe the repetition schedule and today's answer stats and end the current lesson).

The course format (`exercises.yaml`, `topics.yaml`, `course.yaml`, `bot.yaml`, `lesson_recall.md`, every exercise field, area setting, topic group setting and topic setting) is documented for course authors in `docs/course-format.md` — read it before changing `wiederholen.school.curriculum`'s fields or loading, and update it (plus `demo/`, which `tests/school/test_demo_course.py` checks still uses every field and setting) along with any format change. `demo/` is the default local course (`compose.yaml` sets `COURSE_PATH: ${COURSE_PATH:-demo}`); the real content lives in a separate private repo, bind-mounted to the gitignored `data/` with `COURSE_PATH: data` in `compose.override.yaml`. The code's own default stays `data`, which is what production relies on.

Every environment variable, the processes, and the optional integrations (Anthropic, R2/Workers AI, OpenTelemetry, feature flags) are documented for operators in `docs/configuration.md` — update it along with any new or renamed env var.

Why significant decisions were made is in `docs/adr/` (index: `docs/adr/README.md`) — check it before reversing a design choice. A new decision with real alternatives gets its own ADR in the same pull request; ADRs are never rewritten, only superseded, except that the ADR of a decision that turned out to be cheap to reverse is deleted when the decision changes.

`docs/` is also built into a site with Zensical (`zensical.toml`, see the Documentation section of `CONTRIBUTING.md`): a new page needs a `nav` entry there, links leaving `docs/` must be GitHub URLs, and `zensical build --strict` must pass.

`docs/glossary.md` defines the terms of the docs (use them, one term per thing), and `docs/common-changes.md` lists the steps of changes that touch several places, such as a new language of the bot or a new chat setting: update it when those steps change.

## Key modules

The package map, the dependency rules between `wiederholen.school`, `wiederholen.bot`, `wiederholen.web`, `wiederholen.whatsapp` and `wiederholen.tracing`, the processes, and where each piece of state lives are in `docs/architecture.md` — read it before adding a module or making one package import another. The rules that matter most: `school` never imports a frontend or reads env vars (the cue generator's `__main__` excepted); `tutoring` does no I/O; the frontends (`bot`, `web`, `whatsapp`) never import each other, and code two of them need goes into `school` (e.g. `school.topic_selection`). Every `wiederholen.bot` handler resolves the `StudentID` it addresses `StudentRecordBook` with via `StudentIdentityStore` (see `docs/storage.md`), never from the chat directly.

## Repetition schedule

Spaced-repetition scheduling — `Tutor`/`StudentRecord`/`Lesson`, `SelectablePairs` word/topic selection, lessons, repeat-avoidance, the daily new-word cap, chains/gates in `topics.yaml`, `/progress`'s numbers and levels and the streak — is documented in full in `docs/repetition-schedule.md`. Read it before touching `wiederholen.school.tutoring.session`/`selection`/`student_record`/`ability` or `wiederholen.school.curriculum.Course`'s chain/gate loading. The rules that matter most:

- The schedule is per `(word, topic)` pair; the daily new-word limit is per *word*.
- A first or wrong answer sets the interval to 0 and makes the pair due again today; don't make it 1.
- `_schedule_linked_pair()` only creates entries for pairs that have none — never move an existing entry (mutual chains would loop). The entry is due the next day, not today (#413): a linked topic on the same day is answered from short-term memory.
- `Tutor` never touches a raw schedule entry: read with `get_repetition_interval()`, write with `schedule_pair()`. `StudentRecord` stays course-agnostic.
- `is_new` and the previous interval come from `record_mark()`'s return value, never a separate lookup after it.
- `next_exercise()` takes exercises from a lesson (`LESSON_SIZE` 1 for the web app, the chat's `/lesson` choice of 3, 5 or 7 for the bot, #325); a lesson stores `Exercise.content_key` values (a hash of every field — `question` repeats across topics and even within a pair), skips keys the course doesn't have, and expires 2 h after its last activity — start, a given exercise or an answer — not at a day boundary (ADR 0026, ADR 0028).
- The streak counts finished lessons, not answers (ADR 0027): it breaks after 36 h without a finished lesson, not on a calendar day, and a lesson adds a day only 18 h or more after the lesson that added the previous one. `check_answer()` reads the previous practice time (`last_lesson_finished_at`, or the last answer for an older record) *before* `record_mark()` replaces it. The streak reminder counts from the last finished lesson, the usual and comeback reminders from the last answer.
- The streak with practice (ADR 0037) counts the last days of the streak with an answered sentence of a lesson recall. It is in `practice_streak` next to `streak`, and only `streak()` gives it out (`Streak.practice_days`), so a broken streak never shows a stale number. A day resets it only if it had an offered lesson recall (`record_lesson_recall_offered()`, which the bot calls from the same `offers_lesson_recall()` result that shows the "Practice" button), no answer and no failed generation. The bot never shows it as 0.

## Persistence and student identity

`StudentRecordBook` (the per-student record `Tutor` works on), aiogram's FSM storage (everything else per Telegram chat), and `StudentIdentityStore` (login → `StudentID`) are documented in `docs/storage.md`, including the test setup against real Redis — read it before touching any store or adding per-chat or per-student state. The invariants that matter most:

- Every handler opens exactly one `async with student_record_book.check_out(student_id) as student_record:` per request and does its replies inside it (the lesson recall is the exception: it opens `check_out()` after a model call, without replies inside, see the lesson recall rule below); `check_out()` saves only if the record changed, in a `finally`, so there's no explicit save anywhere.
- Every bot handler gets its `student_id` from `student_identity_store.resolve_or_create_student_id("telegram", str(chat_id))` (callback handlers: `str(callback.from_user.id)`, the same value in a private chat).
- The student record holds only learning state; lasting chat state (such as settings) and exercise state stay in FSM data. Anything in FSM data that must outlive one exercise belongs in `_LASTING_CHAT_STATE_KEYS`.
- `Tutor` never touches a store — it gets a plain `dict` for the record and another for the lesson. The lesson is conversation state, not learning state: the bot keeps it in FSM data (`lesson` in `_LASTING_CHAT_STATE_KEYS`), the web app in `WebSessionStore`, each its own (ADR 0026).
- `check_out()` isn't atomic across concurrent updates for the same student: last write wins (#249). Don't rely on two handlers for one student seeing each other's changes.

## Tracing and tutoring events

What's traced (span names and attributes per process, `Tutor`'s span events), how it's wired, and how tests check span content are in `docs/tracing.md` — read it before adding a span, an attribute or a tutoring event. The rules that matter most:

- `TracingMiddleware` is registered on `dispatcher.update` *before* `dispatcher.fsm` (the dispatcher is built with `disable_fsm=True` for this); swapping them makes the FSM's Redis read an orphan root span.
- Never record free text a learner typed — only commands and the bot's own callback-data constants.
- `Tutor` reports events by calling `wiederholen.school.tutoring.events.emit()` with a frozen dataclass at the point they happen; they're not returned to callers. `tutoring` may use the OpenTelemetry *API* only, never the SDK.
- New spans come from `wiederholen.tracing.default_tracer`, named `area.action`, with namespaced attributes (`telegram.*`, `reminder.*`, `client.error.*`, `whatsapp.*`); outgoing HTTP calls (Telegram, R2, Workers AI) aren't instrumented. Calls to Anthropic are traced by the SDK itself, and `load_anthropic_client()` keeps their content out of spans in code (see `docs/tracing.md`).
- `configure_tracing()`/`instrument_redis()` are called only from the processes' `main()`s, never at import time. Tests must not use the global provider: use the `tracer`/`exporter` fixtures from `tests/plugins/tracing.py`.

## Telegram bot

Commands, how a question is rendered, chat settings (`/topics`, `/reminders`, `/language`), the reminder worker, blocked chats, pending inline buttons, feature flags and grammar-class hints are documented in `docs/bot.md` — read it before touching `wiederholen.bot`. The rules that matter most:

- A button style marks its role (see `docs/bot.md`): `RECOMMENDED` (`primary`) for the step we expect where there's a choice ("Done" in `/topics`, "Check again" in a lesson recall), `DESTRUCTIVE` (`danger`) for what can't be undone, no style otherwise. An optional step, such as "Drill" or "Try again" of a recall, never gets a style. Use the constants of `button_styles.py`.
- Every message sent with an inline keyboard is followed by `remember_buttoned_message()`; a callback handler that removes its own buttons and attaches none calls `forget_buttoned_message()`; every typed command calls `clear_stale_buttons()` first. When editing a message's text, pass `reply_markup=` explicitly.
- `_format_question()` sends HTML: every piece of authored text goes through `html.escape()`.
- The result of an answer is one message with the buttons. The lesson summary is a message of its own right after it, without buttons before a required recall, and a recall result never repeats it. A multiple-choice answer's reply keyboard is removed by a short message that's deleted at once (see `docs/bot.md`): a message with `ReplyKeyboardRemove` can't get inline buttons, not even by an edit.
- A new chat setting, or any FSM key that must outlive one exercise, goes into `_LASTING_CHAT_STATE_KEYS`, or it's lost after every exercise.
- The reminder decision stays in `Tutor.due_reminder()` (pure), and so do the snooze decisions (`snooze()`, `can_snooze()`); `record_reminder_sent()` only after Telegram accepted the message.
- `/wiederholen` and the "next" (`NEXT_EXERCISE`, whatever its label) and "One more lesson" (`STUDY_MORE`) buttons during `answering` show the shown exercise again (unless `/topics` deselected its topic), never the next one: otherwise a lesson can be finished without answers.
- The bot gives `Tutor` the chat's `lesson_size` (`/lesson`, 3, 5 or 7, default 3); the counter and the summary appear only for lessons of 2 or more, so the web app (size 1) shows neither.
- A `/start` payload (`ru-verb_government-prepositions`: language, then topic groups) applies only to a new chat, one with no FSM data (ADR 0029); record only group ids the course has, never the payload.
- The bot shows only the languages of the course (`Course.languages` and `Course.default_language`, both required in `course.yaml`): every `get_language()` gets the course, `/language` lists only them, and a stored language the course doesn't have stays stored, while the bot shows `Course.default_language` instead. The course needs texts in each of its languages; keys of other bot languages are allowed and unused.
- Without a payload, `/start` gives a new chat the Telegram app's language if the course has it, else `Course.default_language` (`get_new_chat_language()`), and stores it. Older chats that never stored a language get `Course.default_language`. When a link sets a language other than the app language, and the course has the app language, the greeting offers it (`get_language_to_offer()`). The offer has no state of its own: its button goes through `choose_language()`.
- Topic selection narrows what's *shown* (`/wiederholen`, the "next" and "One more lesson" buttons, reminders), never `/progress` or answer checking.
- `bot_blocked` is set from both `my_chat_member` and a 403 on send; the reminder skips such chats before touching the record.
- Feature flags stay in the bot layer; `wiederholen.school` never sees a chat id or flag name.
- After `/start`, only `choose_language()` (`language_settings.py`) changes a chat's language, so every choice also sets `language_settled`. The delayed offer of the app language (a line in the lesson summary, 3 days after `boarded_at`) sets it too, only after Telegram accepted the summary, so the offer comes once.
- The interface calls a lesson "урок" and a lesson recall "практика" (the list of words is in `l10n.py`). Practice is required: the summary of a lesson with it has only the "Practice" button, and such a lesson gets no recall after an answer.
- The lesson recall (`commands/lesson_recall.py`, on when `ANTHROPIC_API_KEY` is set, 3 a day per chat unless the `lesson_recall_unlimited` flag has it, ADR 0033) checks the FSM data again after each model call and drops the result unless its `lesson_recall_id`, state and sentence are still there. Only while it is still current, `check_out()` opens for the first answered sentence of a lesson recall (`record_lesson_recall_answer()`, after the model call, also if the check failed), for a check with mistakes and for a failed generation (`record_lesson_recall_failure()`). `Tutor.record_lesson_recall_mistakes()` introduces only pairs without `introduced_at` (ADR 0035). An error there never costs the learner the verdict.

## AI-generated content

Lesson recalls (`wiederholen.school.authoring.lesson_recall`, ADR 0031) and cues (illustrations, `wiederholen.school.authoring.cues`, `wiederholen.school.cue_store`, the generator at `python -m wiederholen.school.authoring.cues`) are documented in `docs/authoring.md` — read it before touching either. The rules that matter most:

- `AIGenerationError` surfaces as an error message, never a silent fallback (ADR 0006).
- `Exercise.cue_key` (SHA-256 of `question`, plus the scene if the exercise's `cue` has one) is the only place a cue's key is derived. `cue: false` means no cue: the generator skips it and the bot doesn't look it up (ADR 0030). Cue lookups in the bot are best-effort: any exception falls back to a text question.
- A lesson recall's method lives in the course's `lesson_recall.md`; the engine's prompts hold only the steps and the reply structure, and the module validates only that structure.
- `authoring` depends only on `curriculum`; `tutoring` never imports it. The cue generator's `__main__` is the one module under `school` allowed to read env vars.

## Web frontend

`wiederholen.web` (Litestar) — the embeddable widget, the standalone app, session storage, Telegram login, and `widget.js`'s deck/card UI — is documented in full in `docs/web-frontend.md`. Read it before touching anything under `wiederholen/web/`. The rules that matter most:

- Responses never carry an exercise's or recall's answer; `/check` and `/recall/check` look it up in `WebSessionStore`.
- `WebSessionStore` is keyed by student *and* topics, so every endpoint sends `topics`, even those that don't restrict the course with it.
- `check_answer()` isn't idempotent: when the widget adds a card, the previous card's controls are removed, never just disabled visually.
- An anonymous learner's record expires 90 days after its last change: every handler opens the record through `_check_out_record()`, never `check_out()` directly.
- Every `/next` sets the cookie again with the value the browser sent, never `student_id`, so the cookie lives a year from the last visit.
- A failed answer isn't retried with the same request (a 409 from an expired session would repeat); recovery is loading a new exercise.
- Embed and app are one component that differs only by attributes; don't fork it.

## Telegram login

How the web app's "Log in with Telegram" works — the signature check, the shared cookie (`browser:<token>` vs an anonymous `web:` id), `return_to` and `_safe_redirect_target()`, the widget's `login`/`telegram-bot` attributes — is in the "Telegram login" section of `docs/web-frontend.md`. The rules that matter most:

- The cookie never holds a `StudentID`: a logged-in browser holds a `"browser"` login token resolved through `StudentIdentityStore.resolve_student_id()`; a miss falls back to a fresh anonymous id, never to creating a learner.
- Every login mints a new token and `link_identity()`s it; never reuse the token the request already carries.
- `return_to` isn't signed by Telegram: pop it before `validate_telegram_login()`, and only follow it through `_safe_redirect_target()`.

## WhatsApp bot

`wiederholen.whatsapp` (Litestar webhook for the WhatsApp Cloud API) — message handling, chat state, language, topics, the limits of WhatsApp and the setup in Meta — is documented in `docs/whatsapp.md`. Read it before touching `wiederholen/whatsapp/`. The rules that matter most:

- The webhook checks `X-Hub-Signature-256` and replies 200 at once; `MessageDispatcher` handles each message in a background task, the messages of one chat one after another.
- A message id is claimed in Redis before it's handled (Meta redelivers, and `check_answer()` isn't idempotent); the chat state is saved *before* the replies are sent.
- "Next" and any tap or message that isn't an answer show the shown exercise again (unless its topic was deselected), as in the Telegram bot; typed text is always an answer. Option ids carry a prefix of `content_key`, so an old button never answers a newer exercise.
- No reminders: outside the 24-hour window WhatsApp allows only paid templates. Spans never record the phone number or typed text, only `whatsapp.action`.
- A new chat's language comes from the calling code of its number (`new_chat_language.py`), only if the course has it. A new language of the bot needs `TEXTS` in `whatsapp/texts.py` (see `docs/common-changes.md`).

All commands run inside the Docker container — `docker compose run --rm bot <command>` (`pytest`, `ruff format .`, `ruff check . --fix`, `ty check .`, `uv add <package>`). Testing and pull request conventions are in `CONTRIBUTING.md`.
