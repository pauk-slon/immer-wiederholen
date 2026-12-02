# 0036. A new chat gets the language of the learner's Telegram app

**Status:** Accepted, 2026-12-02 ([#430](https://github.com/pauk-slon/immer-wiederholen/pull/430)).

## Context

A `/start` link from the landing site sets the language of a new chat (see [ADR 0019](0019-start-payload-sets-only-a-new-language.md)). A `/start` without such a link gave the default language, Russian. Most new chats come without a link. In the 30 days before this decision, 10 of 12 new chats had no link.

In the same 30 days, 5 of the 12 learners blocked the bot, 4 of them after three actions or fewer. One learner blocked the bot 6 seconds after `/start`. The traces show no errors. A probable reason is a learner who doesn't read Russian and can't understand the greeting. The traces don't show the language of the learner's app, so this isn't confirmed.

Telegram sends the language of the learner's Telegram app with every message, as `language_code` of the sender. The value is an IETF tag, such as `ru`, `en` or `pt-br`. Telegram doesn't always send it.

## Decision

A new chat without a link gets the language of the learner's Telegram app if the bot has this language. Otherwise it gets English. The bot stores the language at once, as it does for a link.

A link still sets the language of a new chat. It shows what the learner chose on the landing site, so it wins over the app.

The default language stays Russian. A chat from before this decision that never ran `/language` has no stored language and keeps Russian.

## Alternatives considered

- **Russian for every language that isn't English.** Many learners with `uk`, `be` or `kk` read Russian. Not chosen, because nothing shows that these learners prefer Russian, and many of them don't want a Russian interface.
- **Ask the learner at the first start.** A question before the first exercise adds a step to every start, also for the learners whose app already shows their language. `/language` already switches the language in one tap.
- **Change the default to English.** Every existing learner who never ran `/language` would switch to English without a warning.

## Consequences

- A learner whose app is in Russian gets Russian. Every other new learner without a link gets English.
- Every new chat stores a language. Only chats from before this decision use the default.
- If the bot gets a third language, a new chat with this app language gets it without a change to `/start`.
