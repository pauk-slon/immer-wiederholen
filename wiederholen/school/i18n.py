from typing import Final, Literal, get_args

type Language = Literal["ru", "en", "tr", "ar"]


LANGUAGES: Final[frozenset[Language]] = frozenset(get_args(Language.__value__))
# Each in its own language, for a menu of languages
LANGUAGE_NAMES: Final[dict[Language, str]] = {
    "ru": "Русский",
    "en": "English",
    "tr": "Türkçe",
    "ar": "العربية",
}
