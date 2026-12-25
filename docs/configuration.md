# Configuration

This page describes how to run the project. It covers the processes, the environment variables that they read, the changes that the bot makes in Telegram, and the optional integrations.

For a local run, `compose.yaml` sets the variables except `BOT_TOKEN`. Put `BOT_TOKEN` in `.env` and run `docker compose up`.

## Processes

All processes run from one Docker image, `ghcr.io/pauk-slon/immer-wiederholen:main`. The image is built from the `prod` stage of the `Dockerfile` on every push to `main`. Each commit on `main` has a version, such as `2026.10.3`, and its image also gets the version as a tag, such as `ghcr.io/pauk-slon/immer-wiederholen:2026.10.3`. The version is the UTC month of the merge and the number of that merge among the month's merges into `main`. A larger version is always a later commit, so you can deploy or roll back to a specific commit by its version tag. The versions can have gaps. A merge whose checks fail isn't published, but it still takes a number. [ADR 0020](adr/0020-calendar-version-per-commit.md) explains why this format was chosen.

The registry keeps the images of the 30 newest published versions. After each publish, the workflow deletes older versions and images without a tag, such as the previous build of a version that was built again. You can roll back to any of the 30 versions. A container that runs an older image keeps working, but you can't pull that image again, so deploy before production is 30 versions behind `main` (see [ADR 0023](adr/0023-registry-keeps-30-versions.md)).

