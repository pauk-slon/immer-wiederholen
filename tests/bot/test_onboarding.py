from datetime import UTC, datetime, timedelta

from wiederholen.bot.onboarding import get_boarded_at, record_onboarding


def test_reads_back_the_recorded_time() -> None:
    now = datetime.now(UTC) - timedelta(days=3)

    assert get_boarded_at(record_onboarding(now)) == now


def test_an_older_chat_has_no_time() -> None:
    assert get_boarded_at({"language": "ru"}) is None
