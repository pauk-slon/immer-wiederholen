"""A word-order exercise as a Telegram widget with tiles (#320).

The card holds the shuffled chunks in its chat data, never the correct order.
A tap on the last tile sends the order as chunk indices ("2,0,3,1") in a
widget query. The bot answers the query and writes the result into the chat
data, so the card stays answered after the app restarts.
"""

import difflib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from wiederholen.school import fold_case

CARD_HTML: Final = (Path(__file__).parent / "word_order_card.html").read_text()

# Telegram's limit for chat data and for the answer of a query
_DATA_LIMIT: Final = 1024
# Telegram's limit for the data of a query, which holds the order
_QUERY_LIMIT: Final = 64

# The answer to a query from a card that no longer waits for an answer
INACTIVE: Final = json.dumps({"x": 1})


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def question_data(tiles: Sequence[str]) -> str:
    return _dump({"t": list(tiles)})


def fits(tiles: Sequence[str], verdict: str) -> bool:
    # The longest answer holds the tiles twice, a mark on each and the
    # verdict. A long explanation leaves the card, so it doesn't count
    longest_answer = _dump(
        {"a": list(tiles), "v": verdict, "c": list(tiles), "w": list(range(len(tiles)))}
    )
    order_query = ",".join(str(index) for index in range(len(tiles)))
    return (
        len(longest_answer.encode()) <= _DATA_LIMIT
        and len(order_query.encode()) <= _QUERY_LIMIT
    )


def parse_order(data: str, tile_count: int) -> list[int] | None:
    # None unless the query names every tile once
    try:
        order = [int(index) for index in data.split(",")]
    except ValueError:
        return None
    if sorted(order) != list(range(tile_count)):
        return None
    return order


def arrange(answer: str, chunks: Sequence[str]) -> list[str] | None:
    # The chunks in the order of the answer, None if the answer isn't an
    # order of the chunks
    rest = fold_case(answer)
    left = list(chunks)
    arranged: list[str] = []
    while left:
        for chunk in sorted(left, key=len, reverse=True):
            folded = fold_case(chunk)
            if rest == folded or rest.startswith(folded + " "):
                arranged.append(chunk)
                left.remove(chunk)
                rest = rest[len(folded) :].lstrip(" ")
                break
        else:
            return None
    return arranged if not rest else None


def correct_tiles(
    answer_tiles: Sequence[str], answers: Sequence[str], word_bank: Sequence[str]
) -> list[str]:
    # The shown answer closest to the learner's order, as for a typed answer.
    # Compared by tiles, because the learner moved tiles, not letters
    given = [fold_case(tile) for tile in answer_tiles]
    orders = [
        tiles for answer in answers if (tiles := arrange(answer, word_bank)) is not None
    ]
    # The word bank in its own order is the primary answer
    return max(
        orders or [list(word_bank)],
        key=lambda tiles: difflib.SequenceMatcher(
            None, given, [fold_case(tile) for tile in tiles]
        ).ratio(),
    )


def _misplaced(answer_tiles: Sequence[str], correct_tiles: Sequence[str]) -> list[int]:
    # The tiles outside the longest common part of both orders. One tile in a
    # wrong place marks only that tile, not every tile after it
    matcher = difflib.SequenceMatcher(
        None,
        [fold_case(tile) for tile in answer_tiles],
        [fold_case(tile) for tile in correct_tiles],
        autojunk=False,
    )
    in_place = {
        block.a + offset
        for block in matcher.get_matching_blocks()
        for offset in range(block.size)
    }
    return [
        position for position in range(len(answer_tiles)) if position not in in_place
    ]


@dataclass(frozen=True)
class AnsweredCard:
    data: str
    # False if the explanation doesn't fit into the chat data. The bot then
    # sends it as a message of its own
    explanation_fits: bool


def answered_data(
    answer_tiles: Sequence[str],
    correct_tiles: Sequence[str] | None,
    verdict: str,
    explanation: str,
) -> AnsweredCard:
    # correct_tiles is None after a right answer
    data: dict = {"a": list(answer_tiles), "v": verdict}
    if correct_tiles is not None:
        data["c"] = list(correct_tiles)
        data["w"] = _misplaced(answer_tiles, correct_tiles)
    with_explanation = _dump({**data, "e": explanation})
    if len(with_explanation.encode()) <= _DATA_LIMIT:
        return AnsweredCard(with_explanation, explanation_fits=True)
    return AnsweredCard(_dump(data), explanation_fits=False)