| Process | Command | What it does |
|---|---|---|
| bot | `python -m wiederholen.bot` (the image's default) | the Telegram bot. It uses long polling, so it needs no open port |
| reminder | `python -m wiederholen.bot.reminder` | sends a reminder when a learner hasn't answered for the time set in `/reminders`, or for 7 days. It checks every 15 minutes |
| web | `python -m wiederholen.web` | the web widget, the web app and their API on port 8000 (see [Web frontend](web-frontend.md)) |
| whatsapp | `python -m wiederholen.whatsapp` | the WhatsApp bot, a webhook on port 8000 that Meta must reach at a public HTTPS URL (see [WhatsApp bot](whatsapp.md)) |
| cue generator | `python -m wiederholen.school.authoring.cues` | a one-off run that generates missing illustrations (see [Illustrations](#illustrations)) |

The image contains no course. Mount a course into the container, for example at `/app/data` (the default `COURSE_PATH`). [Course format](course-format.md) describes the files of a course.

Only one `bot` process can poll Telegram for each bot token. A second process gets errors. The reminder uses the same token without polling, so it can run at the same time. Don't run a local copy with the production bot's token, because the two processes would conflict. The local copy would also change the bot's profile (see [What the bot changes in its Telegram profile](#what-the-bot-changes-in-its-telegram-profile)). Create a separate bot for development.

## Environment variables

| Variable | bot | reminder | web | whatsapp | Meaning |
|---|---|---|---|---|---|
| `BOT_TOKEN` | ✓ | ✓ | ✓ | | the bot's token from [@BotFather](https://t.me/BotFather). The web app uses it only to verify Telegram logins |
| `STUDENT_RECORD_STORAGE_URL` | ✓ | ✓ | ✓ | ✓ | each learner's repetition schedule |
| `STUDENT_IDENTITY_STORAGE_URL` | ✓ | ✓ | ✓ | ✓ | which Telegram chats, browser logins and WhatsApp numbers belong to which learner |
| `BOT_FSM_STORAGE_URL` | ✓ | ✓ | | | Telegram chat state, such as the language, the settings and the exercise that the learner is answering |
| `WEB_SESSION_STORAGE_URL` | | | ✓ | | the exercise shown in each web session |
| `WEB_ALLOWED_ORIGINS` | | | ✓ | | comma-separated origins of the pages that embed the widget. After a Telegram login, the web app redirects only to these origins |
| `WEB_COOKIE_DOMAIN` | | | ✓ | | the domain of the session cookie. It must cover the web app's own host |
| `WHATSAPP_CHAT_STORAGE_URL` | | | | ✓ | WhatsApp chat state, such as the language, the topics and the exercise that the learner is answering |
| `WHATSAPP_TOKEN` | | | | ✓ | the token of the system user in the business settings of Meta (see [Setting up Meta](whatsapp.md#setting-up-meta)) |
| `WHATSAPP_PHONE_NUMBER_ID` | | | | ✓ | the id of the phone number of the bot, not of its WhatsApp Business Account |
| `WHATSAPP_VERIFY_TOKEN` | | | | ✓ | any string. Meta sends it back when you set the webhook |
| `WHATSAPP_APP_SECRET` | | | | ✓ | the app secret from the app settings. The webhook checks the signature of each request with it |

A process with a ✓ requires the variable. Every process also reads `COURSE_PATH`, the course directory. It defaults to `data`, and `compose.yaml` sets it to `demo`.

### Redis

The five `*_STORAGE_URL` variables are Redis URLs, such as `redis://valkey:6379/0`. Valkey works as well as Redis. Each store adds a prefix to its keys, so all stores can share one database. But a separate database for each store is better. Then you can inspect or clear each store separately. `compose.yaml` uses these databases:

| Variable | Database |
|---|---|
| `STUDENT_RECORD_STORAGE_URL` | 0 |
| `STUDENT_IDENTITY_STORAGE_URL` | 1 |
| `WEB_SESSION_STORAGE_URL` | 2 |
| `BOT_FSM_STORAGE_URL` | 3 |
| `WHATSAPP_CHAT_STORAGE_URL` | 4 |

Each store has its own variable, so you can move any store to another server separately (see [ADR 0009](adr/0009-one-environment-variable-per-store.md)).

Make the Redis data persistent, for example with a volume as in `compose.yaml`. It holds the progress of all learners.

### Telegram login on the web

The "Log in with Telegram" button of the web app works only on the domain that you register for the bot with BotFather's `/setdomain`. Telegram allows one domain per bot. [Web frontend](web-frontend.md#telegram-login) describes how the login works.

## What the bot changes in its Telegram profile

On every start, the bot overwrites parts of its own profile in Telegram. The changes stay after the bot stops:

- **Command menu.** The bot always sets it for the users of each language of the course (see [Course format](course-format.md#courseyaml)). It also always sets a default menu for every other app language, so the default menu from BotFather doesn't stay. The default is in the default language of the course. `/start` gives these users the same language (see [The language of a new chat](bot.md#the-language-of-a-new-chat)).
- **Name, description and short description.** The bot sets them for the users of each language of the course if the course has a `bot.yaml` (see [Course format](course-format.md#botyaml)). It also sets the values of the default language as the default, for every other app language.

For this reason, give the project its own bot. Don't reuse a bot that you made for another purpose. To keep the name and descriptions from BotFather, omit `bot.yaml` from the course.

## Optional integrations

You enable each integration with its variables. Without the variables, the feature is off, and the bot starts normally.

### Lesson recalls

**Bot only.** After a lesson, the bot can give a translation task that Anthropic's Claude writes and checks (see [Telegram bot](bot.md#lesson-recall)). Every chat gets it, within a daily limit (see [The daily limit](bot.md#the-daily-limit)). The feature uses these variables:

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | an [Anthropic API](https://console.anthropic.com/) key. It turns on the lesson recall |
| `BOT_FEATURE_FLAGS` | the chats of each feature flag (see below). For a private chat, the chat id is the user's Telegram id |

If `ANTHROPIC_API_KEY` is set, the bot doesn't start without the course's `lesson_recall.md` (see [Course format](course-format.md#lesson_recallmd)), because the key has no other use. So the guide goes to the course before the key goes to the bot.

`BOT_FEATURE_FLAGS` holds flags separated by `;`, each with its chat ids, such as `lesson_recall_unlimited:123,456`. `lesson_recall_unlimited` removes the daily limit of lesson recalls for its chats. The bot doesn't start if this flag has a chat but `ANTHROPIC_API_KEY` is missing, because the flag would have no effect. `word_order_cards` shows exercises with a `word_bank` as cards with tiles in its chats (see [Showing an exercise](bot.md#showing-an-exercise)).

The reminder worker and the web app don't make these checks. The lesson recall sets its own timeouts (see [AI-generated content](authoring.md#lesson-recalls)). The bot ignores a flag that it doesn't know.

After you change the variable, restart the bot.

### Illustrations

**Bot only.** For topics with `cue_generation: true`, the bot shows each question with an illustration (a "cue" in the code, see [Course format](course-format.md#illustrations)). Cloudflare Workers AI generates the images ahead of time, and Cloudflare R2 stores them. The bot only reads them.

**1. Set up Cloudflare:**

1. Create an R2 bucket and connect a custom domain to it. This makes its objects publicly readable, for example at `https://cues.example.com/<key>`.
2. Create two R2 API tokens, a read-only token for the bot and a read-write token for the generator. Each token has an Access Key ID and a Secret Access Key.
3. Create a Cloudflare API token with Workers AI access for the generator.

**2. Configure the bot:**

| Variable | Meaning |
|---|---|
| `R2_ACCOUNT_ID` | the Cloudflare account id. If it isn't set, illustrations are off. If it is set, the other four variables are also required, or the bot fails to start |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | the read-only R2 token |
| `R2_BUCKET` | the bucket name |
| `R2_PUBLIC_URL_BASE` | the bucket's public URL, such as `https://cues.example.com` |

**3. Run the generator** after you add or reword exercises in such topics. It needs the same five variables with the read-write token, and also these:

| Variable | Meaning |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | the Cloudflare account id |
| `CLOUDFLARE_API_TOKEN` | the Workers AI token |

The generator skips exercises that already have an illustration or have `cue: false`, and logs a summary at the end. The free tier of Workers AI covers about 90 images a day. After that limit, the generator doesn't stop. Every remaining exercise fails, and the summary shows them as failed. This is expected. Run the generator again the next day, and it continues from the point where the quota stopped it.

The bot caches each lookup for 12 hours, including "no illustration yet", so a new image can take up to 12 hours to appear. A restart of the bot clears the cache.

### Tracing

The bot, the reminder, the web app and the WhatsApp bot can send OpenTelemetry traces. They send one span per Telegram update, web request, WhatsApp message and reminder check, and one span per Redis call. The cue generator sends no traces.

Tracing is off until you set an OTLP endpoint. Without an endpoint, the exporter would use `localhost:4318` by default. It would keep retrying a collector that isn't there and fill the logs. Any backend that accepts OTLP over HTTP works. You configure tracing with the [standard OpenTelemetry variables](https://opentelemetry.io/docs/languages/sdk-configuration/). This example sends the traces to Honeycomb:

| Variable | Example |
|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `https://api.honeycomb.io` |
| `OTEL_EXPORTER_OTLP_HEADERS` | `x-honeycomb-team=<api key>` |
| `OTEL_SERVICE_NAME` | `bot`, `reminder`, `web` or `whatsapp`. Set a different name for each process. Without it, all processes report as `unknown_service` |
| `OTEL_RESOURCE_ATTRIBUTES` | `deployment.environment=prod` |

The published image sets `APP_VERSION` to the version of its commit, and the processes send it as the `service.version` resource attribute. Don't set `APP_VERSION` yourself, because the traces would then show a version that isn't the one that runs. A locally built image doesn't set it, so its spans have no `service.version`.

Only the OTLP/HTTP exporter is installed, so `OTEL_EXPORTER_OTLP_PROTOCOL=grpc` doesn't work. [Observability](tracing.md) describes what gets traced.

## Running in production

### Deploying a version

Run the bot, the reminder, the web app and the WhatsApp bot from the image of the same version, with the same course and the same Redis. Use a version tag, such as `2026.10.3`, not `main`. Then you know which commit runs, and you can deploy the previous version again (see [Processes](#processes)).

The processes load the course once at startup. After you change the course, restart all these processes, so they all use the same course.

### Checking a course before a restart

A mistake in the course stops every process at startup. To check a course before you restart the processes, load it with the image that you deploy:

```bash
docker run --rm -v /path/to/course:/app/data ghcr.io/pauk-slon/immer-wiederholen:2026.10.3 \
  python -c "from pathlib import Path; from wiederholen.school import Course; Course.load(Path('data'))"
```

The command prints nothing for a correct course. Otherwise it prints an error that names the field.

### When a process doesn't start

A process stops at startup with an error when its configuration is incomplete. It doesn't start with a feature off. These are the causes:

| Cause | Processes |
|---|---|
| a required variable is missing (see [Environment variables](#environment-variables)) | the process that needs it |
| the course has a mistake (see [Course format](course-format.md)) | all three |
| `bot.yaml` has a mistake in `info` or `greeting` (see [bot.yaml](course-format.md#botyaml)) | bot |
| `ANTHROPIC_API_KEY` is set, but the course has no `lesson_recall.md` (see [Lesson recalls](#lesson-recalls)) | bot |
| `BOT_FEATURE_FLAGS` gives chats to `lesson_recall_unlimited`, but `ANTHROPIC_API_KEY` is missing | bot |
| `R2_ACCOUNT_ID` is set, but another `R2_*` variable is missing (see [Illustrations](#illustrations)) | bot |

### Backups

Back up the Redis data. The student records and the identities hold the progress of all learners, and nothing else can restore them. Back up the chat state of Telegram and of WhatsApp too, because it holds the settings of each chat. The web sessions live for one hour, so they don't need a backup.

Valkey and Redis write a snapshot of all databases to one file, `dump.rdb`, at intervals. Copy this file to another place regularly. To restore the data, stop the server, put the file in its data directory and start the server again.

## Decisions

- [One environment variable per store](adr/0009-one-environment-variable-per-store.md) (ADR 0009)
- [Each commit on main gets a calendar version](adr/0020-calendar-version-per-commit.md) (ADR 0020)
