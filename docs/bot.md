# Telegram bot

This page describes how `wiederholen.bot` works. It covers the commands, how the bot shows an exercise, the chat settings, the reminders and the tracking of inline buttons. [Architecture](architecture.md) shows where the package sits among the others. [Storage and identity](storage.md) describes how its state is stored.

## Commands

Each command has its own module under [`wiederholen/bot/commands/`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/bot/commands):

| Command | Module | What it does |
|---|---|---|
| `/start` | `start` | greets the learner with the `greeting` of the course's `bot.yaml`, or with a greeting of its own (see [Course format](course-format.md#botyaml)). In a new chat, it also does the onboarding, which sets the language, the topic groups of a link and `boarded_at` (see [Onboarding](#onboarding)) |
| `/wiederholen` | `wiederholen` | shows the next exercise, or the current one again if it has no answer yet. The same module handles answers, recalls and the "next" and "one more lesson" buttons |
| `/progress` | `progress` | shows the learner's level in each topic group (see [Progress](repetition-schedule.md#progress)), today's answers and, if there is one, the streak and the streak with practice (see [Streak](repetition-schedule.md#streak)) |
| `/topics` | `topics` | lets the learner select the topic groups to practice (see [Topic selection](#topic-selection)) |
| `/lesson` | `lesson` | lets the learner choose the size of a lesson (see [The /lesson setting](#the-lesson-setting)) |
| `/reminders` | `reminders` | lets the learner choose how long after the last answer the bot sends a reminder (see [Reminders](#reminders)) |
| `/language` | `language` | lets the learner choose the language to learn in (see [The /language setting](#the-language-setting)) |
| `/reset` | `reset` | after a confirmation, deletes the learner's schedule and today's answer counts and ends the current lesson. The streak stays |

`lesson_recall` has no command. It handles the [lesson recall](#lesson-recall) after a lesson.

`fallback` has no command either. It replies to a message that no other handler takes (see [Other messages](#other-messages)).

[`l10n.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/l10n.py) has the bot's texts in each language of the bot.

### Other messages

A message without a reply makes the bot look broken, for example to a new learner who writes right after `/start`. So the router of `fallback` comes last and takes a message that no other handler takes, if it is text, a sticker, a photo, a video, a voice message, an audio file or a document. This includes text outside an exercise and an unknown command such as `/help`. During an exercise, this includes such messages that aren't an answer (see [What counts as an answer](#what-counts-as-an-answer)). During a recall, the bot shows the recall again instead. During a lesson recall, every message except a command goes to its handlers. Service messages, for example about a pinned message, get no reply, because the learner didn't write anything.

The bot replies with what it does and the "next" button. The reply is the same in every state, because the "next" button shows what fits the state: an exercise, or the message that nothing is due today. The bot doesn't start an exercise on such a message, because the learner may have asked a question. The handler removes the buttons of the earlier message like every typed command does.

## Showing an exercise

`_format_question()` in `commands/wiederholen.py` builds the question message. Under the question, it adds the parts that the exercise has: the `word_bank` chunks, the `description`, the topic's `instruction` and a hint from grammar classes (see [Hints from grammar classes](#hints-from-grammar-classes)). The `word_bank` chunks are shuffled again each time the bot shows the exercise. A `word_bank` exercise with distractors comes as a multiple-choice exercise without the chunks, because each option already has all of them (see [Course format](course-format.md#word-order-with-options)).

A multiple-choice exercise shows its options as a reply keyboard. In a topic with `show_primary_answer_only`, the primary answer is the only correct option. For an exercise with a typed answer, the bot removes the keyboard.

The bot sends the message with `parse_mode="HTML"`, so **every piece of authored text goes through `html.escape()`**. Without it, a `<`, `>` or `&` in a question would break the markup.

`_render_question()` escapes the question of an exercise or a recall. Then it emphasizes the text in each pair of parentheses, because this text is the material of the task (see [Course format](course-format.md#parentheses)). The escape comes first, so the authored text can't add markup of its own. `EMPHASIZE_TASK_MATERIAL` turns the emphasis off.

In a chat with the `word_order_cards` [feature flag](#feature-flags), an exercise with a `word_bank` comes as a card, even if it has distractors. Then the bot doesn't treat the exercise as multiple choice, so it doesn't remove an options keyboard that it never sent. The card is a Telegram widget with the chunks as tiles, and the question is its caption. The card holds only the shuffled chunks, never the correct order. When the learner puts the last tile in place, the card sends the order to the bot. The bot checks the order like a typed answer and writes the result into the card, so the card stays answered after the app restarts. `check_answer()` isn't idempotent, so only the card of the shown exercise takes an answer, and only once. The bot keeps the message id and the chunks of this card in `shown_card`. An exercise stays text if its topic has illustrations, or if it doesn't fit into the limits of a widget. The bot measures the limits with the longest verdict of a card, so every result fits. A wrong first answer gets the learn sign on a card too. Before a card, the bot removes the options keyboard of an unanswered multiple-choice exercise. Otherwise a tap on an option would be a typed answer to the card.

If the question has an illustration, the bot sends it as a photo with the text as its caption (see [AI-generated content](authoring.md#storing-and-showing)).

### Showing a waiting exercise again

If the learner sends `/wiederholen` while the bot waits for an answer, the bot shows the same exercise again. The "next" and "One more lesson" buttons do the same. Otherwise, with lessons of several exercises, a learner could skip all exercises of a lesson and get a streak day without answers (see [#325](https://github.com/pauk-slon/immer-wiederholen/issues/325)). Such a button can come while the bot waits for an answer, for example in a reminder. Its label then doesn't promise a new exercise (see [Button labels and layout](#button-labels-and-layout)).

The bot shows the next exercise instead in these cases:

- The learner answers a recall.
- The learner deselected the topic of the shown exercise in `/topics` after the bot showed it.

The bot doesn't call `Tutor` to show the exercise again. With `shown_exercise`, the bot keeps the hint from grammar classes in `shown_hint_word` (see [Hints from grammar classes](#hints-from-grammar-classes)) and the lesson counter in `shown_lesson_counter`. So the question looks the same. Only the order of the options and of the `word_bank` chunks can change.

## Answering

After an answer, the bot sends one message with the result. The message starts with a [result sign](glossary.md#the-frontends) for a right answer, a wrong answer to a pair that the learner answered before, or a wrong first answer to a pair. After a wrong answer, the correct answers with the mistake marked follow (see [Marking a mistake](#marking-a-mistake)). In a topic with `show_primary_answer_only`, the bot shows only the primary answer (see [Course format](course-format.md#several-correct-answers)). Then the message has the `explanation` and the buttons. One message, not a verdict and then an explanation, because two messages for one answer are noise, and each one can make a notification.

The signs differ in shape, not only in color, because no word says the verdict. A learner who doesn't see colors must still tell them apart.

A wrong first answer to a pair gets the learn sign, not the sign of a wrong answer. The answer is the first answer to the pair in the course. The learner can know the pair from elsewhere, but the course hasn't taught it yet. So the mistake isn't a failure, and the repetition schedule doesn't treat it as one (see [ADR 0034](adr/0034-no-required-recall-on-a-new-pair.md)). "I don't know" in a lesson recall gets the learn sign too, because there the bot also shows the answer as something to learn (see [Lesson recall](#lesson-recall)). A pair that a link scheduled also stays new until its first answer. `Mark.is_new` tells the bot that the answer was the first one to its pair.

The next step depends on the exercise's recalls (see [Recalls](course-format.md#recalls)). A required recall starts at once. An optional recall starts with "Drill". [Repetition schedule](repetition-schedule.md#recalls) says when a recall is required. A wrong recall answer gets the mistake marked in the same way, and the learner can try again.

A recall that the learner asked for, with "Drill" or "Try again", has a "Skip" button. The learner can't see the sentence before the tap, so they must be able to change their mind. Only the first attempt of a required recall has no "Skip". "Skip" works as the "next" button after a wrong recall answer. It shows the next exercise. `recall_is_skippable` in the FSM data keeps the choice, so the bot can show the recall again with the same button.

When nothing is left for today, `/wiederholen` and the "next" button reply that the day is done. If the learner has a streak, the reply also shows its length and the [streak with practice](repetition-schedule.md#streak-with-practice). If only the limit on new words holds back the material, the reply has a "One more lesson" button. It raises today's limit on new words by 3 (`Tutor.grant_new_word_budget()`, see [Repetition schedule](repetition-schedule.md#when-theres-nothing-to-show)) and shows the next exercise. Then the reply doesn't ask the learner to come back tomorrow, because the button offers more now. If the learner has answered all available exercises, the limit isn't the reason. Then the reply asks the learner to come back tomorrow and has no button, because a grant would give nothing. A tap on an old button in this case leaves the limit as it is, and the reply says again that the day is done.

### Removing the options keyboard

After an answer to a multiple-choice exercise, the bot must remove the options keyboard. Only a new message can remove a reply keyboard, and such a message can't have inline buttons, not even after an edit. So `remove_reply_keyboard()` first sends a short message with `ReplyKeyboardRemove` and without a notification. Then it deletes this message at once. The keyboard stays removed, and the result comes as one message with its buttons. `/reset` removes the keyboard the same way when it ends a shown multiple-choice exercise. Otherwise a tap on an option would go to the [fallback](#other-messages), because no exercise waits for an answer.

If the Bot API refuses the deletion or the call fails, for example because of a flood limit that lasts too long (see [Flood limits](#flood-limits)) or a network error, the bot logs a warning and continues. At this point the answer is already recorded, so the learner must get the result. The only cost is one extra short message in the chat. A test in a real chat showed that the keyboard stays removed after the deletion, on a phone and on a desktop client.

The bot doesn't use other ways ([#393](https://github.com/pauk-slon/immer-wiederholen/pull/393)):

- **Add the buttons to the message that removed the keyboard.** `editMessageReplyMarkup` refuses it with "message can't be edited".
- **Don't remove the keyboard.** `one_time_keyboard` hides the keyboard after a tap, but not after a typed answer, so the keyboard stays open under the explanation. A hidden keyboard can also be opened again, and a tap on an old option during an optional recall would count as an answer.
- **Show the options as inline buttons.** Then there is no keyboard to remove. But the answer would come from a callback instead of a message of the learner, which is a larger change of the conversation (see [#320](https://github.com/pauk-slon/immer-wiederholen/issues/320)).

### Marking a mistake

After a wrong answer to an exercise or a recall, [`answer_diff.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/answer_diff.py) shows where the answer differs from the correct one (see [#319](https://github.com/pauk-slon/immer-wiederholen/issues/319)). A lesson recall uses the same marks for its correction (see [The states](#the-states)). The module compares the two texts word by word:

- **Similar words.** In a pair of similar words, only the letters that differ are underlined. In declension, one letter carries the case, so the learner must see that letter. Two words are similar if `difflib.SequenceMatcher.ratio()` is more than 0.5 (`_SIMILAR_WORDS_RATIO`).
- **Other words.** A word that has little in common with the learner's word is underlined as a whole. A letter diff of unrelated words would mark letters that match by chance.

| Learner | Correct | Shown |
|---|---|---|
| `an dem` | `an den` | an de<u>n</u> |
| `in dem` | `an den` | <u>an</u> de<u>n</u> |
| `an` | `nach` | <u>nach</u> |
| `gegangt` | `gegangen` | gegang<u>en</u> |
| `Gegangt` | `gegangen` | gegang<u>en</u> |

The comparison ignores what the answer check ignores. The case of letters never counts, so a capital letter from the phone keyboard isn't marked. For a recall, commas anywhere and `.!?` at the start or end of the text don't count either, because `check_recall()` ignores them. In an answer to an exercise, they count, because its check counts them, so an extra period is struck through. A correction in a lesson recall ignores the same characters as a recall, so it doesn't mark a period that the learner left out.

If the exercise shows several answers, the bot marks the answer that is closest to the learner's text, because the learner most likely meant that form.

If the learner only added letters, for example `Kinders` for `Kinder`, the correct answer has nothing to underline. Then the bot shows the learner's answer with the extra letters struck through, and the correct answer after it, for example "Kinder<s>s</s> → Kinder". In all other cases, the bot doesn't show the wrong answer again.

The message is HTML, so `answer_diff.py` escapes the texts. The web widget has no marks, because the markup is specific to Telegram.

### What counts as an answer

An answer to an exercise or a recall is text that doesn't start with `/`. A sticker, a photo or an unknown command such as `/help` isn't an answer, because the learner didn't try to answer. As a wrong answer, it would set the interval of the pair to 0. During an exercise, such a message goes to the [fallback](#other-messages), and its "next" button shows the same exercise again.

During a recall, the bot shows the recall again and doesn't use the fallback. The fallback's button shows the next exercise, so it would skip the recall, and after the last answer of a lesson also the lesson recall that comes after it. To leave a recall on purpose, the learner taps "Skip" if the recall has it, or sends `/wiederholen`.

## Lessons

The bot gives lessons of 3, 5 or 7 exercises, as the learner chooses (see [The /lesson setting](#the-lesson-setting)). The web app keeps lessons of one exercise, so it shows no counter and no summary (see [Lessons](repetition-schedule.md#lessons) and [#325](https://github.com/pauk-slon/immer-wiederholen/issues/325)). A day of the streak needs a finished lesson (see [Repetition schedule](repetition-schedule.md#streak)).

In a lesson of several exercises, the learner sees these things:

- **A counter.** The question starts with the position of the exercise in the lesson, for example "3/5".
- **A summary.** The summary shows the streak and the streak with practice if the lesson added a day. It shows when the next lesson recall is available if the daily limit stopped it (see [The daily limit](#the-daily-limit)). Before a lesson recall, it says what the lesson recall asks (see [The start](#the-start)). The summary doesn't count the right answers.
- **A next lesson button.** After a lesson without a lesson recall, the "next" button names the next lesson. It doesn't show the size of the next lesson. The next lesson can be shorter if less material is left, and if nothing is left, the button leads to the end of the day. A count would promise more than the bot then gives. If nothing is left for today, the reply says that the day is done, as after any other exercise.

The summary is a message of its own, right after the result of the last answer, so it isn't lost at the end of a long explanation. The buttons of the result move to the summary. When the summary has nothing to show, the bot doesn't send it. Then the buttons stay on the result, and the next lesson button shows that the lesson ended. If a recall follows the last answer, the summary has no buttons, and the recall result doesn't repeat it. So the learner sees the summary once. The summary doesn't say that the lesson is finished, because a lesson recall can still follow it. A summary that says so makes the lesson recall look like an extra step.

The summary doesn't count the right answers. The learner got the result of each answer at once, with the correct answer and the explanation, and a sum adds nothing to this. A low number also punishes a learner who meets new pairs. A wrong first answer gets the [learn sign](glossary.md#the-frontends) (see [Answering](#answering)), and a count of it as not right contradicts this sign. The streak and `/progress` show the progress.

The streak with practice shows only when it is 1 or more days, in the summary and in every other message of the bot. A streak with practice of 0 would read as a reproach, for example on the first day of a new streak. A summary before a lesson recall doesn't show the streak with practice, because the lesson recall after it can still extend it. The summary of the lesson recall then shows the new number. Two different numbers in two messages in a row would look like an error.

A lesson is shorter when fewer exercises are available, for example at the end of the day or with few topics in `/topics`. The counter then shows the real size, for example "1/3". A lesson of one exercise gets no counter and no summary.

### The /lesson setting

`/lesson` offers lessons of 3, 5 or 7 exercises. The default is 5. The bot stores the choice in the FSM key `lesson_size`. If the stored value is no longer offered, [`lesson_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/lesson_settings.py) uses the default. The bot gives the size to `Tutor` as the parameter `lesson_size`. `Tutor` uses the parameter only when it starts a lesson, because the lesson stores its own size. So a new size applies from the next lesson, and the counter of the current lesson stays correct.

A chat without a stored choice gets lessons of the smallest option, 3, until the learner finishes the first lesson. The first lesson shows a new learner how the bot works. A short lesson is easy to finish, and a finished lesson starts the streak. The bot gives this size to `Tutor` as the parameter `first_lesson_size`. `Tutor` uses it while the student record has no `last_lesson_finished_at`. A lesson that expires before the learner finishes it doesn't set this time, so the next lesson is short too. A learner who chose a size in `/lesson` gets this size in the first lesson too. `/reset` keeps `last_lesson_finished_at`, so after a reset the learner gets the size of the chat.

The options have these reasons:

- **5 is the default.** It gives more practice in one lesson than 3. The [lesson recall](#lesson-recall) after it still practices a good part of the lesson in translation.
- **3 is for a learner who has only a few minutes.** A day of the [streak](repetition-schedule.md#streak) needs a finished lesson, so a short lesson keeps this bar low.
- **7 is for a learner who wants more practice in one lesson.** The learner chooses it and accepts the higher bar for a streak day.
- **There is no larger option, such as 10.** A guide usually asks for one to three sentences in a lesson recall. After a lesson of 10, the lesson recall practices a small part of the lesson.

## Lesson recall

A lesson recall is a short translation task after a lesson (see [ADR 0031](adr/0031-model-writes-and-checks-a-lesson-recall.md)). [AI-generated content](authoring.md#lesson-recalls) describes the model calls. Every chat gets it if `ANTHROPIC_API_KEY` is set (see [ADR 0033](adr/0033-lesson-recall-for-every-chat-with-a-daily-limit.md)), within a [daily limit](#the-daily-limit). The handlers are in [`commands/lesson_recall.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/commands/lesson_recall.py).

A lesson recall goes through these steps:

1. The last answer of a lesson of 3 or more exercises finishes the lesson. Its summary has the button that starts the lesson recall (see [The start](#the-start)).
2. A tap on the button makes the model write one to three sentences from the exercises of the lesson (see [Writing the task](authoring.md#writing-the-task)).
3. The learner translates each sentence, and the model checks each translation (see [Checking a translation](authoring.md#checking-a-translation)). Each result waits for a tap (see [The states](#the-states)).
4. A mistake in a pair that the learner hasn't answered yet introduces the pair (see [Mistakes in a lesson recall](repetition-schedule.md#mistakes-in-a-lesson-recall)).
5. After the last sentence, a summary shows the [streak with practice](repetition-schedule.md#streak-with-practice), if the lesson recall counted for it.

Other pages describe the rest of the feature:

- [Course format](course-format.md#lesson_recallmd) describes the guide, which the course writes.
- [Configuration](configuration.md#lesson-recalls) describes how to turn the feature on.
- [Observability](tracing.md#what-gets-traced) describes the `lesson_recall.*` spans and attributes.

### The start

Only a lesson of 3 or more exercises gets a lesson recall (`_MIN_LESSON_RECALL_SIZE`). A lesson of 2 gives one or two short sentences, which aren't worth the wait of a generation. 3 exercises are enough for the one to three sentences that a guide usually asks for. A course whose guide wants more sentences needs a larger minimum. Small lessons come on the first day, at the end of a day and with few topics in `/topics`. A small lesson works as a lesson without a lesson recall.

The bot takes the size from the counter of the shown exercise ("2/5"). So it decides for the whole lesson at its first exercise. A lesson that gets smaller, for example after `/topics`, gets the recalls after answers back and no lesson recall.

The lesson recall is the recommended step after a lesson, and the learner can skip it. The interface calls it "practice" (see the list of words in `l10n.py`). A required lesson recall made a learner who doesn't want to translate now wait for the generation. The generation also used a lesson recall of the daily limit. A lesson with a lesson recall gets no recall after an answer, neither optional nor required. The lesson recall practices the mistakes of the lesson, and a wrong answer makes the pair due again today anyway. The bot ignores the `RecallMode` that `Tutor` returns and shows the "next" button. A setting for this in `bot.yaml` can come with a second course that wants another method.

The summary of such a lesson ends with a line that says what the lesson recall asks. So the task isn't a surprise. The line is the last one of the summary, right above the buttons that it explains. The button that starts the lesson recall has the `LESSON_RECALL` callback and the `RECOMMENDED` style (see [Button styles](#button-styles)). Its label only says to start, because the line already says what starts. A tap starts the generation. The bot sends no message before the first sentence, and the "typing" status shows the wait. The sentences are in the interface language at the start. The learner can still get out: the task is one to three sentences, "I don't know" needs no model call, and `/wiederholen` leaves the lesson recall at once.

The button that skips the lesson recall has no style. It is in a row of its own below the button that starts the lesson recall. A skip can't be undone, so a tap meant for the start must not hit it. Some Telegram apps ignore the style, and the place above still shows the recommended step. The skip button starts the next lesson as the next lesson button does, or says that the day is done if nothing is left. Its callback, `SKIP_LESSON_RECALL`, has a handler of its own in `commands/lesson_recall.py`. So the traces show how often learners skip a lesson recall, and the handler can guard against a tap on the other button (see [Two taps on the start of a lesson recall](#two-taps-on-the-start-of-a-lesson-recall)). The label says "skip" and doesn't name the next lesson. A label that names the next lesson makes the lesson recall look like an extra step. A learner who wants to stop for the day doesn't need a button, because the learner can leave the chat.

A skipped lesson recall needs no model call and doesn't count toward the daily limit. The day still has an offered lesson recall, so a skip can reset the [streak with practice](repetition-schedule.md#streak-with-practice). The learner must know this before the choice. So when `Streak.practice_at_stake` is true, the line above the buttons also says that the lesson recall continues the streak with practice. The line has no number, because the summary of the lesson recall can show a larger number right after it. A skipped lesson recall doesn't practice the mistakes of the lesson, but a wrong answer makes the pair due again today anyway.

`finished_lesson` has the keys of the exercises of the lesson, of the wrong answers and of the first answers to pairs. The bot takes the exercises from the course by these keys. It skips keys that the course no longer has. If no key is left, the bot shows the message of a failed generation. A lesson that finished before the bot kept the keys of the first answers has no such keys, and the lesson recall then marks no first answer. If the bot can't start a lesson recall, for example from an old button or after the daily limit, a tap leads to the next exercise, because the learner wants to go on.

### The daily limit

Each lesson recall costs model calls, so a chat gets 3 lesson recalls in 24 hours (`DAILY_LESSON_RECALLS` in [`lesson_recall_limit.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/lesson_recall_limit.py)). A chat with the `lesson_recall_unlimited` [feature flag](#feature-flags) has no limit.

- **The 24 hours move with time.** The bot counts the lesson recalls that started in the last 24 hours, not in a calendar day. The bot doesn't know the learner's time zone, so a calendar day would end at a random time of the learner's day.
- **Only a generated task counts.** The bot counts a lesson recall after the model wrote the sentences. A failed generation doesn't count, because the learner got nothing. A task that the chat left during the generation counts, because the call was paid.
- **A lesson after the limit works as a lesson without a lesson recall.** It gets the recalls after answers back, and no lesson recall starts. The bot checks the limit at each answer. If a lesson recall becomes available again during a lesson, the rest of the lesson gets no recall after an answer, and the lesson gets a lesson recall.
- **The summary says when the next lesson recall is available.** Without this line, the lesson recall wouldn't come, and the learner wouldn't know why. The time is when the last 24 hours have fewer than 3 lesson recalls. Usually the oldest lesson recall stops counting then. But a chat can have more than 3 in 24 hours, for example if it had the unlimited flag before. The time is in minutes under two hours and in hours otherwise. It is rounded up, so the learner never comes too early. Every such summary has the line, not only the first one. The learner can come back hours later, and the time changes.

The limit is per chat, because the bot keeps it in the FSM data of the chat. `/reset` doesn't change it.

### The states

`LessonRecallState` has four states:

| State | What happens | A message from the learner |
|---|---|---|
| `generating` | the model writes the sentences | gets a busy notice |
| `translating` | the bot shows a sentence with "I don't know" | is the translation. A message without text shows the sentence again. A translation that is too long gets a notice and the sentence again |
| `checking` | the model checks the translation | gets a busy notice |
| `reading` | a result waits for a tap | gets the next sentence. The learner hasn't seen it, so the message isn't its translation |

The bot doesn't send a translation of more than 300 characters (`_MAX_ANSWER_LENGTH`) to the model. The bot counts the characters without the spaces at the ends of the text. The longest reference in test runs had 99 characters, so 300 leaves room for a free translation. The limit protects the result, which repeats the corrected translation. A very long translation would make the result longer than a Telegram message can be, and the model's reply could be cut off.

Every result waits in `reading`, also the reference after "I don't know". The next sentence comes after a tap on the button under the result (`NEXT_SENTENCE`) or after any message, as after an answer in a lesson. There are two reasons:

- **The learner reads the result.** Without the pause, the next sentence would push the result out of view.
- **A tap out of habit doesn't skip a sentence.** In a lesson, the learner taps the button under the result after every answer. If the next sentence came at once, its "I don't know" would be in the place of this button, and a tap out of habit would skip a sentence that the learner wants to translate.

The result of a translation starts with a result sign. A right translation gets the sign of a right answer to an exercise. A wrong translation with a correction gets a sign of its own, not the sign of a wrong answer. The model corrects the learner's own sentence, which is often almost right. The sign of a wrong answer would say that the whole translation is wrong. When the bot shows the reference instead of a correction, the result starts with the sign of a wrong answer, because the reference isn't the learner's sentence. The bot doesn't call the reference correct, because the reference can contain a mistake. In both cases the explanation comes after the sentence. The result of an exercise has the same order. It shows the correct answer first and the explanation after it.

After a wrong translation, the bot shows the correction from the model. The correction keeps what the learner wrote and fixes only the mistakes, so the learner sees how to fix their own sentence. The bot doesn't show the reference too, because the reference and the correction are often the same sentence. If the model gave no correction, or the correction is the same as the answer, the bot shows the reference instead.

The bot marks the changes in the correction in the same way as a mistake in an exercise (see [Marking a mistake](#marking-a-mistake)), so the learner doesn't have to compare the two sentences. There are two exceptions:

- **Removed words.** If the correction only removes words, the bot shows the learner's answer with these words struck through. If the correction also changes other words, the removed words have no mark (see [#381](https://github.com/pauk-slon/immer-wiederholen/issues/381)).
- **A rewritten sentence.** If the correction changes at least three words and more than half of its words, the bot shows it without marks. Marks on most of a sentence don't show where the mistakes are, and the explanation names them. The minimum of three words keeps the marks in a short sentence, where two marks still help.

After a right translation, the bot shows the [completion](glossary.md#practice-after-an-answer) from the model, if it has one (see [AI-generated content](authoring.md#checking-a-translation)). The bot marks the added words. The rule of a rewritten sentence doesn't apply, because every mark is an added word. The explanation comes after the completion, as after a correction. The result keeps the sign and the text of a right answer, because the translation is correct. The marks look like the marks of a correction, so the text of the verdict comes first. The label presents the completion as optional, not as a missing part.

The bot shows a right translation without a completion in two cases:

- **A changed word.** The completion changes, moves or adds letters to a word of the answer. It would be a correction of a right translation.
- **No added word.** The completion differs from the answer only in case or punctuation.

"I don't know" shows the reference and the [explanation of the sentence](glossary.md#practice-after-an-answer). The model writes this explanation together with the sentence (see [AI-generated content](authoring.md#writing-the-task)). A learner who doesn't know the translation then still learns how the sentence uses the exercises of the lesson. The result has the learn sign, as after a wrong first answer to a pair (see [Answering](#answering)). It isn't the sign of a wrong answer, because the learner gave no translation, and a sign of a wrong answer would punish an honest answer. It isn't the sign of a correction either, because the reference isn't the learner's sentence. "I don't know" works only in `translating`, and after the reference the state is `reading`. So a second fast tap on "I don't know" doesn't skip the next sentence too. A sentence has no button that leaves the lesson recall, because such a button would look like "I don't know". "I don't know" needs no model call, so the learner gets the result at once, and gets to the end quickly. A sentence without an explanation of the sentence gets a result with only the reference. "I don't know" changes nothing in the repetition schedule. It isn't an answer, so it doesn't count for the streak with practice.

After the last sentence, the bot sends a summary with the streak with practice, if an answered sentence of this lesson recall counted for a streak. A sentence's result doesn't show it. Without the streak with practice, the summary has nothing to show. Then the bot sends no summary, and the button of the next lesson goes on the result of the last sentence. The bot clears the exercise state, so this button starts a new lesson. The button has the same text as the button that starts a new lesson after a lesson, because it does the same thing.

The summary doesn't count the right translations, for the same reasons as the summary of a lesson (see [Lessons](#lessons)). Such a count would also punish "I don't know", and it would add up the verdicts of the model, which can be wrong.

To leave a lesson recall early, the learner sends `/wiederholen`. Every button that shows an exercise, for example the button of a reminder, also ends the lesson recall, because it changes the FSM state. Other commands, such as `/progress`, leave the lesson recall as it is.

The result is HTML because of the marks, so the explanation and the reference go through `html.escape()`. `answer_diff.py` escapes the correction and the completion itself (see [Showing an exercise](#showing-an-exercise)).

### The data

All keys except `lesson_recall_started_at` are exercise state (see [Chat state](storage.md#chat-state)). The bot removes them at the end of the lesson recall or with the next answer. `lesson_recall_started_at` is lasting chat state, because the daily limit outlives a lesson recall.

| Key | What it holds |
|---|---|
| `lesson_recall_id` | a new id for each start |
| `lesson_recall` | the sentences, the exercises and the language, from `LessonRecall.to_dict()` |
| `lesson_recall_position` | the number of the current sentence |
| `lesson_recall_answer` | the last translation, for "Check again" |
| `lesson_recall_waiting_since` | the start of the current model call |
| `lesson_recall_practiced` | the learner answered a sentence of this lesson recall, and the bot marked the answer in the student record |
| `lesson_recall_practice_days` | the [streak with practice](repetition-schedule.md#streak-with-practice) after that answer, for the summary. `None` if the streak had broken |
| `lesson_recall_started_at` | the start times of the lesson recalls of the last 24 hours, for the daily limit |

The handlers open `check_out()` only for these reasons, and only while the lesson recall is still current (see [Late results](#late-results)). So a dropped result changes nothing.

- **The first answered sentence of a lesson recall.** `Tutor.record_lesson_recall_answer()` marks the day of the streak as a day with practice (see [Repetition schedule](repetition-schedule.md#streak-with-practice)). The bot marks it after the model call, also when the check failed, because the learner answered. A mark before the call would add a write for every answer and could race with other handlers ([#249](https://github.com/pauk-slon/immer-wiederholen/issues/249)). The bot keeps the result in `lesson_recall_practice_days`, so the summary of the lesson recall doesn't read the record. Later answers of the same lesson recall don't open `check_out()` for this.
- **A check that lists mistakes.** `Tutor.record_lesson_recall_mistakes()` introduces the new pairs of the mistakes (see [Repetition schedule](repetition-schedule.md#mistakes-in-a-lesson-recall)).
- **A failed generation.** `Tutor.record_lesson_recall_failure()` marks the day, so the learner doesn't lose the streak with practice because of the model (see [Failed model calls](#failed-model-calls)).

None of these changes what the learner sees. So if a step raises an error, the bot records it on the span and still sends the verdict or the message.

The first answer of a lesson recall marks the day of the streak in which it comes. If the web app starts a new day of the streak during a lesson recall in the bot, a later answer of this lesson recall doesn't mark the new day. This case is rare, and marking every answer would cost a write each.

One more mark comes with the answer that finishes a lesson, in the `check_out()` of that answer. If the summary gets the button that starts the lesson recall, `Tutor.record_lesson_recall_offered()` marks the day. One call of `offers_lesson_recall()` decides both the button and the mark, so they can't disagree.

### Late results

After a model call, the handler reads the FSM data again. It continues only if the same `lesson_recall_id` is there, the state is the one that it set before the call, and after a check the sentence is the same. Otherwise a command, a button or a second message moved the chat on during the call, and the bot drops the result. A button tap during a check gets a busy notice.

### Two taps on the start of a lesson recall

A second fast tap on the button of the summary (`LESSON_RECALL`) can come before the first tap has removed the button. Without a check, the bot would generate the lesson recall twice, and both generations would count toward the daily limit. So the bot sets `generating` before its first call to Telegram, and a tap in this state gets a busy notice. A tap in a later state of the lesson recall gets no reply, so the current lesson recall goes on. A tap more than 60 seconds after the start of the generation starts the lesson recall again, because the bot treats the call as lost (see [Failed model calls](#failed-model-calls)).

The same race exists between the two buttons of the summary. A tap on the skip button after a tap on the start gets no reply while the lesson recall is `generating`, unless the wait is lost, or in a later state. So the paid generation isn't lost. The skip removes `finished_lesson` before its first call to Telegram, so a tap on the start after it shows the next exercise and doesn't generate. A tap on the start can still read the FSM data before the skip writes it. So the start reads `finished_lesson` again before the model call, and without it the start stops and leaves `generating`. A skip after a lost generation clears the exercise state, as a lost generation is over. Otherwise the chat stays in `generating` when nothing is left for today, and the next message reports a failed generation, which protects the streak with practice although the learner skipped.

The check reads the FSM data and doesn't lock it. So two taps at almost the same time can still both start a lesson recall (see [#249](https://github.com/pauk-slon/immer-wiederholen/issues/249)).

### Failed model calls

A failed generation shows an error message with "Next exercise". It also marks the day of the streak, so it doesn't reset the streak with practice (see [The data](#the-data)). The learner can't get the lesson recall now, so the bot lets them go on, with no retry loop. The lesson had no recall after its answers, so after a failed generation the learner doesn't practice the lesson's mistakes at once. The pairs with a wrong answer are still due again today, and failures are rare, so the bot doesn't offer a recall instead. After a failed check, the answer stays in `lesson_recall_answer`, and "Check again" sends it to the model again. The learner can also type a new translation or skip the sentence. The button that skips the sentence does the same as "I don't know", but its label doesn't say "I don't know", because the learner gave a translation.

A restart of the bot during a model call loses the call, and the chat stays in `generating` or `checking`. If a message comes more than 90 seconds (`_LOST_WAIT_SECONDS`) after the call started, the bot treats the call as lost. 90 seconds is well above both model timeouts. The bot then shows the same message as after a failed generation or a failed check.

## Chat settings

| Setting | FSM key | Set by | Used by |
|---|---|---|---|
| language | `language` | the `/language` menu, `/start` in a new chat (from the link or the app language) | every reply, the reminder |
| topic selection | `topic_areas`, `topic_groups` | `/topics`, a `/start` deep link in a new chat | the choice of what to show, the reminder (see below) |
| lesson size | `lesson_size` | `/lesson` | the choice of a new lesson (see [The /lesson setting](#the-lesson-setting)) |
| reminder interval | `remind_after_hours` | `/reminders` | the reminder (see [The /reminders setting](#the-reminders-setting)) |

The settings are lasting chat state. **Add a new setting to `_LASTING_CHAT_STATE_KEYS`**, or the setting is lost after every exercise. [Storage and identity](storage.md#chat-state) lists all keys of the lasting chat state. `/reset` doesn't change settings.

### The /language setting

`/language` shows one button for each language of the course, in the order of `languages` in `course.yaml` (see [Course format](course-format.md#courseyaml)). The current language has a mark. Each button has the name of its language in that language itself, so a learner who doesn't read the current language still finds the correct button. It is a menu, not a switch. A second switch gives the first language again, so a switch isn't a clear choice, and it doesn't work with a third language.

A tap calls `choose_language()` in [`language_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/language_settings.py). It stores the language and `language_settled`, with the value `True`. `language_settled` means that the bot offers no other language. **After `/start`, only `choose_language()` changes the language of a chat.** So every choice sets `language_settled`, also a choice of the current language. The offer in `/start` also chooses the language with `choose_language()` (see [The offer in /start](#the-offer-in-start)). The delayed offer reads `language_settled`, so that the bot doesn't offer another language to a learner who chose one. The delayed offer also sets it (see [The delayed offer](#the-delayed-offer)).

A callback with a language that the course doesn't have changes nothing.

A chat can have a stored language that the course doesn't have, because the course removed it. Then the bot shows the default language of the course (`default_language`, see [Course format](course-format.md#courseyaml)), as for a chat without a stored language (see [Onboarding](#onboarding)). It doesn't change the stored language, so the learner gets the language back if the course adds it again. `get_language()` in [`l10n.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/l10n.py) makes this decision, so every reply gets it.

### Onboarding

A new chat is a chat that has no FSM data yet. A `/start` in a new chat is its onboarding, with a link or without one. It does three things:

- It sets the language (see [The language of a new chat](#the-language-of-a-new-chat)).
- It selects the topic groups of a link (see [Topic groups from a link](#topic-groups-from-a-link)).
- It stores `boarded_at`, the time in UTC as ISO 8601. [`onboarding.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/onboarding.py) writes and reads the key. The delayed offer of the app language counts days from `boarded_at` (see [The delayed offer](#the-delayed-offer)).

A `/start` in a chat that the learner already uses isn't an onboarding and changes none of these. So `boarded_at` keeps the date when the learner came to the bot.

A missing `language` key isn't enough to find a new chat. An older chat can have no stored language. Such a chat uses the default language of the course (`default_language`, see [Course format](course-format.md#courseyaml)).

Empty FSM data also doesn't always mean a new chat. When an exercise ends, the bot keeps only the lasting chat state. So a chat that never stored a lasting key, for example a chat that never stored its language, has empty FSM data after an exercise. The bot can't tell such a chat from a new chat, so its next `/start` is an onboarding. Such chats are very rare.

Older chats have no `boarded_at`. The bot doesn't fill it in later, for example from the earliest `introduced_at`, because such a date is only approximate.

### The language of a new chat

In a new chat (see [Onboarding](#onboarding)), `/start` sets the language:

- **A link with a language of the course,** such as `t.me/<bot>?start=en`, sets this language.
- **Without such a link,** the chat gets the app language, the language of the learner's Telegram app (`language_code` of the sender), if the course has it. Otherwise it gets the default language of the course.

A link with a language of the bot that the course doesn't have counts as a link without a language. `get_new_chat_language()` in [`language_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/language_settings.py) makes this decision.

The bot stores the language at once. `/start` never changes the language of a chat that the learner already uses (see [The /language setting](#the-language-setting)). A Russian-speaking learner who taps a link on an English page must not get English without a warning.

A link has a language only where the learner chose it. A link on a page of the landing site carries the language of the page. The links in the README and in the docs have no language, so the learner gets the app language. The docs are in English, but that isn't the choice of the learner.

A learner who can't read the greeting has no reason to stay. So the default language of the course must be a language that most learners read (see [Course format](course-format.md#courseyaml)). The bot also sets its menu and descriptions in the default language as the default for every other app language (see [Configuration](configuration.md#what-the-bot-changes-in-its-telegram-profile)). `telegram.user.language_code` records the app language on the spans of messages, buttons, widget queries and chat member changes (see [Tracing](tracing.md#what-gets-traced)).

#### The offer in /start

A learner can also come to a page in another language by chance. So when a link sets a language, and the app language is different and the course has it, the greeting offers the app language. The offer is in the app language, because the learner possibly doesn't read the language of the link. `get_language_to_offer()` in [`language_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/language_settings.py) gives the language to offer.

The button of the offer chooses the app language with `choose_language()`, so it also sets `language_settled`. Then the bot replaces the greeting with the greeting in the new language. It doesn't use the short result of the `/language` menu, because then the learner loses the greeting.

The offer needs no state. Only `/start` in a new chat makes it, and after the button the language of the chat is the app language. Without a link, a new chat gets the app language, or the course doesn't have the app language. So there is nothing to offer.

#### The delayed offer

A learner can miss the offer in `/start` and keep practicing in another language without knowing that the course has the learner's own language. So the bot offers the app language once more, in the summary of a lesson, when all of these are true:

- The chat has `boarded_at`, and 3 days or more passed since then (`DELAYED_OFFER_AFTER`).
- `get_language_to_offer()` gives a language.
- The chat has no `language_settled`.

`get_delayed_language_offer()` in [`language_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/language_settings.py) makes this decision.

One day after `/start` is too early, because the learner possibly skipped the first offer on purpose. A week is too late, because new learners usually leave in the first days.

The offer has no button. A button doesn't fit into the summary, because the summary of a lesson with a lesson recall has the buttons that start and skip the lesson recall. In such a summary, the offer comes before the line about the lesson recall, so that line stays right above its buttons. A message of its own with a button doesn't work either, because the bot tracks only one message with buttons (see [Pending inline buttons](#pending-inline-buttons)) and can't remove that button later. So the offer is a line in the app language with the `/language` command.

After Telegram accepted the summary with the offer, the bot sets `language_settled`, so the offer comes once. If Telegram doesn't accept the summary, the offer comes again after the next lesson. A lesson without a summary doesn't use up the offer, so it comes with a later summary.

A chat without `boarded_at` gets no delayed offer. It started before the bot stored `boarded_at` for new chats, so its learner has used the bot in its language for a long time. Such a learner most likely reads this language, even with Telegram in another language.

The delayed offer comes only after a lesson, not with a reminder. The app language comes only with an update from the learner, and the reminder worker has no update.

### Topic selection

`/topics` shows a button per area, and under it a button per topic group of the area. A tap on a topic group selects or deselects it. A tap on an area selects all its topic groups, or deselects them if all are selected. Each tap saves the selection at once.

A learner who selected nothing has the [empty selection](glossary.md#the-course), the topic groups of the areas without `opt_in`. So a course can add an area, such as vocabulary, that reaches only the learners who select it.

The bot stores the selection in two lists. `topic_areas` has the areas whose topic groups are all selected. `topic_groups` has the other selected topic groups. A stored area includes the topic groups that the course adds to it later. A selection that is the empty selection is stored as two empty lists, so it also gets the topic groups that the course adds later. The same selection is always stored the same way, whichever buttons made it, from `/topics` and from a [link](#topic-groups-from-a-link) alike. For example, the last topic group of an area that the learner checks moves the area into `topic_areas`.

[`topic_selection.restrict_to_selected_groups()`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/topic_selection.py) limits the course to the selected topic groups with `Course.restricted_to()`. It ignores ids that the course no longer has. If none of them exists any more, the learner gets the empty selection, not nothing.

In `/topics`, a checked box shows that the exercises come from this topic group. An area is checked when all its topic groups are. An area with only some of its topic groups checked shows how many. Without the count, it would look the same as an area with none. The count comes right after the title of the area, because Telegram cuts a long button at its end. The button of an area starts with a mark, because Telegram centers every button in one column, and the area would look like one more topic group. A tap on a topic group of the empty selection unchecks only this topic group, and the others stay, so a check never disappears without a tap on it. The last checked topic group can't be unchecked. An area can't be unchecked either if no topic group outside it is checked. Otherwise nothing would be selected, and the learner would get the empty selection again. The bot says so in a short notice. In a course with more than one area, the notice of an area asks for a topic from another area first. A choice of one option, such as `/lesson` or `/reminders`, uses different marks from a choice of several, such as `/topics`, so the learner sees whether one or several options can be chosen.

The summary after "Done" says that the exercises cover all topics when every topic group is selected. Otherwise it names an area whose topic groups are all selected as a whole, not each of its topic groups. The greeting of a link names the topic groups in the same way. An old `/topics` message can still have the "All topics" button of an earlier version. A tap on it shows the current buttons.

The bot applies the selection where it picks something to show. These places are `/wiederholen`, the "next" and "one more lesson" buttons, and the reminder, so no learner gets a reminder about groups that they deselected. The bot intentionally doesn't apply the selection in two places:

- **`/progress`.** It shows the learner's progress in all topic groups, not only today's focus. Only a topic group of an area with `opt_in` needs the selection or an answer (see [Groups](repetition-schedule.md#groups)).
- **Answer checks.** The bot checks an exercise that it already showed against the full course, so a chain into an unselected group still schedules progress there.

`/progress` puts the topic groups under the headings of their areas. With only one area shown, it has no headings, because a heading only tells areas apart. An area without shown topic groups has no heading.

The daily limit on new words counts the new words of all topics, selected or not. Only review words of the selected topic groups count for it (see [Repetition schedule](repetition-schedule.md#the-daily-limit-on-new-words)).

### Topic groups from a link

The landing site links to the bot from each grammar page, so that the learner continues with the topics of the page (see [#345](https://github.com/pauk-slon/immer-wiederholen/issues/345) and [ADR 0029](adr/0029-start-payload-selects-topic-groups.md)). The payload of the link is the language, then group ids, separated by `-`. The language can be left out. For example, `t.me/<bot>?start=ru-verb_government-prepositions` selects two groups, and `t.me/<bot>?start=prepositions` selects one group without a language. [Course format](course-format.md#topicsyaml) says which group ids a link can carry.

`/start` applies the payload only to a new chat (see [Onboarding](#onboarding)). It saves the groups as `/topics` would (see [Topic selection](#topic-selection)), so `/topics` shows them and the learner can change them. The bot skips a group id that the course doesn't have. If the course has none of the groups, the learner gets the greeting without topics. The language and the groups apply independently. A payload without a language of the course still selects its groups, and the chat gets the same language as a chat from a link without a language (see [The language of a new chat](#the-language-of-a-new-chat)).

After groups from a link, the greeting also shows the selected groups and points to `/topics`. Without these lines, a learner could think that the bot has no other exercises.

## Reminders

A separate process, [`python -m wiederholen.bot.reminder`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder.py), sends a message to learners who stopped answering and have something to practice. It is a separate process, not a task inside the bot (see [ADR 0010](adr/0010-reminders-as-a-separate-process.md)). Every 15 minutes it runs `tick()`. `tick()` checks each Telegram chat in `StudentIdentityStore` (`iter_identifiers("telegram")`). For each chat, `_remind_chat()` decides whether to send a reminder and sends it if needed.

For one chat, these steps happen in order:

1. Read the chat's FSM data. Stop if the learner has blocked the bot (see [Blocked chats](#blocked-chats)) or turned reminders off.
2. Limit the course to the selected topic groups.
3. Open the student record with `check_out()` and ask `Tutor.due_reminder(remind_after)`. Its result, the kind of reminder, goes into the `reminder.kind` attribute.
4. Remove the buttons from the chat's previous message with buttons (see [Pending inline buttons](#pending-inline-buttons)). Send the reminder. If the learner has a streak, the reminder also says how long the streak is and in how many hours it ends. The streak with practice breaks with the streak, so it needs no reminder of its own. The hours are rounded up, so the last hour shows as 1 hour, not 0. The longest `/reminders` interval is 24 hours. So if the last answer finished a lesson, a streak has at least 12 hours left when the reminder comes. After an answer in an unfinished lesson, the streak can have less time left, because it counts from the last finished lesson.
   The reminder has the "Start" button. Unless the streak ends too soon, it also has the "Remind me later" button (see [Snooze](#snooze)).
5. If Telegram accepts the message, call `Tutor.record_reminder_sent()`. Only this step changes the student record, so the record is saved only in this case.

If one chat fails, the reminder logs the error and continues with the next chat.

### When a reminder is due

`Tutor.due_reminder(remind_after)` makes the decision, so the rule stays with the rest of the schedule. It returns the kind of reminder (`usual`, `streak`, `comeback` or `snoozed`) or `None`. For `snoozed`, see [Snooze](#snooze). Every reminder needs these conditions:

- **The learner has answered at least once.** A learner who pressed `/start` and never answered never gets a reminder.
- **There's something to practice.** A review is due, or new material is available. Here the daily limit on new words doesn't count. A learner at the daily limit on new words who has overdue reviews should still get a reminder.

A **usual reminder** also needs these conditions:

- **The learner stopped answering.** The last answer to a main exercise was at least `remind_after` ago. Recall answers and other actions don't count.
- **No reminder since the last answer.** The bot sends one usual reminder per period of inactivity.

A **streak reminder** is for a learner with a streak of at least 2 days. It also needs these conditions:

- **The time is right.** It is the hour after the 24-hour mark since the last finished lesson. So the reminder comes at the time of day of the last finished lesson and about 12 hours before the streak ends.
- **No recent reminder.** The last reminder came at least 6 hours (`MIN_GAP_BETWEEN_REMINDERS`) before that mark, or there was none. So two reminders that the learner didn't ask for never come close together. A snoozed reminder comes an hour after the reminder that the learner snoozed (see [Snooze](#snooze)).

Usually the streak reminder is a second reminder. It comes after a usual reminder with a short interval (see [ADR 0025](adr/0025-second-reminder-for-a-streak.md)). With the default interval of 24 hours, the usual reminder comes after the mark, so there's no streak reminder. The streak reminder comes first if the learner answered in an unfinished lesson after the last finished lesson. Then the usual reminder counts from that answer and comes later (see [ADR 0027](adr/0027-streaks-count-finished-lessons.md)).

A **comeback reminder** is for a learner who didn't answer for 7 days (`COMEBACK_REMIND_AFTER`). A learner who forgot the bot otherwise never hears from it again. It also needs these conditions:

- **The time is right.** It is the hour of the day that starts at the time of day of the last answer (`COMEBACK_HOUR_WINDOW`), the same approach as for the streak reminder. When the worker misses this hour, the reminder comes at the same hour the next day.
- **The silence isn't too long.** The last answer was less than 60 days ago (`COMEBACK_REMIND_UNTIL`). A message after months of silence annoys more than it helps.
- **No comeback reminder in this period of inactivity, and no recent reminder.** The last reminder came at least 6 hours (`MIN_GAP_BETWEEN_REMINDERS`) before the 7-day mark, or there was none. After the comeback reminder, the bot doesn't write again until the next answer.

So a period of inactivity gets no comeback reminder when a usual reminder came less than 6 hours before the 7-day mark, or between two comeback hours. A usual reminder comes that late only after it was held back. This is acceptable, because the learner got a reminder.

The comeback reminder is checked before the usual reminder. A usual reminder that was held back, for example while reminders were off, could otherwise take its place. Its send would set `last_reminded_at` after the 7-day mark, and that stops the comeback reminder. The streak reminder can't come after 7 days, because a streak breaks 36 hours after the last finished lesson.

The comeback reminder acknowledges the break and ends with a hint that `/reminders` can turn reminders off. A learner who doesn't want messages can then turn them off instead of blocking the bot. It has no streak line and the same buttons as a usual reminder. A snoozed comeback reminder comes with the usual text, because the record doesn't store the kind of the snoozed reminder. See [#459](https://github.com/pauk-slon/immer-wiederholen/issues/459) for the data and the evaluation of this feature.

`due_reminder()` changes nothing. The reminder calls `record_reminder_sent()` only after Telegram accepted the message, so a failed send never counts as delivered.

### Snooze

A reminder can come when the learner can't practice. The "Remind me later" button of a reminder asks for the reminder again after the snooze interval (`SNOOZE_INTERVAL` in [`reminder_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder_settings.py), 1 hour). The snoozed reminder comes up to one poll interval later, because the worker runs every 15 minutes. It has the same text and buttons as a usual reminder, so the learner can snooze again. See [#457](https://github.com/pauk-slon/immer-wiederholen/issues/457) for the data and the evaluation of this feature.

`Tutor.snooze(interval)` stores the end of the snooze as `snoozed_until` in the student record. It doesn't start a snooze when the learner answered after the last reminder, for example in the web app. Then the bot says that the learner already practiced, and starts no snooze. When Telegram no longer gives the old message of the reminder, the bot replies with a short notice on the button instead of a message.

The reply message has the ["next" button](#button-labels-and-layout), so a learner who changes their mind can start without a command. After a started snooze, its label is "Start now". After a snooze that didn't start, its label is "Continue", because the learner practiced after the reminder and the button continues this practice. A tap doesn't cancel the snooze. Only an answer does.

A snooze is active until it ends or an answer cancels it. The snoozed reminder is due when the snooze ended, it wasn't sent yet, no answer came after the last reminder, and there's something to practice. Its send makes `last_reminded_at` later than `snoozed_until`. An answer after the last reminder cancels the snooze. Either one ends the snooze, so no code clears `snoozed_until`.

When the snooze ends and there's nothing to practice, the snoozed reminder waits. It comes when there's something to practice again, for example the next day. This is rare, and the learner sees the same text as in a usual reminder.

During an active snooze, no other reminder comes, because the learner asked for a reminder at its end. Without this rule, a streak reminder could come during the snooze, and the snoozed reminder less than an hour after it. A snooze that an answer cancelled stops nothing. If it did, it could cover the one-hour window of the streak reminder, and the learner would get no reminder before the streak ends.

The reminder doesn't show the button when the streak ends sooner than the snooze interval plus the poll interval (`Tutor.can_snooze()`). Otherwise the snoozed reminder could come after the end of the streak.

#### Two taps on Remind me later

A second tap on the same reminder, when the first tap was already saved, doesn't change the snooze and gets no reply. It only removes the buttons, in case the first tap saved the snooze and then failed before its reply. Two taps at almost the same time can both start a snooze, because the two handlers run at the same time and `check_out()` isn't atomic ([#249](https://github.com/pauk-slon/immer-wiederholen/issues/249)). Then the learner gets the reply twice. This is acceptable, because the snooze itself stays correct.

### The /reminders setting

`/reminders` offers 4, 8, 12 or 24 hours after the last answer, or off. The default is 24 hours. The bot stores the choice as `remind_after_hours`. The value `0` means off, which is different from "never chosen". "Never chosen" means the default. If the stored value is no longer offered, [`reminder_settings.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/reminder_settings.py) uses the default. The interval counts from the last answer and doesn't follow a fixed schedule (see [ADR 0011](adr/0011-remind-after-the-last-session.md)).

The setting is an interval since the last answer, not "every N hours" or "N times a day". Without a [snooze](#snooze), a period of inactivity has at most two reminders soon after the last answer and one [comeback reminder](#when-a-reminder-is-due) after 7 days. So reminders don't accumulate. The interval of `/reminders` doesn't change the 7 days. A snooze adds the reminders that the learner asks for. An active learner can get several reminders a day, one after each session. The bot doesn't handle time zones. The learner's phone can mute notifications at night.

### Blocked chats

The Bot API can't tell whether a learner has blocked the bot. Telegram reports it in only two ways. One is a `my_chat_member` update, with status `kicked` in a private chat and `member` again after an unblock. The other is a 403 error (`TelegramForbiddenError`) on the next message.

[`chat_membership.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/chat_membership.py) handles the update. It stores `bot_blocked: True` in the chat's FSM data and removes it after an unblock. aiogram subscribes to `my_chat_member` updates automatically when a handler for them exists. The reminder skips chats with the flag before it opens the student record or calls Telegram. A 403 on send also sets the flag. This covers learners who blocked the bot before this handler existed, and learners whose update was lost.

The flag isn't in `_LASTING_CHAT_STATE_KEYS`, so the end of an exercise would remove it. But a learner who has blocked the bot doesn't answer exercises. If the flag is lost anyway, the worst case is one refused message, and that message sets the flag again.

## Flood limits

The Bot API refuses a request with `TelegramRetryAfter` when a bot sends too much too fast. The error says how many seconds to wait. aiogram doesn't send the request again by itself. When the bot sends the result of an answer, the answer is already recorded, so a refused send can leave the learner without the result.

[`flood_wait.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/flood_wait.py) is a request middleware of the bot's HTTP session. `load_bot_course_and_storage()` adds it, so the bot and the reminder both have it. After a flood limit, it waits the given time and sends the request again, at most 2 times (`MAX_RETRIES`). All waits of one request together are at most 10 seconds (`MAX_WAIT_SECONDS`), because the learner waits as long for the reply. After the last retry, or if the next wait would go over this limit, the request fails with the error, as without the middleware. Each wait is a `telegram.flood_wait` event of the current span (see [Tracing](tracing.md#what-gets-traced)).

## Button labels and layout

The "next" button is the button with the `NEXT_EXERCISE` callback. Its label depends on the place:

- **"Next exercise"** is only where the next exercise is sure to come, for example under the result of an answer.
- **"Continue"** is where the button can show the waiting exercise again or continue a lesson in the middle. Examples are `/progress`, `/language`, the message after the learner saves a setting or cancels `/reset`, and the reply to "Remind me later" when the learner already practiced. Each command that ends with a message has this button. Without it, the conversation stops at a message that has no next step.
- **"Start"** is where the learner has nothing to continue. This is after the greeting of a new chat, after `/reset` and in a reminder. A reminder comes at least 4 hours after the last answer, and a lesson expires after 2 hours without activity, so a tap on a reminder always starts a new lesson. "Continue" would promise something that isn't there. In a reminder, "Start" has the `RECOMMENDED` style when "Remind me later" is next to it (see [Button styles](#button-styles)).
- **"Start now"** is in the reply to a started snooze (see [Snooze](#snooze)). It starts a new lesson like "Start". The learner just put the practice off, and "Start" alone doesn't show that the button is for a learner who changes their mind. "Now", against "in an hour" of the reply, shows it.

`make_next_button()` has no default label, so each caller must choose the label.

A message with an optional recall puts its two buttons one above the other. In Russian, both labels are long. On a narrow phone, Telegram cuts off a label that doesn't fit into half a row.

## Button styles

An inline button can have a `style`: `primary`, `success` or `danger`. The style marks the role of the button, and the Telegram app decides how it looks. A button gets a style only if it has that role, so most buttons have none. If every button had a style, a style would say nothing. Older Telegram apps ignore the field. Use the constants of [`button_styles.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/button_styles.py).

- **`RECOMMENDED`** marks the recommended step, only where the learner has a choice. A message has at most one such button. A single button gets no style. The button that ends a selection, such as "Done" in `/topics`, is the recommended step. So is "Check again" after a failed check of a translation in a lesson recall, and the button that starts a lesson recall next to the button that skips it. The buttons of the selection itself have no style. An optional step, such as "Drill" or "Try again" of a recall, is never the recommended step. The "next" button beside it has no style either. The learner decides freely, so the bot doesn't push them to the recall or away from it.
  A reminder is different. "Start" next to "Remind me later" is the recommended step, because practice is the purpose of the reminder. The snooze is a way out for a learner who can't practice now. In a recall, both ways are equal.
- **`DESTRUCTIVE`** marks an action that can't be undone. In a confirmation, the button that cancels comes first, and the `DESTRUCTIVE` button comes after it. So a learner who taps the first button out of habit doesn't do the action.
- **`success`** would mark an action that confirms a good result. No button has this role.

## Pending inline buttons

A tap on an inline button (the "next" button, "Drill", "One more lesson" and others) removes that button, because the callback handler edits its own message. A typed command doesn't remove buttons, because Telegram never tells the bot which earlier message a command replaces. Without extra work, old buttons would stay on their messages forever.

[`pending_buttons.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/pending_buttons.py) tracks one message id per chat in FSM data, `last_buttoned_message_id`. A chat has at most one active set of buttons at a time. The module has three functions:

- **`remember_buttoned_message(state, message)`.** Call it right after you send a message with an inline keyboard.
- **`forget_buttoned_message(state)`.** Call it when a callback handler removed its own buttons and attached no new ones.
- **`clear_stale_buttons(bot, chat_id, state)`.** It removes the buttons from the remembered message, if there is one, and forgets the message. It ignores a `TelegramBadRequest`, which means that the message was already edited, deleted or is too old.

Every command that the learner types calls `clear_stale_buttons()` first. These commands are `/start`, `/wiederholen`, `/progress`, `/topics`, `/lesson`, `/reminders`, `/language` and `/reset`. The reminder calls it right before it sends a message. `clear_stale_buttons()` takes a bot and a chat id, not a `Message`, because the reminder has no incoming message.

When you edit the text of a message, pass `reply_markup=` explicitly, with a new keyboard or `None`. If you edit only the text, the message keeps its old keyboard.

## Feature flags

[`feature_flags.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/feature_flags.py) changes a feature for specific chats, based on the `BOT_FEATURE_FLAGS` variable. [Configuration](configuration.md#lesson-recalls) describes its format.

At startup, `bootstrap.load_feature_flags()` parses the variable once into a `dict[str, frozenset[int]]`. `main()` passes it to `start_polling()` as `feature_flags`, so every handler that declares a `feature_flags` parameter gets it. A handler checks a chat with `has_feature(feature_flags or {}, LESSON_RECALL_UNLIMITED_FLAG, chat_id)`. The parameter defaults to `None`, so tests that don't need flags don't have to pass it.

There are two flags. `lesson_recall_unlimited` removes the [daily limit](#the-daily-limit) of the lesson recall. `check_lesson_recall_config()` checks at startup what this flag needs (see [Configuration](configuration.md#lesson-recalls)). `word_order_cards` shows exercises with a `word_bank` as cards (see [Showing an exercise](#showing-an-exercise)). The cards are a prototype for [issue #320](https://github.com/pauk-slon/immer-wiederholen/issues/320).

The flags have no storage and no admin command. To change a flag, edit the variable and restart the bot. This is enough for a few chats, such as test chats. The flags stay in the bot layer, and `wiederholen.school` never sees a chat id or a flag name.

## Hints from grammar classes

[Course format](course-format.md#hints-from-grammar-classes) describes what the learner sees and how to tag exercises. `Tutor.get_hint(exercise)` chooses the hint:

1. Collect the other words of the same topic whose `grammar_classes` overlap with this exercise's classes.
2. Keep the words that the learner knows well. Such a word has a repetition interval above one day, so the learner has answered it correctly at least once after its first answer. An interval of `0` can mean "answered wrong" or "answered once", and `1` is one success, so neither counts.
3. Return the word with the longest interval, because the learner remembers it best. Choose at random among words with the same interval. Return `None` if no word qualifies.

`get_hint()` returns only the word. The bot renders it with `Locale.grammar_class_hint`. The hint intentionally doesn't include the other word's answer. For a class like `an+Akk`, that answer would also be the answer to this question. `get_hint()` only reads the record.

The widget doesn't show these hints.

## Testing

Handler tests send updates through the real dispatcher, with a real Redis for FSM data and student records (see [Storage and identity](storage.md#testing)). They use fixtures from [`tests/plugins/aiogram.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/tests/plugins/aiogram.py) (`feed_message`, `feed_callback_query`) to send raw updates to the dispatcher. The tests mock the Telegram calls. `send_message` returns a synthetic `Message` with a `message_id` that starts at 1000 and increases, so tests of button tracking can check which message the bot remembered. Every other method returns `True`.

The reminder's tests call `tick()` directly, with no incoming update, so [`tests/bot/test_reminder.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/tests/bot/test_reminder.py) mocks Telegram in the same way by itself.

## Decisions

- [Reminders run as a separate process](adr/0010-reminders-as-a-separate-process.md) (ADR 0010)
- [Reminders count from the last session](adr/0011-remind-after-the-last-session.md) (ADR 0011)
- [A streak of 2 days or more gets a second reminder](adr/0025-second-reminder-for-a-streak.md) (ADR 0025)
- [Streaks count finished lessons, not answers](adr/0027-streaks-count-finished-lessons.md) (ADR 0027)
- [A second streak counts the days with a lesson recall](adr/0037-streak-with-practice.md) (ADR 0037)
