from datetime import datetime
from typing import Any, Final

BOARDED_AT: Final = "boarded_at"


def record_onboarding(now: datetime) -> dict[str, str]:
    return {BOARDED_AT: now.isoformat()}


def get_boarded_at(state_data: dict[str, Any]) -> datetime | None:
    raw_value = state_data.get(BOARDED_AT)
    return datetime.fromisoformat(raw_value) if raw_value is not None else None
