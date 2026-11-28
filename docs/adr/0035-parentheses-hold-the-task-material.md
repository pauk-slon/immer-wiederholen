# 0035. Parentheses in a question hold the material of the task

**Status:** Accepted, 2026-11-28 ([#416](https://github.com/pauk-slon/immer-wiederholen/pull/416))

## Context

Many questions give the learner a form to change in parentheses, such as `Er kommt mit dem (frisch) Brot aus der Bäckerei.` Often such a question has no `___` gap. The learner must first find the word in the sentence, and only then think about its form. The frontends showed the whole question as plain text, so nothing marked the word.

In the current content of the course, parentheses in a question hold only such material. This is true for all 986 questions with parentheses. The material is a word, a phrase or a whole sentence to make into a clause, and a question can have several pairs. But the course format didn't state this rule.

## Decision

Parentheses in `question` and in a recall's `question` hold only the material of the task. The bot and the web widget emphasize the text in each pair when they show the question. Each frontend has one constant that turns the emphasis off. The course fails to load if a question has nested, unpaired or empty parentheses.

## Alternatives considered

- **Markup in the question**, such as `*frisch*` or `[frisch]`. It gives the author full control, but it changes the text of the questions. This changes `cue_key` and `content_key`, so the illustrations must be generated again and the open lessons lose their exercises. The authors would also need to escape the markup characters. And the markup would mark the same text that the parentheses already mark.
- **A separate field**, such as `base_form`, together with a `___` gap, in the spirit of [ADR 0013](0013-word-bank-as-data.md). This needs a migration of many exercises for the same result, and it doesn't fit a question with several pairs or a whole sentence to change.

## Consequences

- No exercise changed, so the keys of the illustrations and of the lessons stayed the same.
- An author can't use parentheses for a note in a question. Such text goes into `description` or into the topic's `instruction`. The loader catches only wrong pairs, not a note in a correct pair.
- If the emphasis turns out to be wrong for some questions, a change to markup or to a field is still possible. The parentheses then give a simple way to migrate the content.
