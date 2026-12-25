import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.methods import (
    AnswerWidgetQuery,
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageWidgetData,
    SendMessage,
    SendWidget,
)
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

from tests.plugins.aiogram import FeedCallbackQuery, FeedMessage, FeedWidgetQuery
from tests.plugins.curriculum import make_exercise
from tests.plugins.student_record_book import IntroducePairs
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE, UserState
from wiederholen.bot.feature_flags import WORD_ORDER_CARDS_FLAG
from wiederholen.bot.l10n import EN, RU
from wiederholen.school import Course, Exercise

_EXERCISE = make_exercise(
    topic="perfekt_wortstellung",
    question="Gestern ___.",
    answer="haben wir gesungen",
    distractors=[],
    word_bank=["haben", "wir", "gesungen"],
)


def _flags(chat_id: int) -> dict[str, frozenset[int]]:
    return {WORD_ORDER_CARDS_FLAG: frozenset({chat_id})}


async def _show_card(
    state: FSMContext,
    tiles: list[str],
    exercise: Exercise = _EXERCISE,
    message_id: int = 500,
) -> None:
    await state.set_state(UserState.answering)
    await state.update_data(
        shown_exercise=exercise.to_dict(),
        shown_card={"message_id": message_id, "tiles": tiles},
    )


def _order(tiles: list[str], sentence: list[str]) -> str:
    return ",".join(str(tiles.index(chunk)) for chunk in sentence)


async def test_a_word_order_exercise_comes_as_a_card_with_the_flag(
    state: FSMContext, feed_message: FeedMessage, chat_id: int
) -> None:
    requests = await feed_message(
        "/wiederholen", course=Course([_EXERCISE]), feature_flags=_flags(chat_id)
    )

    assert len(requests) == 1
    card = requests[0]
    assert isinstance(card, SendWidget)
    assert card.allow_queries
    assert card.show_caption_above_media
    assert card.caption is not None and "(" not in card.caption
    assert card.chat_data is not None
    tiles = json.loads(card.chat_data)["t"]
    assert sorted(tiles) == sorted(["haben", "wir", "gesungen"])
    data = await state.get_data()
    assert data["shown_card"] == {"message_id": 1000, "tiles": tiles}


