# 0038. Anonymous records expire 90 days after their last change

**Status:** Accepted, 2026-12-19 ([#484](https://github.com/pauk-slon/immer-wiederholen/pull/484)). The change is discussed in [#483](https://github.com/pauk-slon/immer-wiederholen/issues/483).

## Context

A web visitor without a Telegram login is an anonymous learner. The session cookie holds their id, `web:<random token>`. A visitor without the cookie gets a new id. The first changed record of that id stays in the store, and before this decision no record had an expiry.

Most anonymous visitors come once. Their records stayed forever. A client that doesn't keep the cookie, such as a script that downloads the course, got a new learner for every exercise and left a record for each of them. A Telegram login doesn't move the anonymous record to the Telegram learner, so the records of learners who logged in stayed too.

## Decision

The record of an anonymous learner expires 90 days after its last change. The records of the bot and of logged-in learners don't expire.

- **90 days.** The maximum repetition interval is 60 days. A learner who comes back on schedule for a well-learned pair must still find the record, so the expiry adds a margin to the 60 days.
- **From the last change.** Every save sets the expiry again. A record is saved only when it changed, so the expiry counts from the last answer or recall request.
- **Redis TTL.** `check_out()` takes `expire_after`, and the Redis store writes it as the TTL of the key. `wiederholen.school` doesn't know which learners are anonymous. `wiederholen.web` passes `expire_after` for a `WebStudentID`, through one helper that every web handler uses.
- **A save without `expire_after` keeps the TTL.** A plain `SET` removes the TTL of a key, so a handler that didn't pass `expire_after` would make the record permanent again. The store writes with `KEEPTTL`, so such a handler only doesn't extend the expiry.

## Alternatives considered

- **A periodic cleanup job.** It needs a last-activity time in every record, a schedule and a process that scans all keys. A TTL does the same in the store, without code that runs.
- **No record until a login.** An anonymous learner would lose the schedule between visits, and the web app would need a second way to keep it. Spaced repetition needs the schedule.
- **An expiry equal to the cookie, a year.** A year keeps the records of visitors who never come back four times as long, and the maximum interval doesn't need it.

## Consequences

- An expired record reads as an empty one. A learner who comes back after 90 days starts again with the same id, without an error.
- The session cookie lives longer than the record, a year from the last visit. This does no harm, because an expired record reads as an empty one.
- Expired records can't be restored. A longer expiry helps only the records that still exist.
- Records saved before this decision have no TTL until they change. They get the TTL once, with `EXPIRE … NX`, after the deploy.
