from aiogram.fsm.context import FSMContext
from aiogram.methods import EditMessageReplyMarkup
from aiogram.types import InlineKeyboardMarkup

from tests.plugins.aiogram import FeedMessage
from wiederholen.bot.commands.wiederholen import NEXT_EXERCISE
from wiederholen.bot.l10n import EN, RU


async def test_switches_ru_to_en(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="ru")
    requests = await feed_message("/language")

    assert len(requests) == 1
    assert (await state.get_data())["language"] == "en"
    assert requests[0].text == EN.language_set


async def test_switches_en_to_ru(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(language="en")
    requests = await feed_message("/language")

    assert len(requests) == 1
    assert (await state.get_data())["language"] == "ru"
    assert requests[0].text == RU.language_set


async def test_defaults_to_ru_then_switches_to_en(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    requests = await feed_message("/language")

    assert len(requests) == 1
    assert (await state.get_data())["language"] == "en"
    assert requests[0].text == EN.language_set


async def test_clears_a_stale_button_left_from_wiederholen(
    state: FSMContext,
    feed_message: FeedMessage,
) -> None:
    await state.update_data(last_buttoned_message_id=77)

    requests = await feed_message("/language")

    edits = [r for r in requests if isinstance(r, EditMessageReplyMarkup)]
    assert len(edits) == 1
    assert edits[0].message_id == 77
    # The reply's own button replaces the stale one
    assert (await state.get_data())["last_buttoned_message_id"] == 1000


async def test_offers_to_continue_in_the_new_language(
    state: FSMContext, feed_message: FeedMessage
) -> None:
    await state.update_data(language="ru")

    requests = await feed_message("/language")

    assert isinstance(requests[0].reply_markup, InlineKeyboardMarkup)
    [[button]] = requests[0].reply_markup.inline_keyboard
    assert (button.text, button.callback_data) == (EN.btn_continue, NEXT_EXERCISE)
    assert (await state.get_data())["last_buttoned_message_id"] is not None
