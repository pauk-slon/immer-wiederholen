# Glossary

This page defines the terms that the other pages use. Each term has one meaning. When the code uses another name, the name in the code follows in parentheses.

## The course

**Course.** A directory of files with the exercises, the topics and the settings (see [Course format](course-format.md)). One deployment runs one course.

**Taught language.** The language that the learner learns, such as German. The questions, the recalls and the answers are in it.

**Languages of the bot.** The languages that the bot has its own interface texts for, such as `ru` and `en` (`Language` in `i18n.py`).

**Languages of the course** (`Course.languages`). The languages of the bot that the course has texts for, such as explanations. The learner reads the course in one of them.

**Learner's language.** The language of the course that a chat or a web request uses.

**Word.** The vocabulary item that an exercise practices, such as the verb `singen`.

**Topic.** What an exercise practices about a word, such as the grammar point `partizip_ii` or the vocabulary of a theme. Two topics can practice the same thing in different ways, such as `partizip_ii` and `partizip_ii_meaning`.

**Topic group.** A named set of topics in `topics.yaml`. The learner selects topic groups in `/topics`.

**Area.** A part of the language that topic groups belong to, such as grammar or vocabulary (see [Areas](course-format.md#areas)).

**Empty selection.** The selection of a learner who selected no topic group, and of the web app without `topics`. Its exercises come from the topic groups of the areas without `opt_in` (`Course.empty_selection_groups`, `Course.empty_selection`).

**Pair.** One word in one topic, such as `singen` in `partizip_ii`. The schedule has one entry for each pair.

**Exercise.** One question with its answers. Several exercises can belong to one pair.

**Primary answer.** The first answer of an exercise. It is the form that the exercise teaches.

**Link.** A setting in `topics.yaml` that schedules a pair after an answer to another pair. A link is a chain (`chains`, `chains_by_answer`) or a gate (`gates`).

**Gated topic.** A topic whose pairs the learner gets only after a link schedules them.

**CEFR level.** The level from A1 to C2 that an author gives an exercise (`level`). It isn't the level of the learner.

## The schedule

**Learner** (`student`). A person who practices. A learner can use several logins, such as a Telegram chat and a browser.

**Student record.** The learning state of one learner, shared by all frontends. It holds the schedule and the streak.

**Interval** (`repetition_interval`). The number of days until a pair is due again after a right answer.

**Due.** A pair is due when its due date is today or earlier.

**New word.** A word that the learner answered for the first time today. The daily limit on new words counts them.

**Review word.** A word with a pair that was due at the start of today. Fewer review words give a higher daily limit on new words (see [Repetition schedule](repetition-schedule.md#the-daily-limit-on-new-words)).

**Free, queued and fresh words.** The three kinds of words that the engine can pick (see [Picking the next exercise](repetition-schedule.md#what-can-be-picked)).

**Day.** A day from midnight to midnight UTC, unless a page says otherwise. The streak and the daily limit of lesson recalls don't use such days.

**Lesson.** A short series of exercises that the engine chooses together. In the bot, a lesson has 3, 5 or 7 exercises. In the web app, it has one.

**Streak.** The number of days in a row with a finished lesson. A streak day isn't a calendar day (see [Streak](repetition-schedule.md#streak)).

**Streak with practice.** The number of the last days of the streak with an answered lesson recall.

**Score.** The estimate of a learner's ability in a topic group, from 0 to 100, in `/progress` (`GroupLevel.level` from 0 to 1).

## Practice after an answer

**Recall.** A sentence that the learner types in full after an answer to an exercise. The course writes the recalls (`recalls` of an exercise). A recall is required or optional.

**Drill.** The button that starts an optional recall.

**Lesson recall.** A translation task after a lesson. A model writes the sentences from the exercises of the lesson and checks the translations. The interface calls it "practice". A lesson recall isn't a kind of recall. Always use the full term.

**Explanation of a sentence.** The explanation that the model writes for each sentence of a lesson recall, together with the sentence. The learner sees it after "I don't know". It isn't the explanation of a check.

**Completion.** The learner's correct translation in a lesson recall, with the words that the guide says to add. The bot shows it after a right translation. It isn't a correction, because the translation has no mistake.

**Guide.** The text that tells the model how to write and check a lesson recall. It is the common part, followed by the language part of the learner's language, if the course has one.

**Common part.** The part of the guide that every learner gets, the course's `lesson_recall.md`.

**Language part.** The part of the guide that only the learners of one language get, the course's `lesson_recall.<language>.md`. It is optional for each language.

**Illustration** (`cue`). A picture that the bot shows with a question. Course authors and operators read "illustration". Code and the contributor pages use "cue".

## The frontends

**Frontend.** A program that shows the exercises to learners. The project has two frontends, the bot and the web app.

**Bot.** The Telegram bot (`wiederholen.bot`).

**Result sign** (`correct_mark`, `wrong_mark`, `learn_mark`). The sign at the start of the result of an answer in the bot or the web app. It shows how the frontend takes the answer. The frontend takes it as right, as wrong, or as something to learn. The marks of a mistake are something else. They show the changed words in the answer (see [Marking a mistake](bot.md#marking-a-mistake)).

**Learn sign** (`learn_mark`). The result sign that shows the correct answer as something to learn, not as a failure. The bot shows it after a wrong first answer to a pair and after "I don't know" in a lesson recall. The web app shows it after a wrong first answer to a pair.

**Reminder.** A message that the bot sends to a learner who stopped practicing. The reminder worker is the separate process that sends reminders.

**Web app.** The web process (`wiederholen.web`). It serves the API, the widget and the standalone app.

**Widget.** The web component `<german-exercise-widget>`. A page embeds it to show exercises. The name is from the first course, and the widget works with any course.

**Standalone app.** The page at `/` of the web app. It is the widget as a full page.

## State

**Chat state.** The data that the bot keeps for one Telegram chat, in aiogram's FSM storage.

**Lasting chat state.** The part of the chat state that lives longer than one exercise, such as the settings.

**Exercise state.** The part of the chat state that lives for one exercise, such as the shown exercise.

**Conversation state.** The state that each frontend keeps for itself. In the bot, it is the chat state. In the web app, it is the web session.

**Web session.** The state of one learner and one set of topics in the web app (`WebSessionStore`).

**Login** (`identity`). One way for a learner to prove who they are, such as a Telegram chat or a browser token.

## Limits

The pages always name the limit that they mean:

| Term | Meaning |
|---|---|
| daily limit on new words | 7 to 14 new words a day before grants, more with fewer review words (see [Repetition schedule](repetition-schedule.md#the-daily-limit-on-new-words)) |
| daily limit of lesson recalls | at most 3 lesson recalls in the last 24 hours for each chat (see [Telegram bot](bot.md#the-daily-limit)) |
| length limit of a translation | at most 300 characters in a translation of a lesson recall (see [Telegram bot](bot.md#the-states)) |
| caption limit | at most 1024 characters in the caption of a photo in Telegram |
| flood limit | a refusal of the Bot API after too many requests (see [Telegram bot](bot.md#flood-limits)) |
