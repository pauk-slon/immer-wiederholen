import logging
from collections.abc import Sequence
from typing import Final, NamedTuple

import httpx

logger = logging.getLogger(__name__)

_GRAPH_API_URL: Final = "https://graph.facebook.com/v23.0"
BUTTON_TITLE_MAX: Final = 20
LIST_ROW_TITLE_MAX: Final = 24
MAX_BUTTONS: Final = 3
MAX_LIST_ROWS: Final = 10
LIST_ROW_DESCRIPTION_MAX: Final = 72


class ListRow(NamedTuple):
    id: str
    title: str
    description: str = ""


class CloudAPI:
    def __init__(
        self,
        token: str,
        phone_number_id: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=f"{_GRAPH_API_URL}/{phone_number_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
            transport=transport,
        )

    async def _send(self, to: str, payload: dict) -> None:
        response = await self._client.post(
            "/messages",
            json={"messaging_product": "whatsapp", "to": to, **payload},
        )
        if response.is_error:
            logger.error("Cloud API error %s: %s", response.status_code, response.text)
        response.raise_for_status()

    async def send_text(self, to: str, text: str) -> None:
        await self._send(to, {"type": "text", "text": {"body": text}})

    async def send_buttons(
        self, to: str, text: str, buttons: Sequence[tuple[str, str]]
    ) -> None:
        await self._send(
            to,
            {
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": text},
                    "action": {
                        "buttons": [
                            {"type": "reply", "reply": {"id": id_, "title": title}}
                            for id_, title in buttons
                        ]
                    },
                },
            },
        )

    async def send_list(
        self, to: str, text: str, button: str, rows: Sequence[ListRow]
    ) -> None:
        await self._send(
            to,
            {
                "type": "interactive",
                "interactive": {
                    "type": "list",
                    "body": {"text": text},
                    "action": {
                        "button": button,
                        "sections": [
                            {
                                "rows": [
                                    {
                                        "id": row.id,
                                        "title": row.title,
                                        **(
                                            {"description": row.description}
                                            if row.description
                                            else {}
                                        ),
                                    }
                                    for row in rows
                                ]
                            }
                        ],
                    },
                },
            },
        )

    async def aclose(self) -> None:
        await self._client.aclose()
