import json
from typing import Final, Self

from redis.asyncio import Redis

_TTL_SECONDS: Final = 60 * 60 * 24
_SEEN_MESSAGE_TTL_SECONDS: Final = 60 * 60 * 24


class WhatsAppSessionStore:
    """The chat state of a WhatsApp number: the shown exercise, its options
    and the lesson. Like the bot's FSM data, it isn't learning state."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @classmethod
    def from_url(cls, url: str) -> Self:
        return cls(Redis.from_url(url))

    async def get(self, wa_id: str) -> dict:
        raw = await self.redis.get(f"whatsapp_session:{wa_id}")
        return json.loads(raw) if raw is not None else {}

    async def set(self, wa_id: str, session: dict) -> None:
        await self.redis.set(
            f"whatsapp_session:{wa_id}", json.dumps(session), ex=_TTL_SECONDS
        )

    async def claim_message(self, message_id: str) -> bool:
        # Meta delivers a webhook again when it doesn't get a 200 in time, and
        # check_answer() isn't idempotent
        return bool(
            await self.redis.set(
                f"whatsapp_message:{message_id}",
                1,
                nx=True,
                ex=_SEEN_MESSAGE_TTL_SECONDS,
            )
        )

    async def aclose(self) -> None:
        await self.redis.aclose(close_connection_pool=True)
