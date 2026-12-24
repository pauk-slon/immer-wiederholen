# WhatsApp bot

`wiederholen.whatsapp` is the third frontend to `wiederholen.school`, next to the Telegram bot and the web app. It is a [Litestar](https://litestar.dev/) app that receives the webhooks of the [WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api) and replies through the same API. It runs as its own process (`python -m wiederholen.whatsapp`, port 8000, see [Configuration](configuration.md)). Meta must reach the webhook at a public HTTPS URL.

The WhatsApp bot gives lessons of three exercises, checks the answers and shows the explanation. Each chat has its own language and topic selection. It doesn't have some features of the Telegram bot. These are reminders, recalls after a mistake, lesson recalls, `/progress`, illustrations, hints from grammar classes and a choice of the lesson size.

## How a message is handled

1. Meta sends a `POST /webhook` with one or more messages. The webhook checks the `X-Hub-Signature-256` header with the app secret and refuses a request without a valid signature.
2. The webhook replies 200 at once. `MessageDispatcher` handles each message in a task of its own. Meta delivers a webhook again if it doesn't get a 200 in time, and the calls to Redis and to the Cloud API can take longer than that.
3. The messages of one chat are handled one after another, in the order they came. Without this, two quick taps could open the student record at the same time, and the last write would win (see [Storage and identity](storage.md#concurrent-requests-last-write-wins)).
4. `Frontend.handle_message()` opens the span of the message and then claims the message id in Redis for 24 hours. The span comes first, so the Redis call isn't a trace of its own. A message that Meta delivers a second time is ignored, because `Tutor.check_answer()` isn't idempotent.
5. The handler resolves the phone number to a learner through `StudentIdentityStore` with the provider `"whatsapp"`.
6. The handler saves the chat state and then sends the replies. A failed send can't leave an answered exercise open for a second answer.

A reaction to a message of the bot is ignored. It isn't an answer, and showing the exercise again for it would only repeat the chat.

## The shown exercise

A tap on "next", a tap on any other button that isn't an answer, and any message that isn't text, shows the shown exercise again, not the next one. Typed text is always an answer, also when the exercise has options, as in the Telegram bot. This is the same rule as in the Telegram bot (see [Telegram bot](bot.md)). Otherwise a learner could finish a lesson without answers. The rule doesn't apply when the learner deselected the topic of the exercise since, because a lesson skips it too.

An option button carries the first 12 characters of the exercise's `content_key`. A tap on an option of an older exercise doesn't match the shown exercise, so the bot shows the shown exercise again and records no answer.

An exercise with options gets reply buttons if it has three options or fewer and each fits on a button. Otherwise it gets a list if it has ten options or fewer and each fits in a row. Otherwise the options are numbered in the text, and the learner can type the number or the answer. A typed number is read as the number of an option only when the numbers are shown. Otherwise the option "3" couldn't be typed. An exercise without options asks for a typed answer, as in the Telegram bot.

## Chat state

`WhatsAppChatStore` keeps the state of each chat under `whatsapp_chat:{phone number}`. The state doesn't expire, because it holds the settings. It has these keys:

| Key | What it holds |
|---|---|
| `language` | the language of the chat |
| `topic_areas`, `topic_groups` | the topic selection, in the format of the Telegram bot |
| `lesson` | the current lesson (see [Lessons](repetition-schedule.md#lessons)) |
| `exercise`, `choices`, `counter` | the shown exercise, its options in the shown order, and its position in the lesson. The bot removes them after an answer |

A WhatsApp chat is a learner of its own. The bot can't link it to a Telegram chat or a browser, so the progress isn't shared with the other frontends.

## Language

WhatsApp doesn't tell the language of the learner's app. A new chat gets the language of the country of its phone number, if the course has that language. Otherwise it gets the default language of the course. `new_chat_language.py` maps calling codes to languages. Ukraine isn't in the map, because a Russian interface there would be a guess that the learner may not want.

The learner changes the language in a menu of the languages of the course. A stored language that the course doesn't have stays stored, and the bot shows the default language of the course instead, as the Telegram bot does.

## Topics

The topic selection works as in the Telegram bot. Both use `wiederholen.school.topic_selection`. The learner first chooses an area, if the course has more than one, and then taps the topic groups of the area. Each tap adds or removes one group. The last selected group can't be removed, because the learner would get the empty selection again. A list holds ten rows, so an area with more groups gets pages of nine groups and a row for the next page.

## Limits of WhatsApp

- **The 24-hour window.** The bot can send any message for 24 hours after the last message of the learner. After that, it can send only templates that Meta approves, and Meta charges for them. The bot has no reminders for this reason. It only replies.
- **Buttons and lists.** A message has three reply buttons at most, with titles of 20 characters. A list has ten rows at most, with titles of 24 characters. The text of a message with buttons or a list has 1024 characters at most. The bot shortens a longer text.
- **Formatting.** WhatsApp formats the text between two `_` as italic, between two `*` as bold and between two `~` as struck through. This also applies to the text of the course. An invisible character next to the sign doesn't stop it, and a similar sign or monospace would change the text. So the bot doesn't escape the text of the course. The course must not have such pairs (see [Formatting signs](course-format.md#formatting-signs)). A gap of `___` isn't formatted.
- **Without a business verification.** A business can have two phone numbers and one system user. The limit of 250 conversations a day applies only to messages that the business starts, so it doesn't apply to the bot.

## Setting up Meta

1. Create an app of the type Business at [developers.facebook.com](https://developers.facebook.com/apps) and add the product WhatsApp.
2. Publish the app. Until then, the webhook gets only the test events that the dashboard sends. Publishing needs a privacy policy URL.
3. Add a phone number. Meta also offers a free number of its own.
4. Set the webhook. The Callback URL is `https://<host>/webhook`, and the verify token is the value of `WHATSAPP_VERIFY_TOKEN`. Subscribe to the field `messages`.
5. Subscribe the app to the WhatsApp Business Account of the number with `POST /{waba_id}/subscribed_apps`. Without this, Meta sends no real messages, even after step 4.
6. Create a system user in the business settings. Assign the app and the WhatsApp Business Account to it, and generate a token that never expires, with `whatsapp_business_messaging` and `whatsapp_business_management`.
7. Set a PIN for the two-step verification of the number with `POST /{phone_number_id}` and `{"pin": "..."}`. Meta asks for it when the number is registered again.

`WHATSAPP_PHONE_NUMBER_ID` is the id of the phone number, not of the WhatsApp Business Account. [Configuration](configuration.md#environment-variables) lists the variables.

## Local development

`compose.yaml` has the services `whatsapp` and `whatsapp-tunnel` in the profile `whatsapp`, so `docker compose up` doesn't start them. Start them with `docker compose --profile whatsapp up -d whatsapp whatsapp-tunnel`. `whatsapp-tunnel` is a quick Cloudflare tunnel. Its log shows the public URL. The URL changes when the tunnel starts again, and then the Callback URL in Meta must change too. Use the test number of the app for development, not the number of production.

## Testing

The tests in `tests/whatsapp/` run the app through `httpx.ASGITransport`, in the event loop of the test. `AsyncTestClient` runs the app in another event loop, and then the app couldn't use the stores of the fixtures. The Cloud API is an `httpx.MockTransport` that records the requests (`sent_messages`). `WhatsAppClient.post()` signs the webhook with the test app secret and waits for the background tasks.
