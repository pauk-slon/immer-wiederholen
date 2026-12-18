# 0038. The groups of a /start payload apply without a language of the course

**Status:** Accepted, 2026-12-18 ([#482](https://github.com/pauk-slon/immer-wiederholen/pull/482)). Amends [ADR 0029](0029-start-payload-selects-topic-groups.md).

## Context

A `/start` payload is the language, then topic groups (see [ADR 0029](0029-start-payload-selects-topic-groups.md)). The bot gave a usual start to a payload that didn't start with a language of the bot. So the payload lost its groups too.

The languages of a course can differ from the languages of the bot (see [Course format](../course-format.md#courseyaml)). A landing page in a language that the course doesn't have yet, or a link with a mistake in the language, then gives a learner all topics instead of the topics of the page. The groups don't depend on the language, so the language shouldn't decide if they apply.

## Decision

The bot reads the language and the groups of a payload independently. The language comes first, as before. If the course doesn't have it, the chat gets its language as without a link (see [The language of a new chat](../bot.md#the-language-of-a-new-chat)). Every part of the payload that is a group of the course selects this group, also the first part. So `?start=verb_government` selects a group without a language.

## Alternatives considered

- **Keep the usual start for a payload without a language of the bot.** Not chosen, because the learner loses the topics of the page for a reason that has nothing to do with the topics.
- **Apply the groups only for a language of the bot that the course doesn't have.** This was the rule for such languages. Not chosen, because a link with an unknown language also comes from a page with topics, and two rules for unknown languages are harder to explain.

## Consequences

- A link that the bot before this change ignored now selects groups. Such links don't exist on the landing site, so nothing changes for current learners.
- A group id must not be a language of the bot. Otherwise the first part of a payload would select a language and a group at once.
- A new chat from a link can have `telegram.start.topic_groups` without `telegram.start.language` (see [Tracing](../tracing.md)).
