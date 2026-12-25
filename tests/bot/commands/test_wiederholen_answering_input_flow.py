import dataclasses

from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import IntroducePairs
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, RECALL, UserState
from wiederholen.bot.l10n import RU
from wiederholen.school import Course


async def test_correct_answer_shows_success_text(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message(exercise.answer[0], course=Course([exercise]))

    assert len(requests) == 1
    assert requests[0].text == f"{RU.correct_mark} {exercise.explanation['ru']}"


async def test_wrong_answer_shows_correct_answer(
    state: FSMContext,
    feed_message: FeedMessage,
    introduce_pairs: IntroducePairs,
) -> None:
    exercise = make_exercise(distractors=[])
    await introduce_pairs([exercise])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert len(requests) == 1
    assert requests[0].text.startswith(RU.wrong_mark)
    assert exercise.answer[0] in requests[0].text
    assert requests[0].text.endswith(f"\n\n{exercise.explanation['ru']}")


async def test_a_wrong_first_answer_is_a_first_meeting(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert requests[0].text.startswith(
        f"{RU.learn_mark} {RU.wrong.format(answer='<u>auf</u>')}"
    )


async def test_the_explanation_is_escaped(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = dataclasses.replace(
        make_exercise(distractors=[]),
        explanation={"ru": "auf + <Akk> & mehr", "en": "x"},
    )
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message(exercise.answer[0], course=Course([exercise]))

    assert requests[0].text == f"{RU.correct_mark} auf + &lt;Akk&gt; &amp; mehr"
    assert requests[0].parse_mode == "HTML"


async def test_wrong_answer_shows_every_correct_answer(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(answer=["Komm", "Komme"], distractors=[])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert "<u>Komm</u> / Komme" in requests[0].text


async def test_wrong_answer_shows_only_the_primary_answer_with_the_setting(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"], distractors=[])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("Stadte", course=course)

    assert "St<u>ä</u>dte" in requests[0].text
    assert "die Städte" not in requests[0].text


async def test_other_answer_is_correct_with_the_setting(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"], distractors=[])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("Die Städte", course=course)

    assert requests[0].text.startswith(RU.correct_mark)


async def test_next_button_after_correct_answer(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message(exercise.answer[0], course=Course([exercise]))

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        btn.callback_data
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert NEXT_EXERCISE in buttons


async def test_next_button_after_wrong_answer_without_recall(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[], recalls=False)
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        btn.callback_data
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert NEXT_EXERCISE in buttons


async def test_no_button_after_wrong_answer_with_recall(
    state: FSMContext,
    feed_message: FeedMessage,
    introduce_pairs: IntroducePairs,
) -> None:
    exercise = make_exercise(distractors=[], recalls=True)
    await introduce_pairs([exercise])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert requests[0].reply_markup is None


async def test_a_wrong_first_answer_offers_the_recall(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[], recalls=True)
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert len(requests) == 1
    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    callbacks = [
        button.callback_data
        for row in requests[0].reply_markup.inline_keyboard
        for button in row
    ]
    assert callbacks == [RECALL, NEXT_EXERCISE]
    assert await state.get_state() != UserState.recalling


async def test_recall_prompt_sent_after_wrong_answer(
    state: FSMContext,
    feed_message: FeedMessage,
    introduce_pairs: IntroducePairs,
) -> None:
    exercise = make_exercise(distractors=[], recalls=True)
    await introduce_pairs([exercise])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("falsch", course=Course([exercise]))

    assert len(requests) == 2
    assert exercise.recalls
    assert exercise.recalls[0].question in requests[1].text
    assert await state.get_state() == UserState.recalling


async def test_next_button_leads_to_input_exercise(
    state: FSMContext,
    feed_callback_query: FeedCallbackQuery,
) -> None:
    exercise = make_exercise(distractors=[])
    await state.update_data(language="ru")

    requests = await feed_callback_query(NEXT_EXERCISE, course=Course([exercise]))

    send_message = next(
        r for r in requests if hasattr(r, "text") and exercise.question in r.text
    )
    assert isinstance(send_message.reply_markup, ReplyKeyboardRemove)
    assert await state.get_state() == UserState.answering


async def test_recall_button_after_correct_answer_with_recall(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    exercise = make_exercise(distractors=[], recalls=True)
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message(exercise.answer[0], course=Course([exercise]))

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    buttons = [
        btn.callback_data
        for row in requests[0].reply_markup.inline_keyboard
        for btn in row
    ]
    assert buttons == [RECALL, NEXT_EXERCISE]


async def test_wrong_answer_with_extra_letters_strikes_them_through(
    state: FSMContext,
    feed_message: FeedMessage,
    introduce_pairs: IntroducePairs,
) -> None:
    exercise = make_exercise(answer="Kinder", distractors=[])
    await introduce_pairs([exercise])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=exercise.to_dict())

    requests = await feed_message("Kinders", course=Course([exercise]))

    assert requests[0].text.startswith("❌ Kinder<s>s</s> → Kinder\n\n")
    assert requests[0].parse_mode == "HTML"
