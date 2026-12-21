# Course format

A course is a directory of YAML files and one optional Markdown file. The bot and the web app load it once at startup from the directory in the `COURSE_PATH` environment variable, which defaults to `data`.

| File | Required | What it holds |
|---|---|---|
| `exercises.yaml` | yes | the exercises |
| `course.yaml` | yes | the languages of the course |
| `topics.yaml` | no | areas, topic groups, links between topics, per-topic settings |
| `bot.yaml` | no | the bot's Telegram name and descriptions |
| `lesson_recall.md` | no | the guide for a lesson recall |

[`demo/`](https://github.com/pauk-slon/immer-wiederholen/tree/main/demo) is a small working course that uses every field and setting below. Locally, `docker compose up` runs it by default.

Some features work only in the Telegram bot, not in the web widget. This page marks them **bot only**. [Your first course](first-course.md) shows the first steps, and the [Glossary](glossary.md) defines the terms.

## Texts in the languages of the course

Texts that learners read in their own language, such as explanations and instructions, come in each language of the course (see [course.yaml](#courseyaml)). The languages of the course come from the languages of the bot. These are the languages that the bot has its own interface texts for, now `ru`, `en`, `tr` and `ar`. In the tables below, `{ru, en}` means a mapping with a key for each language of the course. A key for another language of the bot is allowed, but the bot doesn't show its text. So a course can get the texts of a new language before the language goes into `course.yaml`.

```yaml
explanation:
  ru: warten auf + Akkusativ — ждать кого-то/что-то
  en: warten auf + Accusative — to wait for someone/something
```

## Words and topics

Each exercise practices one **word** in one **topic**:

- `word` is the vocabulary item, for example the verb `singen`.
- `topic` is what the exercise practices about the word. It can be a grammar point, for example `partizip_ii` (give the Partizip II form) or `partizip_ii_meaning` (use the form in a sentence). It can also be the vocabulary of a theme, for example `art_meaning` (choose the German word for a word about art).

Topics are free-form names. The code attaches no meaning to them, so a new topic needs only data, not a code change.

The project schedules repetitions for each **pair** of word and topic separately. For example, `singen` in `partizip_ii` and `singen` in `partizip_ii_meaning` have separate schedules. The links in `topics.yaml` connect such pairs (see [Linking topics](#linking-topics)).

Several exercises can belong to the same pair. Each time the pair is due, the bot and the web widget pick one of them at random. They avoid the exercise that the learner saw last.

## exercises.yaml

A list of exercises:

```yaml
- word: warten
  topic: verb_preposition
  question: Wir warten schon zehn Minuten ___ den Zug.
  answer: auf
  distractors: [für, an, um]
  explanation:
    ru: warten auf + Akkusativ — ждать кого-то/что-то
    en: warten auf + Accusative — to wait for someone/something
  recalls:
    - question: Wir warten ___ (der Zug).
      answer: [Wir warten auf den Zug.]
```

| Field | Required | Meaning |
|---|---|---|
| `word` | yes | the vocabulary item that the exercise practices |
| `topic` | yes | the grammar aspect that the exercise practices |
| `question` | yes | the text that the learner sees, such as a sentence with a `___` gap or a bare verb to conjugate. Parentheses in it hold only the material of the task (see [Parentheses](#parentheses)) |
| `answer` | yes | the correct answer, or a list of correct answers (see [Several correct answers](#several-correct-answers)) |
| `distractors` | yes, may be `[]` | wrong options. If there are any, the learner picks from `distractors` plus every answer, shuffled. If the list is empty, the learner types the answer. With [`show_primary_answer_only`](#several-correct-answers), the primary answer is the only correct option. A `word_bank` exercise uses its distractors only in the bot (see [Word order with options](#word-order-with-options)) |
| `explanation` | yes | `{ru, en}`, shown after every answer, right or wrong |
| `recalls` | no | follow-up sentences that the learner types in full (see [Recalls](#recalls)) |
| `description` | no | `{ru, en}`, shown with the question. Usually it's a translation of the sentence, so it's clear which word is meant. An illustration needs it, unless `cue` has a scene (see [`cue_generation`](#illustrations)) |
| `word_bank` | no | the primary answer split into chunks, in the correct order, for word-order exercises. Other answers must use the same chunks in another order, but a capital letter can move to another chunk, as in `Ich gehe am Montag` for the chunks `Am Montag`, `gehe`, `ich`. A frontend shuffles the chunks when it shows them. If another order exists, the shuffled order isn't one of the answers. A chunk can be several words (`im Chor`). See [Word order with options](#word-order-with-options) for how each frontend shows them |
| `cue` | no | **bot only.** The illustration of a topic with [`cue_generation`](#illustrations). A scene in English, such as `a woman staring in shock at a blank laptop screen`, makes the generator draw this scene instead of `description.en`. The learner never sees the text. `false` turns the illustration off for this exercise, for a sentence that no picture can show, such as a duration with `seit`. The course doesn't load if the exercise's topic has no `cue_generation` |
| `level` | no | the CEFR estimate of what the exercise tests, not of the sentence: one level, such as `[A2]`, or two adjacent levels, such as `[A2, B1]`, for a point between them. The values are `A1`, `A2`, `B1`, `B2`, `C1` and `C2`. New words with a low level come first most of the time, and a new word without a level counts as one of the easiest (see [Picking the next exercise](repetition-schedule.md#picking-the-next-exercise)). `/progress` estimates the level of the learner in each topic group from the answers and the levels of its exercises, and an exercise without a level doesn't count there (see [Progress](repetition-schedule.md#progress)). So give every exercise a level |
| `grammar_classes` | no | **bot only.** Labels for words that behave alike in this topic, such as the Ablaut pattern `i-a-u` shared by `singen` and `trinken` in `partizip_ii`. See [Hints from grammar classes](#hints-from-grammar-classes) |

The answer check ignores spaces around the answer and compares without case, by Unicode case folding. For example, `ss` also matches the German `ß`. Options can differ only in case, because case can change the meaning, like `Ihr` and `ihr` in German. An answer that is exactly one of the options counts only if it is one of the answers. An answer that matches only without case, for example one that the learner typed instead of choosing, counts only if it is an answer and no other option matches it too.

### Several correct answers

Some questions have more than one correct answer. For example, the `du` form of the Imperativ can end in `-e` or not, and `senden` has two Partizip II forms. List all of them in `answer`:

```yaml
- word: kommen
  topic: imperativ_du
  question: "Anna, (kommen) bitte schnell her!"
  answer: [Komm, Komme]
  distractors: []
```

All answers count as correct. The first answer is the **primary answer**. It is the form that the exercise teaches. After a wrong answer, the bot and the web widget show all answers, separated by ` / `, unless the topic sets `show_primary_answer_only` (see below). Use `explanation` to say which form is more common.

In a multiple-choice exercise, every answer is an option, so the learner sees more than one correct option. With `show_primary_answer_only`, the primary answer is the only correct option. In a `word_bank` exercise, the answers are different orders of the same chunks.

Some answers are only accepted, not taught. For example, a `plural` question is `die Stadt` and the answer is `Städte`, but a learner often types `die Städte`. Put the primary answer first in `answer`:

```yaml
- word: Stadt
  topic: plural
  question: die Stadt
  answer: [Städte, die Städte]
  distractors: []
```

Then set `show_primary_answer_only` for the topic in `topics.yaml`:

```yaml
nouns:
  title:
    ru: Существительные
    en: Nouns
  topics:
    plural:
      show_primary_answer_only: true
```

After a wrong answer, the bot and the web widget show only `Städte`, and `die Städte` still counts as correct. In a multiple-choice exercise, the other answers aren't options. Otherwise the learner could tap a correct option that the bot never shows as an answer. In the bot, a learner can also type an answer that isn't an option. It counts if it is one of the answers (see [ADR 0024](adr/0024-primary-answer-per-topic.md)).

Only the primary answer is used where the course needs one word. `chains_by_answer` schedules the topic for the primary answer, and `word_bank` gives the chunks of the primary answer in the correct order.

### Word order with options

A `word_bank` exercise can also have `distractors`. Each distractor is a wrong order of the same chunks. The frontend chooses how to show the exercise:

- The web widget shows the chunks as tiles to arrange. It doesn't use the distractors.
- The bot can't show tiles. With distractors, it offers the distractors and the answers as options, so the learner doesn't have to type the whole answer. Without distractors, it shows the chunks after the question, and the learner types the whole answer.

```yaml
- word: weil
  topic: nebensatzkonjunktion_wortstellung
  question: Ich bleibe zu Hause, weil ___.
  answer: ich krank bin
  word_bank: [ich, krank, bin]
  distractors: [ich bin krank, bin ich krank]
```

A good distractor breaks one rule of the topic, such as the place of the finite verb, so the learner compares orders that differ in this rule only. A random order teaches nothing, because the learner rejects it at once.

When you write distractors for a `word_bank` exercise, check these points:

- The distractor is wrong in the context of the question. German allows many orders with a different emphasis, such as `Ein Buch habe ich gekauft`, and the loader can't check grammar. An order that is correct belongs in `answer`.
- The distractor has the same capital letters and punctuation as the answer. Otherwise its form gives the answer away.
- The options are short. A phone shows each option on one line and shortens a long one, so options that differ only near the end look the same. Leave an exercise with a long answer without distractors.
- If an exercise of the topic has several orders in `answer`, consider `show_primary_answer_only`. Otherwise the learner sees more than one correct option.

### Recalls

A recall asks the learner to type a whole sentence with the word they just answered. For example, `Wir warten ___ (der Zug).` becomes `Wir warten auf den Zug.`

| Field | Required | Meaning |
|---|---|---|
| `question` | yes | the prompt. Parentheses in it hold only the material of the task, as in an exercise (see [Parentheses](#parentheses)) |
| `answer` | yes | the accepted sentence, or a list of accepted sentences |
| `hint` | no | `ru`, `en` or both, shown under the prompt, such as a translation of a rare word |

After a wrong answer, the learner must complete a recall before the next exercise. The exception is the first answer to a word in a topic, because the learner meets this exercise for the first time (see [ADR 0034](adr/0034-no-required-recall-on-a-new-pair.md)). After a correct answer, the recall is optional, and the learner sees a "Drill" button. Each time, one of the exercise's recalls is picked at random. If the learner answers a recall wrong and asks for another one, a different recall is picked when possible. After a wrong answer to a recall, the bot and the web widget show the recall's first accepted sentence.

The recall check ignores case, extra spaces, a final `.`, `!` or `?`, and every comma. A recall tests a form or the word order, not commas. It compares by Unicode case folding too.

### Hints from grammar classes

**Bot only.** A hint appears when the learner has learned another word with the same grammar class in the same topic. The hint names that word, and the learner taps the hint to open it.

The hint shows only the word, not its answer, because the answers can match. For example, in a class like `an+Akk` (verbs with `an` and the accusative), the other word's answer is often the answer to this question too.

An exercise can have several classes, such as a narrow class and a broad class.

### Parentheses

In a `question`, and also in a recall's `question`, parentheses hold only the material of the task. This is the text that the learner uses in the answer, often in another form. The material can be:

- a word, such as `Er kommt mit dem (frisch) Brot.`
- a phrase, such as `Er antwortet (mein Vater).`
- a sentence that the learner makes into a clause, such as `Ich suche den Mann, (das Auto gehört ihm).`

A question can have more than one pair, such as `Wenn ich Zeit (haben), (können) ich dir helfen.`

The bot and the web widget emphasize the text in parentheses, so the learner finds the material at once. Often a question has no `___` gap. Then the material also shows where the answer goes.

Don't use parentheses for other text in a question, such as the note `(z. B. im Sommer)`. The learner would see this text as the task. Put such text into `description` or into the topic's `instruction`.

### Validation

A course fails to load if:

- a `question` or a recall's `question` has nested, unpaired or empty parentheses
- `answer` is an empty list, has the same answer twice, or has an answer that is one of `distractors`
- `explanation` or `description` doesn't have a key for each language of the course, or has a key that isn't a language of the bot
- `word_bank` joined with spaces isn't the primary answer, or another answer isn't an order of the `word_bank` chunks
- a distractor of a `word_bank` exercise isn't an order of the `word_bank` chunks, or it differs from an answer or from another distractor only in capital letters
- `grammar_classes` is an empty list (omit the field instead)
- `level` isn't a list of one level or of two adjacent levels in order, such as `[A2, B1]`
- a recall's `answer` is empty, or its `hint` has a key that isn't a language of the bot

## topics.yaml

`topics.yaml` puts topics into groups. Learners choose groups with `/topics`. A learner who chooses no group has the empty selection, and the exercises come from all groups. The bot lists the groups in file order.

```yaml
verbs:                      # group id
  title:
    ru: Глаголы
    en: Verbs
  topics:
    partizip_ii:            # topic name, as in exercises.yaml
      chains: [perfekt_wortstellung]
      gates: [partizip_ii_meaning]
      instruction:
        ru: Укажите форму Partizip II
        en: Give the Partizip II form
    partizip_ii_meaning:
      cue_generation: true
    perfekt_wortstellung:   # a topic with no settings
konjunktiv_ii:
  title:
    ru: Konjunktiv II
    en: Konjunktiv II
  hide_score: true          # not shown in /progress
  topics:
    konjunktiv_ii_forms:
```

Each group has these keys:

| Key | Required | Meaning |
|---|---|---|
| `title` | yes | `{ru, en}`, the name of the group in `/topics` and `/progress` |
| `topics` | no | the topics of the group, each with its settings (see below) |
| `hide_score` | no | **bot only.** `true` leaves the group out of `/progress`. The line of a group there is its score, so the whole line goes. The topics of the group don't go to "Other topics" either (see [Progress](repetition-schedule.md#groups)). Use it for a group that isn't ready for a score, for example a new group with few exercises. The setting changes nothing else. The learner still sees the group in `/topics`, and its exercises come as usual |

The group ids are part of the links from the landing site to the bot (see [Topic groups from a link](bot.md#topic-groups-from-a-link)). A group with a new id doesn't break a link, but the link stops selecting the group. A group id must not contain `-`, because `-` separates the groups in a link. It also must not be a language of the bot, such as `en`, because the first part of a link would then select both. An id that YAML reads as a number or as `true` or `false`, such as `2024` or `yes`, needs quotes.

The course fails to load if a group id breaks these rules, or if a group's `title` or a topic's `instruction` doesn't have a key for each language of the course, or has a key that isn't a language of the bot. It also fails to load if a group or a topic has a key that isn't in its table, or if `hide_score` isn't `true` or `false`.

A topic belongs to one group at most. Learners can't choose a topic that isn't in any group, so the bot shows it only to learners who chose no group.

Each topic can have these settings, all optional:

| Setting | Meaning |
|---|---|
| `chains` | topics to schedule for the next day, for the same word, after the learner answers this topic |
| `gates` | topics to keep hidden for a word until the learner answers this topic for that word |
| `chains_by_answer` | like `chains`, but for the word that is this exercise's primary answer |
| `instruction` | `{ru, en}`, shown under every question of this topic, such as "Enter the missing word". The Russian text addresses the learner as "вы", as the rest of the interface does. For typed text, it says "напишите", as the recall prompt does, for example "Напишите пропущенное слово" |
| `cue_generation` | **bot only.** `true` gives this topic's questions illustrations (see below) |
| `show_primary_answer_only` | `true` shows only the primary answer after a wrong answer and makes it the only correct option. Every answer still counts as correct (see [Several correct answers](#several-correct-answers)) |

### Areas

An area is a part of the language that topic groups belong to, such as grammar or vocabulary. Areas are optional. A file without them has its topic groups at the top level, and the bot shows them in one list.

The loader reads areas, but the bot and the web app don't use them yet. Until then, `/topics` and `/progress` show no headings, and the empty selection includes the topic groups of every area (see [#508](https://github.com/pauk-slon/immer-wiederholen/issues/508)).

A file with areas has the key `areas` at the top level, and no other key. So `areas` can't be a topic group id. Each area holds its topic groups under `groups`. The topic groups keep the format above. The bot shows the areas, and the topic groups in each area, in file order.

```yaml
areas:
  grammar:                  # area id
    title:
      ru: Грамматика
      en: Grammar
    groups:
      verbs:                # topic group id
        title:
          ru: Глаголы
          en: Verbs
        topics:
          partizip_ii:
  vocabulary:
    title:
      ru: Лексика
      en: Vocabulary
    groups:
      art:
        title:
          ru: Искусство и музеи
          en: Art and museums
        topics:
          art_meaning:
```

Each area has these keys:

| Key | Required | Meaning |
|---|---|---|
| `title` | yes | `{ru, en}`, the heading of the area in `/topics` and `/progress` |
| `groups` | yes | the topic groups of the area, in the format above |
| `opt_in` | no | `true` leaves the topic groups of the area out of the empty selection. A learner gets them only after choosing them. This setting isn't supported yet, and the course fails to load with it (see [#508](https://github.com/pauk-slon/immer-wiederholen/issues/508)) |

An area id follows the rules of a topic group id. It also must not be the id of a topic group, because links may carry area ids next to topic group ids. A topic group id is unique across all areas, because the stored selection and the links name a topic group without its area.

The course fails to load if:

- `topics.yaml` has `areas` and another key at the top level, or `areas` is empty or isn't a mapping
- an area or a topic group isn't a mapping of its keys
- an area id breaks these rules
- an area has no `title`, has a key that isn't in its table, or `opt_in` isn't `true` or `false`
- an area's `title` doesn't have a key for each language of the course, or has a key that isn't a language of the bot
- an area's `groups` isn't a mapping, or an area has no topic group, because `/topics` would show an empty heading
- two areas have a topic group with the same id
- the course has areas, and a topic of `exercises.yaml` isn't in a topic group. The empty selection of such a course has only topic groups, so no learner would get the topic
- every area is `opt_in`, because the empty selection would have no exercises

### Linking topics

Links connect pairs of the same word, not whole topics. In the demo course:

```mermaid
flowchart LR
    A["partizip_ii · singen"] -- chains --> B["perfekt_wortstellung · singen"]
    A -- gates --> C["partizip_ii_meaning · singen"]
    D["verb_preposition · warten<br>answer: auf"] -- chains_by_answer --> E["preposition_meaning · auf"]
```

The same links apply to `trinken` and every other word with exercises in these topics.

A link **schedules** a pair for the next day. Until then, the pair isn't picked. The only exception is a lesson that started before the link (see [Repetition schedule](repetition-schedule.md#linked-topics)). The link does this only if the learner hasn't started that pair yet, and only if the course has an exercise for it. For example, without a `preposition_meaning` exercise for `auf`, the link has no effect. The link works after any answer to the source pair, right or wrong.

The pair waits a day, because on the same day the learner would answer the second topic from short-term memory.

- **`chains`**. Answering `partizip_ii` for `singen` schedules `perfekt_wortstellung` for `singen`. Without the link, the pair can appear on any day among other new material, also on the day of the answer to `partizip_ii`. With the link, it appears from the next day. Two topics may chain to each other.
- **`gates`**. The bot doesn't show `partizip_ii_meaning` for `singen` until the learner answers `partizip_ii` for `singen`. After that, the gate schedules the pair for the next day, like a chain. Use a gate when one topic makes sense only after another. For example, a sentence with a Partizip II form makes sense only after the learner has practiced the form itself. Gates are not derived from chains (see [ADR 0012](adr/0012-gates-declared-explicitly.md)).
- **`chains_by_answer`**. Answering `verb_preposition` for `warten` (answer `auf`) schedules `preposition_meaning` for **`auf`**. Use it when the next topic is about the answer, not the word.

Chains can cross groups, but gates can't. A gated topic must be in the same group as the topic that gates it. Otherwise a learner who chooses only its group could never unlock it. Two topics must not gate each other, because then neither of them would ever unlock.

[Repetition schedule](repetition-schedule.md) describes how links interact with the rest of the schedule, such as the daily limit on new words and due reviews.

### Illustrations

**Bot only.** You enable `cue_generation` for each topic separately. It has no effect until the deployment is configured for it (see [Configuration](configuration.md#illustrations)). [AI-generated content](authoring.md#cues) describes how it works.

The bot shows each question of the topic with an illustration of the sentence (a **cue** in the code). The illustration helps the learner remember the sentence. The generator makes each illustration from the scene in the exercise's [`cue`](#exercisesyaml), or else from `description.en`, so an exercise without either gets no illustration. In a course without English, give an exercise a scene in `cue` if it needs an illustration. `cue: false` turns the illustration off for one exercise. The generator runs ahead of time and stores each illustration by the hash of `question`, and of the scene if `cue` has one. If you edit the text of a question or its scene, run the generator again to get a new illustration. Illustrations suit sentence topics with a concrete scene. They don't help with pure grammar forms. A `description` alone doesn't turn illustrations on, because some descriptions exist only to make a sentence unambiguous (see [ADR 0014](adr/0014-cues-generated-ahead.md)).

## course.yaml

`course.yaml` sets the languages of the course. These are the languages of the interface that the course has texts for, not the language that the learner learns.

```yaml
languages: [ru, en]
default_language: en
```

| Key | Meaning |
|---|---|
| `languages` | the languages of the bot that the course has texts for (see [Texts in the languages of the course](#texts-in-the-languages-of-the-course)), in the order of the `/language` menu |
| `default_language` | one of `languages`, for a learner whose language the course doesn't have. Choose the language that most learners read, usually English |

`/language` offers only the languages of the course, and the web app answers a request in another language with an error. The bot shows the default language whenever the language of a learner isn't clear. A new chat gets it if the course doesn't have the language of the learner's Telegram app (see [The language of a new chat](bot.md#the-language-of-a-new-chat)). An older chat that never stored a language gets it, and so does a chat with a stored language that the course doesn't have. The bot also sets its Telegram profile in this language for every other app language. The web app uses it for a request without a language.

If you remove a language from `languages`, the chats with this language keep it stored. These learners see the default language. If you add the language again, they get it back (see [The /language setting](bot.md#the-language-setting)).

Both keys are required. A default in the code would hide a choice that the author of the course must make. The course fails to load if a key is missing, if `languages` is empty, has a language twice or has a language that the bot doesn't have, or if `default_language` isn't in `languages`.

## bot.yaml

**Bot only.** `bot.yaml` sets the bot's Telegram profile and its greeting for each language.

```yaml
info:
  ru:
    name: Immer wiederholen!
    description: Немецкая грамматика на повторе
    short_description: Немецкая грамматика на повторе
  en:
    name: Immer wiederholen!
    description: German grammar on repeat
    short_description: German grammar on repeat
greeting:
  ru: Привет! Я буду давать вам короткие уроки по немецкой грамматике. …
  en: Hi! I'll give you short German grammar lessons. …
```

The bot applies `info` to its Telegram profile on every start, for each language of the course. If the file or `info` is missing, the bot doesn't change its profile. The bot doesn't start if `info` doesn't have a key for each language of the course or has a key that isn't a language of the bot.

`greeting` is the reply to `/start`, in each language of the course. Without it, the bot uses a short greeting of its own. The bot doesn't know the subject of the course, so its own greeting doesn't name it. The bot doesn't start if `greeting` doesn't have a key for each language of the course, has a key that isn't a language of the bot, or has an empty text.

Name the subject of the course in the greeting, and say how the learner practices. For example, if the course has a [`lesson_recall.md`](#lesson_recallmd), say that the learner translates a few sentences after a lesson. The learner gets the same greeting at the first `/start` and at every later one, so don't write it only for a new learner. The greeting is plain text, so the learner sees markup characters such as `*` or `<b>` as they are.

## lesson_recall.md

**Bot only.** `lesson_recall.md` is the course's guide for a lesson recall. A lesson recall is a short task after a lesson. In the first version, the learner translates sentences from their language into the taught language (see [Glossary](glossary.md#the-course)). A model writes the sentences from the exercises of the lesson and checks each translation (see [ADR 0031](adr/0031-model-writes-and-checks-a-lesson-recall.md)).

The model gets the whole file as text, so write it for the model, in English. The guide holds the method of the course:

- the taught language, which the learner translates into
- how to write the task, such as the number of sentences and how many exercises one sentence uses
- how to write a sentence, for example whether to start from the sentence in the taught language
- what a sentence must be: new, never a copy of an exercise sentence, natural in the learner's language, without words of the taught language and without hints
- what each topic practices, so the model knows which form a sentence must contain
- when a translation is correct
- what the explanation of a wrong translation says, and in which form it addresses the learner
- how to correct a wrong translation, for example with the smallest changes to the learner's answer
- the topics whose mistakes the check lists, in a separate section

The check lists each mistake as a pair of a word and a topic of the course. The model doesn't get the list of the course's topics. So the section names each topic as `exercises.yaml` writes it and says which mistakes belong to it. It also says how to write the word, for example as the infinitive of a verb. The engine tells the model to list only the mistakes of these topics, and that the list doesn't narrow the explanation or the correction. A guide without such a section gets no mistakes. A mistake in a pair that the learner hasn't answered introduces the pair, due today (see [Repetition schedule](repetition-schedule.md#mistakes-in-a-lesson-recall)). Call the section "The list of mistakes", because the engine's rules use this term for it.

The engine adds the rest. It gives the model the exercises of the lesson, which of them the learner answered wrong, and the learner's language. It also sets the structure of the reply, and it checks only this structure. So the guide doesn't describe the reply or say which language the learner speaks. The engine has no rule about the content of a sentence. So a guide without a rule against copies can get sentences that copy the exercises.

The guide refers to the topics of the course, so it changes with them. A course without the file has no lesson recall. If `ANTHROPIC_API_KEY` is set, the bot doesn't start without the file. The course fails to load if the file is empty. The demo course has a [simple guide](https://github.com/pauk-slon/immer-wiederholen/blob/main/demo/lesson_recall.md).

## Decisions

- [Gates are declared explicitly](adr/0012-gates-declared-explicitly.md) (ADR 0012)
- [Word banks are data, not text in the question](adr/0013-word-bank-as-data.md) (ADR 0013)
- [Illustrations are generated ahead of time](adr/0014-cues-generated-ahead.md) (ADR 0014)
- [Illustrations are keyed by the question's hash](adr/0017-cues-keyed-by-question-hash.md) (ADR 0017)
- [A model writes a lesson recall and checks the translations](adr/0031-model-writes-and-checks-a-lesson-recall.md) (ADR 0031)
- [The frontend chooses how to show a word bank](adr/0036-frontend-chooses-how-to-show-a-word-bank.md) (ADR 0036)
