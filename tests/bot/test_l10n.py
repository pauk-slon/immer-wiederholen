from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest

from wiederholen.bot.l10n import (
    LANGUAGE_NAMES,
    LOCALES,
    RU,
    append_streak_line,
    format_count,
    format_duration,
    format_score,
    format_wait,
    get_language,
)
from wiederholen.school import LANGUAGES, Course, Language, Streak


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (0, "0 слов"),
        (1, "1 слово"),
        (2, "2 слова"),
        (3, "3 слова"),
        (4, "4 слова"),
        (5, "5 слов"),
        (10, "10 слов"),
        (11, "11 слов"),
        (12, "12 слов"),
        (14, "14 слов"),
        (21, "21 слово"),
        (22, "22 слова"),
        (25, "25 слов"),
        (100, "100 слов"),
        (101, "101 слово"),
        (111, "111 слов"),
        (122, "122 слова"),
    ],
)
def test_format_count_ru_words(n: int, expected: str) -> None:
    assert format_count(n, "words", "ru") == expected


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (1, "1 задание"),
        (2, "2 задания"),
        (5, "5 заданий"),
        (11, "11 заданий"),
        (21, "21 задание"),
    ],
)
def test_format_count_ru_exercises(n: int, expected: str) -> None:
    assert format_count(n, "exercises", "ru") == expected


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (0, "0 words"),
        (1, "1 word"),
        (2, "2 words"),
        (11, "11 words"),
        (21, "21 words"),
    ],
)
def test_format_count_en_words(n: int, expected: str) -> None:
    assert format_count(n, "words", "en") == expected


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (1, "1 exercise"),
        (2, "2 exercises"),
        (0, "0 exercises"),
    ],
)
def test_format_count_en_exercises(n: int, expected: str) -> None:
    assert format_count(n, "exercises", "en") == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (1, "1 из 1 задания"),
        (2, "1 из 2 заданий"),
        (5, "1 из 5 заданий"),
        (11, "1 из 11 заданий"),
        (21, "1 из 21 задания"),
    ],
)
def test_format_score_ru(size: int, expected: str) -> None:
    assert format_score(1, size, "ru") == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [(1, "1 of 1 exercise"), (2, "1 of 2 exercises")],
)
def test_format_score_en(size: int, expected: str) -> None:
    assert format_score(1, size, "en") == expected


@pytest.mark.parametrize(
    ("n", "unit", "expected"),
    [
        (1, "words", "1 kelime"),
        (5, "words", "5 kelime"),
        (0, "exercises", "0 alıştırma"),
        (3, "days", "3 gün"),
    ],
)
def test_format_count_tr_keeps_the_noun_singular(
    n: int, unit: Literal["exercises", "words", "days"], expected: str
) -> None:
    assert format_count(n, unit, "tr") == expected


def test_format_score_tr() -> None:
    assert format_score(3, 5, "tr") == "3/5"


@pytest.mark.parametrize(
    ("n", "unit", "expected"),
    [
        (0, "exercises", "0 تمرين"),
        (1, "days", "يوم واحد"),
        (2, "days", "يومان"),
        (3, "exercises", "3 تمارين"),
        (10, "words", "10 كلمات"),
        (11, "days", "11 يومًا"),
        (99, "exercises", "99 تمرينًا"),
        (100, "days", "100 يوم"),
        (102, "days", "102 يوم"),
        (103, "days", "103 أيام"),
        (111, "exercises", "111 تمرينًا"),
    ],
)
def test_format_count_ar_takes_the_form_of_the_number(
    n: int, unit: Literal["exercises", "words", "days"], expected: str
) -> None:
    assert format_count(n, unit, "ar") == expected


def test_format_score_ar() -> None:
    assert format_score(3, 5, "ar") == "3 من 5"


@pytest.mark.parametrize("language", sorted(LOCALES))
def test_the_summaries_of_a_lesson_and_a_lesson_recall_differ(
    language: Language,
) -> None:
    locale = LOCALES[language]
    assert (
        locale.lesson_summary.split("{")[0]
        != (locale.lesson_recall_summary.split("{")[0])
    )


def test_append_streak_line_leaves_the_text_without_a_streak() -> None:
    assert append_streak_line("text", None, "ru", RU.streak_text) == "text"


