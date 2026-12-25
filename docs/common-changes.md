# Common changes

This page lists the steps of changes that touch several places in the code. Each section links to the page that explains the rules behind the steps.

## Add a language of the bot

A language of the bot is a language that the bot and the widget have interface texts for (see [Glossary](glossary.md#the-course)). A course can use it only after these steps.

1. Add the code of the language to `Language` in [`wiederholen/school/i18n.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/i18n.py).
2. In [`wiederholen/bot/l10n.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/bot/l10n.py), add a `Locale` with every text, and add it to `LOCALES`. Add the name of the language, written in the language itself, to `LANGUAGE_NAMES` in [`wiederholen/school/i18n.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/i18n.py). The language menus of the bot and of the WhatsApp bot show this name.
3. In the same file, add the forms of numbers. These are `_TIME_UNITS` and a case in `format_count()` and `format_score()`. A language with more than two plural forms needs its own function, as Russian and Arabic have. `ty check` reports a `match` without a case for the new language.
4. Add the English name of the language to `_LANGUAGE_NAMES` in [`wiederholen/school/authoring/lesson_recall.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/authoring/lesson_recall.py). The prompts of a lesson recall name the learner's language with it.
5. In [`wiederholen/web/static/widget.js`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/web/static/widget.js), add the widget's texts to `STRINGS`. For a right-to-left language, also add the code to `RIGHT_TO_LEFT_LANGUAGES` (see [Right-to-left languages](web-frontend.md#right-to-left-languages)).
6. In [`wiederholen/whatsapp/texts.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/texts.py), add the texts of the WhatsApp bot to `TEXTS`. If the language has a country of its own, add its calling code to [`new_chat_language.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/whatsapp/new_chat_language.py) (see [Language](whatsapp.md#language)).
7. Update the lists of languages in [Architecture](architecture.md#wiederholenbot) (`l10n` and the `texts` of `wiederholen.whatsapp`), [Course format](course-format.md#texts-in-the-languages-of-the-course) and [Web frontend](web-frontend.md#embedding-the-widget) (`lang`).

`tests/bot/test_l10n.py` checks that every language has a locale, a name and the forms of numbers. `tests/whatsapp/test_texts.py` checks that it has the texts of the WhatsApp bot.

A course shows the new language only after its author adds the language to `languages` in `course.yaml` and adds the texts (see [course.yaml](course-format.md#courseyaml)).

## Add a chat setting

1. Add a module for the command under `wiederholen/bot/commands/`, and a module for the setting next to `lesson_settings.py`. The module of the setting reads the stored value and uses the default if the value is missing or no longer offered.
2. Store the setting in the FSM data, and add its key to `_LASTING_CHAT_STATE_KEYS` (see [Chat state](storage.md#chat-state)). Without this step, the end of each exercise removes the setting.
3. Call `clear_stale_buttons()` first in the command, and `remember_buttoned_message()` after the message with the options (see [Pending inline buttons](bot.md#pending-inline-buttons)).
4. Add the setting to the table in [Chat settings](bot.md#chat-settings) and to the list of keys in [Chat state](storage.md#chat-state).

## Change the course format

1. Change the model and its validation in [`wiederholen/school/curriculum.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/curriculum.py).
2. Use the new field or setting in [`demo/`](https://github.com/pauk-slon/immer-wiederholen/tree/main/demo). `tests/school/test_demo_course.py` checks that the demo course uses every field and setting.
3. Describe the field or setting in [Course format](course-format.md), with the conditions that stop the course from loading.
4. If a field changes `Exercise.to_dict()`, check `Exercise.content_key`. A lesson finds its exercises by this key (see [Lessons](repetition-schedule.md#lessons)).

## Record a new fact in the traces

1. For a decision of `Tutor`, add a frozen dataclass to `wiederholen/school/tutoring/events.py` and emit it at the point of the decision. For anything else, add an attribute to the current span (see [Adding a span or attribute](tracing.md#adding-a-span-or-attribute)).
2. Describe the event or the attribute in [Observability](tracing.md).
3. Test it with the `tracer` and `exporter` fixtures (see [Testing](tracing.md#testing)).
