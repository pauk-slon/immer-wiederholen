import json
import zlib

import pytest

from wiederholen.bot import word_order_card


def test_the_card_fits_into_the_limits_of_a_widget() -> None:
    html = word_order_card.CARD_HTML.encode()

    assert len(html) <= 32768
    assert len(zlib.compress(html, 9)) <= 4096


def test_question_data_holds_only_the_tiles() -> None:
    assert json.loads(word_order_card.question_data(["wir", "haben"])) == {
        "t": ["wir", "haben"]
    }


def test_too_many_tiles_dont_fit() -> None:
    assert word_order_card.fits(["ein Wort"] * 10, "❌")
    assert not word_order_card.fits(["ein Wort"] * 60, "❌")


def test_the_answer_with_the_correct_order_must_fit() -> None:
    tiles = ["ein sehr langes Wort " * 2] * 15

    assert len(word_order_card.question_data(tiles).encode()) <= 1024
    assert not word_order_card.fits(tiles, "❌")


def test_the_order_of_many_short_tiles_must_fit_into_a_query() -> None:
    assert word_order_card.fits(["a"] * 24, "❌")
    assert not word_order_card.fits(["a"] * 26, "❌")


@pytest.mark.parametrize(
    ("data", "order"),
    [
        ("2,0,1", [2, 0, 1]),
        ("0,1", None),
        ("0,0,1", None),
        ("0,1,3", None),
        ("a,b,c", None),
        ("", None),
    ],
)
def test_parse_order_takes_only_every_tile_once(
    data: str, order: list[int] | None
) -> None:
    assert word_order_card.parse_order(data, 3) == order


def test_arrange_finds_the_chunks_of_an_answer() -> None:
    chunks = ["haben", "wir", "im Chor", "gesungen"]

    assert word_order_card.arrange("Wir haben im Chor gesungen", chunks) == [
        "wir",
        "haben",
        "im Chor",
        "gesungen",
    ]
    assert word_order_card.arrange("wir haben gesungen", chunks) is None


def test_correct_tiles_are_the_closest_answer() -> None:
    chunks = ["gestern", "habe", "ich", "gesungen"]
    answers = ["gestern habe ich gesungen", "ich habe gestern gesungen"]

    tiles = word_order_card.correct_tiles(
        ["ich", "habe", "gesungen", "gestern"], answers, chunks
    )

    assert tiles == ["ich", "habe", "gestern", "gesungen"]


def test_answered_data_marks_the_tiles_in_a_wrong_place() -> None:
    answered = word_order_card.answered_data(
        ["wir", "im Chor", "gesungen", "haben"],
        ["haben", "wir", "im Chor", "gesungen"],
        "❌",
        "Erklärung",
    )

    data = json.loads(answered.data)
    # Only the moved tile, not every tile after it
    assert data["w"] == [3]
    assert data["c"] == ["haben", "wir", "im Chor", "gesungen"]
    assert data["e"] == "Erklärung"
    assert answered.explanation_fits


def test_a_right_answer_has_no_correct_order() -> None:
    answered = word_order_card.answered_data(["wir"], None, "✅", "")

    assert "c" not in json.loads(answered.data)


def test_a_long_explanation_stays_out_of_the_card() -> None:
    answered = word_order_card.answered_data(["wir"], None, "✅", "x" * 2000)

    assert "e" not in json.loads(answered.data)
    assert not answered.explanation_fits