@pytest.mark.parametrize(
    ("practice_days", "expected"),
    [
        (0, RU.streak_text.format(days="3 дня")),
        (
            2,
            RU.streak_text.format(days="3 дня")
            + "\n"
            + RU.practice_streak_text.format(days="2 дня"),
        ),
    ],
)
def test_append_streak_line_shows_only_a_streak_with_practice_of_1_or_more(
    practice_days: int, expected: str
) -> None:
    streak = Streak(
        days=3,
        breaks_at=datetime.now(UTC) + timedelta(hours=10),
        practice_days=practice_days,
    )

    text = append_streak_line("text", streak, "ru", RU.streak_text)

    assert text == f"text\n\n{expected}"


@pytest.mark.parametrize(
    ("breaks_in", "hours"),
    [
        (timedelta(hours=10, minutes=1), 11),
        (timedelta(minutes=1), 1),
        # breaks_at passed between streak() and this call
        (timedelta(seconds=-1), 1),
    ],
)
def test_append_streak_line_rounds_the_hours_up_to_at_least_one(
    breaks_in: timedelta, hours: int
) -> None:
    streak = Streak(days=3, breaks_at=datetime.now(UTC) + breaks_in, practice_days=0)

    text = append_streak_line("text", streak, "ru", RU.reminder_streak_text)

    assert text == "text\n\n" + RU.reminder_streak_text.format(
        days="3 дня", hours=f"{hours} ч"
    )


@pytest.mark.parametrize(
    ("seconds", "language", "expected"),
    [
        (10, "ru", "1 мин"),
        (40 * 60, "ru", "40 мин"),
        (40 * 60 + 1, "ru", "41 мин"),
        (61 * 60, "ru", "61 мин"),
        (119 * 60, "ru", "119 мин"),
        (119 * 60 + 1, "ru", "2 ч"),
        (3 * 3600, "ru", "3 ч"),
        (3 * 3600 + 1, "ru", "4 ч"),
        (40 * 60, "en", "40 min"),
        (23 * 3600, "en", "23 h"),
        (40 * 60, "tr", "40 dk"),
        (23 * 3600, "tr", "23 saat"),
        (10, "ar", "دقيقة"),
        (2 * 60, "ar", "دقيقتين"),
        (40 * 60, "ar", "40 دقيقة"),
        (103 * 60, "ar", "103 دقائق"),
        (2 * 3600 + 1, "ar", "3 ساعات"),
        (23 * 3600, "ar", "23 ساعة"),
    ],
)
def test_format_wait_rounds_up(
    seconds: float, language: Language, expected: str
) -> None:
    assert format_wait(seconds, language) == expected


def test_every_language_has_a_locale_and_a_name() -> None:
    assert set(LOCALES) == set(LANGUAGE_NAMES) == LANGUAGES


@pytest.mark.parametrize("language", sorted(LANGUAGES))
@pytest.mark.parametrize("unit", ["minutes", "hours"])
def test_format_duration_knows_every_language(
    language: Language, unit: Literal["minutes", "hours"]
) -> None:
    assert "5" in format_duration(5, unit, language)


def test_format_duration_ar_in_the_reminder_options() -> None:
    assert [format_duration(n, "hours", "ar") for n in (1, 2, 4, 12, 24)] == [
        "ساعة",
        "ساعتين",
        "4 ساعات",
        "12 ساعة",
        "24 ساعة",
    ]


@pytest.mark.parametrize(
    "state,languages,default_language,expected",
    [
        ({"language": "en"}, ("ru", "en"), "ru", "en"),
        ({}, ("ru", "en"), "ru", "ru"),
        ({}, ("ru", "en"), "en", "en"),
        ({"language": "ru"}, ("en",), "en", "en"),
        ({"language": "de"}, ("en", "ru"), "ru", "ru"),
    ],
    ids=[
        "stored",
        "never stored",
        "never stored, another default",
        "stored, beyond the course",
        "unknown",
    ],
)
def test_get_language_gives_a_language_of_the_course(
    state: dict,
    languages: tuple[Language, ...],
    default_language: Language,
    expected: Language,
) -> None:
    course = Course([], languages=languages, default_language=default_language)

    assert get_language(state, course) == expected
