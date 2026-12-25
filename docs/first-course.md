# Your first course

This page shows how to make a course from the demo course and try it in your own bot. [Course format](course-format.md) describes every file and field. [Glossary](glossary.md) defines the terms.

## Before you start

You need Docker and a Telegram bot for development. The [README](https://github.com/pauk-slon/immer-wiederholen#quickstart) shows how to create the bot and start the project with the demo course. Do these steps first, and make sure that the bot replies to `/start`.

## 1. Copy the demo course

The [demo course](https://github.com/pauk-slon/immer-wiederholen/tree/main/demo) uses every field and setting, so it is a good start. Copy it into `data/` in the repository. Git ignores `data/`, so your course stays out of the repository.

```bash
cp -r demo data
```

Then set `COURSE_PATH` in `.env`, so the services load your course and not the demo course:

```
COURSE_PATH=data
```

## 2. Choose the languages

The learner reads explanations and instructions in a language of the course, and learns the taught language. Set the languages of the course in `data/course.yaml`:

```yaml
languages: [en]
default_language: en
```

Each text for the learner, such as `explanation`, then needs a key for each language in `languages`. A key for a language that isn't in the list is allowed, so the demo texts in `ru` don't stop the course from loading.

## 3. Write an exercise

Add an exercise to `data/exercises/verbs.yaml`, the file of the topic group `verbs`. This example asks for the Partizip II of `lesen` and gives four options:

```yaml
- word: lesen
  topic: partizip_ii
  level: [A1]
  question: lesen
  answer: gelesen
  distractors: [gelest, geliest, gelasen]
  explanation:
    en: "lesen — to read; Partizip II: gelesen (haben)"
```

The pair `lesen` in `partizip_ii` gets its own schedule. `partizip_ii` is already in the topic group `verbs` of `data/topics.yaml`, so you don't have to add the topic there.

## 4. Check the course

The course loads at startup, and a mistake in it stops the services. To find mistakes before a restart, load the course once:

```bash
docker compose run --rm bot python -c "from pathlib import Path; from wiederholen.school import Course; Course.load(Path('data'))"
```

If the course is correct, the command prints nothing. Otherwise it prints an error that names the field, for example a missing language in `explanation`.

## 5. Try it in the bot

Restart the services, so they load the changed course:

```bash
docker compose up -d --force-recreate
```

In your bot, send `/reset`. It deletes your schedule, so the bot shows the course from the start. Then send `/wiederholen`. The bot picks new words at random, with the easy levels first. So answer a few exercises until `lesen` comes.

## Next steps

- Put the topics into groups and link them in `topics.yaml` (see [topics.yaml](course-format.md#topicsyaml)). The exercises of a new topic group go into a new file in `exercises/` (see [exercises/](course-format.md#exercises)).
- Add recalls, so the learner types a whole sentence after an answer (see [Recalls](course-format.md#recalls)).
- Give every exercise a `level`. `/progress` estimates the learner's score only from exercises with a level.
- Write a `bot.yaml` with the name of your bot and a greeting (see [bot.yaml](course-format.md#botyaml)).
- Write a guide for lesson recalls (see [lesson_recall.md](course-format.md#lesson_recallmd)).
