from typing import Final

from wiederholen.school import Course, Language

# WhatsApp doesn't tell the language of the learner's app, so a new chat
# gets the language of the country of the number. Ukraine (+380) isn't +7:
# a Russian interface there would be a guess the learner may not want
_CALLING_CODE_LANGUAGES: Final[dict[str, Language]] = {
    "7": "ru",
    "375": "ru",
    "90": "tr",
    **dict.fromkeys(
        [
            "20",
            "212",
            "213",
            "216",
            "218",
            "249",
            "961",
            "962",
            "963",
            "964",
            "965",
            "966",
            "967",
            "968",
            "970",
            "971",
            "973",
            "974",
        ],
        "ar",
    ),
}


def get_new_chat_language(wa_id: str, course: Course) -> Language:
    for length in (3, 2, 1):
        language = _CALLING_CODE_LANGUAGES.get(wa_id[:length])
        if language is not None:
            return language if language in course.languages else course.default_language
    return course.default_language
