from typing import Final, Literal, get_args

type Language = Literal["ru", "en"]


# In the order of a course built in code, see Course.languages
LANGUAGE_ORDER: Final[tuple[Language, ...]] = get_args(Language.__value__)
LANGUAGES: Final[frozenset[Language]] = frozenset(LANGUAGE_ORDER)
