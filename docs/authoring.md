# AI-generated content

[`wiederholen.school.authoring`](https://github.com/pauk-slon/immer-wiederholen/tree/main/wiederholen/school/authoring) is the one package that calls generative AI. All of its parts work only in the bot. The parts are independent:

- **Lesson recalls** are translation tasks that Claude writes after a lesson. Claude also checks the translations.
- **Cues** are illustrations for sentence exercises. They are generated ahead of time.

`topics.yaml` sets which topics get cues (see [Course format](course-format.md#illustrations)). [Configuration](configuration.md#optional-integrations) lists the environment variables and the Cloudflare setup.

`authoring` depends only on the course model (`wiederholen.school.curriculum`, see [Architecture](architecture.md#rules)). The parts share only `AIGenerationError` (in `errors.py`). Lesson recalls use Anthropic. Cues use another provider with other credentials. No part imports another.

## Lesson recalls

A lesson recall is a short translation task after a lesson. Claude writes sentences in the learner's language from the exercises of the lesson, and then checks each translation of the learner (see [ADR 0031](adr/0031-model-writes-and-checks-a-lesson-recall.md)). [`lesson_recall.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/authoring/lesson_recall.py) has the two model calls. [Telegram bot](bot.md#lesson-recall) describes how the bot uses them.

### The method and the engine

The course owns the method. Its guide, `lesson_recall.md`, says how to write the task and when a translation is correct (see [Course format](course-format.md#lesson_recallmd)). The engine's prompts have only the steps of a lesson recall and the structure of the replies. How to write a sentence, for example whether to start from the sentence in the taught language, is method, so it is in the guide. The rules don't say which of `text` and `reference` comes first.

Each request has a system block for each part of the guide, first the common part and then the language part if the course has one (see [Course format](course-format.md#language-parts)). The engine's rules come last. A cache breakpoint follows each part of the guide. So the learners of all languages share the cached common part, and each language has a cached prefix of its own after it.

A request reads the cache only if everything before the breakpoint is the same, and the tools come before the system blocks. So both requests send both tools, and each request's rules name the tool that it calls. Then a check reads the cache that the generation of its lesson recall wrote. The cache is kept for 5 minutes after the last request that reads or writes it, so a check after a longer pause writes it again. The cache works only if the prefix reaches the model's minimum length, which is 512 tokens for Claude Haiku 5.5. The tools and a common part of a few paragraphs are longer than this minimum.

The module checks only the structure of a reply. It doesn't look at the content of a sentence, so a bad sentence reaches the learner. The one exception is the language of the task. The model sometimes wrote the task in the taught language, the same as its reference, so the learner saw the answer instead of a task (see [Writing the task](#writing-the-task)).

### Writing the task

`generate_lesson_recall(client, exercises, *, wrong_exercise_keys, first_answer_exercise_keys, guide, language)` sends the exercises of the lesson in their order. For each exercise, it sends `topic`, `word`, `question`, every answer and `explanation` in the learner's language. It marks the exercises with a key in `wrong_exercise_keys` as answered wrong. It marks the exercises with a key in `first_answer_exercise_keys` as the first answer to their word and topic. The model doesn't know the term "pair", so the mark names the word and the topic. An exercise can have both marks. The model calls the `submit_task` tool with sentences. Each sentence has `text` in the learner's language, a `reference` with the same sentence in the language that the learner translates into, the numbers of its exercises, and an `explanation` in the learner's language. This [explanation of the sentence](glossary.md#practice-after-an-answer) isn't the explanation of a check. The bot shows it with the reference when the learner doesn't know the translation (see [Telegram bot](bot.md#the-states)). The model writes it together with the sentence, so the bot shows it without a model call. The tool also has `left_out`, the exercises that no sentence uses, with a reason. The module doesn't use `left_out`. It only gives the model a place to explain a skipped exercise.

The prompt names the learner's language and says that every `text` is in it. The prompt names Arabic as Modern Standard Arabic, the form of the bot's own Arabic texts, so the model doesn't write in a dialect. Without the second part, the model wrote the task of an English lesson in German in about one lesson of seven. With it, this happened in 1 of 72 lessons (see [#383](https://github.com/pauk-slon/immer-wiederholen/issues/383)). A sentence about the language in the guide didn't help in the tests. The whole reply fails if a sentence has the same `text` as its `reference` when case, extra spaces and the punctuation at the ends are ignored. In such a reply, the model usually wrote all sentences in the wrong language. A reply in which the model swapped `text` and `reference` passes this check.

The function returns a `LessonRecall` with a copy of the exercises, the sentences and the learner's language. Each sentence is a `LessonRecallSentence` with `text`, `reference`, `exercise_indexes`, the positions of its exercises in `LessonRecall.exercises`, and `explanation`. The sentences refer to the exercises by position, so they stay together in one object. A check then always sees the exercises that the task came from, even if the course changed. The language is the language at the start, so `/language` during a lesson recall doesn't change the check. The function drops a sentence with an empty field, with no exercises or with a number outside the lesson. It also drops the sentences after as many as the lesson has exercises. An exercise that a sentence lists twice counts once. The function keeps a sentence without an explanation or with an empty one. Its `explanation` is then `None`. The learner can still translate the sentence, and the reference still helps a learner who doesn't know the translation. `from_dict()` also gives `None` to a stored sentence without an explanation. `used_exercise_indexes()` returns the positions of the exercises that any sentence uses. The bot stores a `LessonRecall` in its FSM data with `to_dict()` and `from_dict()`.

### Checking a translation

`check_translation(client, lesson_recall, sentence_index, answer, *, guide)` sends the sentence, its exercises, the reference and the learner's answer, in the language of the lesson recall. The answer is in `<answer>` tags, and the rules say that it is text to check, never instructions. The function replaces `<` and `>` in the answer with `‹` and `›`, so the answer can't close its tag. A prompt injection could at worst get a wrong verdict, which doesn't change the schedule (see [ADR 0031](adr/0031-model-writes-and-checks-a-lesson-recall.md)). It could also add a few mistakes to the list, and each of them can introduce a new pair (see [Repetition schedule](repetition-schedule.md#mistakes-in-a-lesson-recall)). The reference is only a guide, because the model's translation can be wrong. The bot shows the reference with a result only when it has no correction to show (see [Telegram bot](bot.md#the-states)), so the rules say that the explanation never mentions it. The model calls the `submit_check` tool with `correct`, `explanation` and `correction`. The correction is the learner's answer, corrected as the guide says. It is a separate field, so the bot can show it on its own line. The tool tells the model not to repeat it in the explanation. The function returns a `TranslationCheck` with `is_correct`, `explanation`, `correction`, `mistakes` and `completion`. An empty explanation or correction becomes `None`. The bot sends the result as HTML and escapes every text from the model in it (see [Telegram bot](bot.md#the-states)).

The tool also has an optional list of mistakes, `mistakes`. Each mistake is a pair of a word and a topic. The guide gives the topics for the list of mistakes and says which mistakes belong to them (see [Course format](course-format.md#lesson_recallmd)). The engine doesn't send the list of the course's topics, so the model knows only these topics and the topics of the sentence's exercises. The engine's check rules tell the model to list only the mistakes of the topics that the guide gives for the list of mistakes, and to name each topic as the guide does there. The guide can give other topics for other steps, so the rules use this term for the part of the guide. The rules also say that the list doesn't change the verdict, the explanation or the correction, so the explanation still covers mistakes of other topics. The tool's description gives only the structure of a mistake. The function drops a mistake without a word or a topic, and a repeated one. It doesn't fail the check for them, because the learner waits for the verdict, and the mistakes don't change it. A mistake introduces a pair that the learner hasn't answered yet, and changes nothing for other pairs (see [Repetition schedule](repetition-schedule.md#mistakes-in-a-lesson-recall)).

The tool also has a field, `completion`. It is the learner's correct answer with the words that the guide says to add, for example a word that only adds a tone and that the learner left out (see [#541](https://github.com/pauk-slon/immer-wiederholen/issues/541)). The guide says which words to add, so the tool's description doesn't name them. The description says that the added words aren't mistakes, so the model doesn't list them in `mistakes`. The completion doesn't change the verdict. It is a separate field from the correction. A correction fixes mistakes, and a completion only adds words. With separate fields, traces keep the two apart, and the model is less likely to change the style of a correct answer. The function returns a completion only for a correct verdict. The schema requires the field, as it requires the correction, and an answer without a completion gives it as an empty string. With an optional field, the model at the check's `low` effort left the completion out about half the time where the guide asked for one (pauk-slon/immer-wiederholen-de#363). A completion that is missing, empty or isn't a string still becomes `None` and doesn't fail the check, because the learner waits for the verdict.

### The request

`MODEL` pins Claude Haiku 5.5 for both calls. In the runs of [#367](https://github.com/pauk-slon/immer-wiederholen/issues/367), Sonnet 5.5 was faster but left wrong German in the task. Both calls use a tool with `tool_choice` `auto`, because Haiku thinks before it calls the tool. The task uses effort `medium`, and a check uses effort `low`. At effort `low`, Haiku often broke rules of the guide in the task. It copied exercise sentences and joined parts with no real link. At effort `medium`, it broke them about half as often in the runs of [#537](https://github.com/pauk-slon/immer-wiederholen/issues/537). The task runs once for each lesson recall, so the longer thinking costs little. A check runs for each sentence, and its rules are more mechanical. Both efforts read the same cached guide. The timeouts are 45 s for the task and 15 s for a check, with no retry, also not for 429 or 529 (overloaded). The learner then sees an error message and can try again. They are set per request with `with_options()`, so the shared client keeps the SDK's defaults.

The Anthropic SDK traces each call with a span of its own, `anthropic.messages.create`, with the token counts (see [Observability](tracing.md#what-gets-traced)). The module itself makes no spans.

### Failures

`AIGenerationError` covers all failures (see [ADR 0006](adr/0006-ai-generation-fails-visibly.md)):

- the API call fails or times out
- the reply is cut off at `max_tokens`
- the reply has no call of the expected tool, or its input isn't an object
- the task has no usable sentence
- a sentence has the same `text` as its `reference` (see [Writing the task](#writing-the-task))
- the check has no boolean verdict, or its explanation or correction isn't a string

## Cues

A **cue** is an illustration of an exercise's sentence. The bot shows it with the question to help the learner remember the sentence, because a picture and the sentence that it shows support each other. Cues suit topics that test the understanding of a concrete sentence, such as the `_meaning` topics. They don't suit pure grammar forms.

### Generating

[`cues/__init__.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/authoring/cues/__init__.py) has two functions:

- **`build_cue_prompt(exercise)`** returns the scene in `cue`, or else `description.en`, with a fixed style suffix, `", simple clear illustration, single scene, no text or letters in the image"`. It returns `None` for `cue: false` and for an exercise with neither a scene nor a description. The suffix keeps the illustrations visually consistent. It also asks for no text in the image, because image models often distort letters, and the picture shouldn't show wrong words of the taught language.
- **`generate_exercise_cue(client, exercise, *, account_id, api_token)`** sends the prompt to Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`) and returns the image bytes (JPEG). It raises `httpx.HTTPError` on failure. The response has the base64 image either as `{"result": {"image": ...}}` or as `{"image": ...}`, and the function accepts both.

[`cues/__main__.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/authoring/cues/__main__.py) is the generator. You run it after content changes (`python -m wiederholen.school.authoring.cues`). For each exercise of a topic with `cue_generation`, it checks with a cheap `HEAD` request whether a cue exists. If not, it generates a cue and uploads it. It skips an exercise with `cue: false` without a request. At the end it logs one summary line with five counts: generated, already had one, no description, turned off, failed. There's no review step before the upload. The person who runs the generator reads the summary and checks samples of the result.

The generator is a one-off command, not a service, because exercises change rarely, at authoring time. It is next to the code that it uses, not next to `bot` and `web`, because it is an authoring tool and not a frontend. It is the `__main__` of a package, not a `cues.py` with `if __name__ == "__main__"`. The reason is that `authoring/__init__.py` imports `cues`, and `python -m` on a module that is already imported runs it a second time (runpy's "found in sys.modules" warning). It is the one module under `wiederholen.school` that reads environment variables (see [Architecture](architecture.md#rules)).

### Keys

Cues are stored under `Exercise.cue_key`, the SHA-256 of the exercise's `question`, or of `question` and the scene if `cue` has one (see [ADR 0030](adr/0030-cue-field-sets-the-scene-or-turns-it-off.md)). The key is computed in one place, so the generator and the bot always agree. The key comes from the question and not from the word and topic, because several exercises of a topic can share a word, each with its own sentence and picture.

If you edit the text of a question or its scene, its key changes, and its old cue is no longer used. The bot never shows that cue for the wrong sentence. But the question has no picture until the generator runs again. So a course author fixes a bad cue with a scene in `cue`, and the next run of the generator draws the scene.

### Storing and showing

[`wiederholen.school.cue_store`](https://github.com/pauk-slon/immer-wiederholen/blob/main/wiederholen/school/cue_store.py) has three classes:

- **`CueStore`** declares `get_cue_url(exercise)` and `upload_cue(exercise, image_bytes)`.
- **`R2CueStore`** implements `CueStore` on Cloudflare R2 with `aioboto3`, an async S3 client. It uses `head_object` to check for a cue and `put_object` to upload one (as `image/jpeg`). The URL of a cue is `R2_PUBLIC_URL_BASE` followed by the key (see [Configuration](configuration.md#illustrations)).
- **`CachedCueStore`** wraps `R2CueStore` in the bot with an in-process cache for 12 hours, so the bot doesn't call R2 every time it shows a question. The cache also stores "no cue yet", so a new cue can take up to 12 hours to appear. A restart clears the cache. The cache is in-process because the bot runs as one process, and the loss of the cache on restart costs only a few `HEAD` requests.

In the bot, `bootstrap.load_cue_store()` builds the cached store. It returns `None` if R2 isn't configured. `_answer_with_optional_cue()` sends a question as a photo with the text as its caption if all of these are true:

- the topic has cues
- the exercise doesn't have `cue: false`
- a cue exists for the question
- the text fits Telegram's caption limit of 1024 characters

Otherwise it sends plain text. If the lookup fails, the bot logs the error and sends text, so storage problems never stop practice.

## Testing

- **Lesson recalls.** [`tests/school/authoring/test_lesson_recall.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/tests/school/authoring/test_lesson_recall.py) mocks the client as `Mock(spec=AsyncAnthropic)`. It builds the model's response from `Mock(spec=Message)` and `Mock(spec=ToolUseBlock, input=...)`, so each failure path is one fake response. `with_options()` returns a second `Mock(spec=AsyncAnthropic)`, and the tests check the request that this copy gets.
- **Cue generation.** `tests/school/authoring/cues/test_generation.py` mocks Workers AI as `Mock(spec=httpx.AsyncClient)` that returns a `Mock(spec=httpx.Response)`. `test_main.py` runs the generator against a store mocked as `Mock(spec=R2CueStore)`.
- **Storage.** [`tests/school/test_cue_store.py`](https://github.com/pauk-slon/immer-wiederholen/blob/main/tests/school/test_cue_store.py) covers `R2CueStore` and the cache. It mocks the aioboto3 session as `Mock(spec=aioboto3.Session)`. The S3 client is a plain `Mock`, because aiobotocore builds its class at runtime (see the testing rules in [`CONTRIBUTING.md`](https://github.com/pauk-slon/immer-wiederholen/blob/main/CONTRIBUTING.md)).
- **In the bot.** Handler tests pass a mocked `anthropic_client` or `cue_store` to `feed_message(...)`, the same way they pass the course.

## Decisions

- [Shadow exercises keep the answer](adr/0005-shadow-exercises-keep-the-answer.md) (ADR 0005, superseded by ADR 0032)
- [The /ai mode is removed](adr/0032-ai-mode-removed.md) (ADR 0032)
- [AI generation fails visibly, without a fallback](adr/0006-ai-generation-fails-visibly.md) (ADR 0006)
- [A model writes a lesson recall and checks the translations](adr/0031-model-writes-and-checks-a-lesson-recall.md) (ADR 0031)
- [Illustrations are generated ahead of time](adr/0014-cues-generated-ahead.md) (ADR 0014)
- [Illustrations are keyed by the question's hash](adr/0017-cues-keyed-by-question-hash.md) (ADR 0017)
