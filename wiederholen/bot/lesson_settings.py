from typing import Any, Final

LESSON_SIZE_OPTIONS: Final = (3, 5, 7)
DEFAULT_LESSON_SIZE: Final = 5
FIRST_LESSON_SIZE: Final = min(LESSON_SIZE_OPTIONS)


def get_lesson_size(state: dict[str, Any]) -> int:
    # An option dropped since the learner picked it, or garbage, falls back
    # to the default
    size = state.get("lesson_size")
    if size in LESSON_SIZE_OPTIONS:
        return size
    return DEFAULT_LESSON_SIZE


def get_first_lesson_size(state: dict[str, Any]) -> int | None:
    # The learner's own choice applies to the first lesson too
    if state.get("lesson_size") in LESSON_SIZE_OPTIONS:
        return None
    return FIRST_LESSON_SIZE