async def test_without_the_flag_the_exercise_stays_text(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    requests = await feed_message("/wiederholen", course=Course([_EXERCISE]))

    assert isinstance(requests[0], SendMessage)
    assert "shown_card" not in await state.get_data()


async def test_a_text_question_drops_the_shown_card(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await _show_card(state, ["wir", "gesungen", "haben"])

    # Without the flag, the pending exercise comes again as text
    requests = await feed_message("/wiederholen", course=Course([_EXERCISE]))

    assert isinstance(requests[0], SendMessage)
    assert (await state.get_data())["shown_card"] is None


async def test_a_card_removes_the_answer_options_of_the_previous_exercise(
    state: FSMContext, feed_message: FeedMessage, chat_id: int
) -> None:
    options = make_exercise(word="trinken", topic="other_topic", distractors=["x"])
    await state.set_state(UserState.answering)
    await state.update_data(shown_exercise=options.to_dict())

    # The topic of the options is no longer selected, so a new exercise comes
    requests = await feed_message(
        "/wiederholen", course=Course([_EXERCISE]), feature_flags=_flags(chat_id)
    )

    removal, deletion, card = requests
    assert isinstance(removal, SendMessage)
    assert isinstance(removal.reply_markup, ReplyKeyboardRemove)
    assert isinstance(deletion, DeleteMessage)
    assert isinstance(card, SendWidget)


async def test_a_topic_with_illustrations_stays_text(
    feed_message: FeedMessage, chat_id: int
) -> None:
    course = Course([_EXERCISE], cue_generatable_topics=frozenset({_EXERCISE.topic}))

    requests = await feed_message(
        "/wiederholen", course=course, feature_flags=_flags(chat_id)
    )

    assert isinstance(requests[0], SendMessage)


async def test_a_right_order_answers_the_card(
    state: FSMContext, feed_widget_query: FeedWidgetQuery, chat_id: int
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles)

    requests = await feed_widget_query(
        _order(tiles, ["haben", "wir", "gesungen"]),
        message_id=500,
        course=Course([_EXERCISE]),
        feature_flags=_flags(chat_id),
    )

    answer, edit, buttons = requests
    assert isinstance(answer, AnswerWidgetQuery)
    assert answer.data is not None
    result = json.loads(answer.data)
    assert result["a"] == ["haben", "wir", "gesungen"]
    assert result["v"] == f"{RU.correct_mark} {RU.correct}"
    assert "c" not in result
    assert isinstance(edit, EditMessageWidgetData)
    assert edit.message_id == 500
    assert edit.chat_data == answer.data
    assert isinstance(buttons, EditMessageReplyMarkup)
    assert buttons.message_id == 500
    assert isinstance(buttons.reply_markup, InlineKeyboardMarkup)
    assert buttons.reply_markup.inline_keyboard[0][0].callback_data == NEXT_EXERCISE
    data = await state.get_data()
    assert await state.get_state() is None
    assert data["last_buttoned_message_id"] == 500


async def test_a_wrong_order_shows_the_correct_one(
    state: FSMContext,
    feed_widget_query: FeedWidgetQuery,
    introduce_pairs: IntroducePairs,
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await introduce_pairs([_EXERCISE])
    await _show_card(state, tiles)

    requests = await feed_widget_query(
        _order(tiles, ["wir", "haben", "gesungen"]),
        message_id=500,
        course=Course([_EXERCISE]),
    )

    result = json.loads(requests[0].data)
    assert result["c"] == ["haben", "wir", "gesungen"]
    assert result["w"] == [1]
    assert result["v"] == f"{RU.wrong_mark} {RU.wrong_order}"


async def test_a_wrong_first_order_is_a_first_meeting(
    state: FSMContext, feed_widget_query: FeedWidgetQuery
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles)

    requests = await feed_widget_query(
        _order(tiles, ["wir", "haben", "gesungen"]),
        message_id=500,
        course=Course([_EXERCISE]),
    )

    result = json.loads(requests[0].data)
    assert result["v"] == f"{RU.learn_mark} {RU.wrong_order}"


async def test_a_query_from_an_old_card_changes_nothing(
    state: FSMContext, feed_widget_query: FeedWidgetQuery
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles, message_id=500)

    requests = await feed_widget_query(
        "0,1,2", message_id=400, course=Course([_EXERCISE])
    )

    assert len(requests) == 1
    assert isinstance(requests[0], AnswerWidgetQuery)
    assert requests[0].data == json.dumps({"x": 1})
    assert await state.get_state() == UserState.answering.state


async def test_a_query_after_a_typed_answer_changes_nothing(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_widget_query: FeedWidgetQuery,
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles)
    await feed_message("haben wir gesungen", course=Course([_EXERCISE]))

    requests = await feed_widget_query(
        _order(tiles, ["haben", "wir", "gesungen"]),
        message_id=500,
        course=Course([_EXERCISE]),
    )

    assert len(requests) == 1
    assert requests[0].data == json.dumps({"x": 1})


async def test_a_typed_answer_to_a_card_with_distractors_removes_no_keyboard(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    exercise = make_exercise(
        topic="perfekt_wortstellung",
        question="Gestern ___.",
        answer="haben wir gesungen",
        distractors=["wir haben gesungen"],
        word_bank=["haben", "wir", "gesungen"],
    )
    await _show_card(state, ["wir", "gesungen", "haben"], exercise=exercise)

    requests = await feed_message("haben wir gesungen", course=Course([exercise]))

    assert not any(
        isinstance(getattr(request, "reply_markup", None), ReplyKeyboardRemove)
        for request in requests
    )
    assert not any(isinstance(request, DeleteMessage) for request in requests)


async def test_a_malformed_query_changes_nothing(
    state: FSMContext, feed_widget_query: FeedWidgetQuery
) -> None:
    await _show_card(state, ["wir", "gesungen", "haben"])

    requests = await feed_widget_query(
        "0,0,1", message_id=500, course=Course([_EXERCISE])
    )

    assert len(requests) == 1
    assert requests[0].data == json.dumps({"x": 1})
    assert await state.get_state() == UserState.answering.state


async def test_a_long_explanation_comes_as_a_message_with_the_buttons(
    state: FSMContext, feed_widget_query: FeedWidgetQuery
) -> None:
    exercise = Exercise.from_dict(
        {**_EXERCISE.to_dict(), "explanation": {"ru": "x" * 1100, "en": "x"}}
    )
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles, exercise=exercise)

    requests = await feed_widget_query(
        _order(tiles, ["haben", "wir", "gesungen"]),
        message_id=500,
        course=Course([exercise]),
    )

    answer, _, explanation = requests
    assert "e" not in json.loads(answer.data)
    assert isinstance(explanation, SendMessage)
    assert explanation.text == "x" * 1100
    assert isinstance(explanation.reply_markup, InlineKeyboardMarkup)


async def test_a_lesson_of_cards_ends_with_the_summary(
    state: FSMContext,
    feed_message: FeedMessage,
    feed_callback_query: FeedCallbackQuery,
    feed_widget_query: FeedWidgetQuery,
    chat_id: int,
) -> None:
    def with_long_explanation(exercise: Exercise) -> Exercise:
        return Exercise.from_dict(
            {**exercise.to_dict(), "explanation": {"ru": "x" * 1100, "en": "x"}}
        )

    second = make_exercise(
        word="trinken",
        topic=_EXERCISE.topic,
        question="Am Morgen ___.",
        answer="hat er Tee getrunken",
        distractors=[],
        word_bank=["hat", "er", "Tee", "getrunken"],
    )
    course = Course([with_long_explanation(_EXERCISE), with_long_explanation(second)])
    flags = _flags(chat_id)
    # The delayed offer of the app language comes with the summary of a card
    boarded_at = datetime.now(UTC) - timedelta(days=3)
    await state.update_data(language="ru", boarded_at=boarded_at.isoformat())

    async def answer_the_card() -> list:
        data = await state.get_data()
        card = data["shown_card"]
        word_bank = Exercise.from_dict(data["shown_exercise"]).word_bank
        assert word_bank is not None
        return await feed_widget_query(
            _order(card["tiles"], word_bank),
            message_id=card["message_id"],
            language_code="en",
            course=course,
            feature_flags=flags,
        )

    await feed_message("/wiederholen", course=course, feature_flags=flags)
    await answer_the_card()
    await feed_callback_query(NEXT_EXERCISE, course=course, feature_flags=flags)
    requests = await answer_the_card()

    *_, explanation, summary = requests
    assert isinstance(explanation, SendMessage)
    assert explanation.text == "x" * 1100
    assert explanation.reply_markup is None
    assert isinstance(summary, SendMessage)
    assert isinstance(summary.reply_markup, InlineKeyboardMarkup)
    assert summary.text != explanation.text
    assert summary.text.endswith(f"\n\n{EN.language_offer}: /language")
    assert (await state.get_data())["language_settled"] is True


async def test_a_required_recall_follows_a_card_without_buttons(
    state: FSMContext,
    feed_widget_query: FeedWidgetQuery,
    introduce_pairs: IntroducePairs,
) -> None:
    exercise = make_exercise(
        topic=_EXERCISE.topic,
        answer="haben wir gesungen",
        distractors=[],
        word_bank=["haben", "wir", "gesungen"],
        recalls=True,
    )
    await introduce_pairs([exercise])
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles, exercise=exercise)

    requests = await feed_widget_query(
        _order(tiles, ["wir", "haben", "gesungen"]),
        message_id=500,
        course=Course([exercise]),
    )

    answer, edit, recall = requests
    assert isinstance(answer, AnswerWidgetQuery)
    assert isinstance(edit, EditMessageWidgetData)
    assert isinstance(recall, SendMessage)
    assert await state.get_state() == UserState.recalling.state


async def test_the_result_comes_as_a_message_if_the_card_takes_no_buttons(
    state: FSMContext,
    feed_widget_query: FeedWidgetQuery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tiles = ["wir", "gesungen", "haben"]
    await _show_card(state, tiles)
    monkeypatch.setattr(
        Bot,
        "edit_message_reply_markup",
        AsyncMock(
            side_effect=TelegramBadRequest(
                method=EditMessageReplyMarkup(chat_id=1, message_id=500),
                message="message can't be edited",
            )
        ),
    )

    requests = await feed_widget_query(
        _order(tiles, ["haben", "wir", "gesungen"]),
        message_id=500,
        course=Course([_EXERCISE]),
    )

    result = requests[-1]
    assert isinstance(result, SendMessage)
    assert result.text.startswith(RU.correct_mark)
    assert isinstance(result.reply_markup, InlineKeyboardMarkup)
    assert (await state.get_data())["last_buttoned_message_id"] == 1000


async def test_a_question_too_long_for_a_caption_stays_text(
    feed_message: FeedMessage, chat_id: int
) -> None:
    exercise = make_exercise(
        topic=_EXERCISE.topic,
        question="Gestern ___. " + "x" * 1100,
        answer="haben wir gesungen",
        distractors=[],
        word_bank=["haben", "wir", "gesungen"],
    )

    requests = await feed_message(
        "/wiederholen", course=Course([exercise]), feature_flags=_flags(chat_id)
    )

    assert isinstance(requests[0], SendMessage)
