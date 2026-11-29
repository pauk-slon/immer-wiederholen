"""Waits out a flood limit of the Bot API and sends the request again (see
docs/bot.md)."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Final

from aiogram import Bot
from aiogram.client.session.middlewares.base import (
    BaseRequestMiddleware,
    NextRequestMiddlewareType,
)
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import Response, TelegramMethod
from aiogram.methods.base import TelegramType
from opentelemetry import trace

MAX_RETRIES: Final = 2
# All waits of one request together. A longer wait keeps the learner without
# a reply for too long
MAX_WAIT_SECONDS: Final = 10


class FloodWait(BaseRequestMiddleware):
    def __init__(
        self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    ) -> None:
        self._sleep = sleep

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[TelegramType],
        bot: Bot,
        method: TelegramMethod[TelegramType],
    ) -> Response[TelegramType]:
        retries = 0
        waited = 0
        while True:
            try:
                return await make_request(bot, method)
            except TelegramRetryAfter as error:
                if (
                    retries == MAX_RETRIES
                    or waited + error.retry_after > MAX_WAIT_SECONDS
                ):
                    raise
                retries += 1
                waited += error.retry_after
                trace.get_current_span().add_event(
                    "telegram.flood_wait",
                    attributes={
                        "telegram.method": method.__api_method__,
                        "telegram.retry_after": error.retry_after,
                    },
                )
                await self._sleep(error.retry_after)
