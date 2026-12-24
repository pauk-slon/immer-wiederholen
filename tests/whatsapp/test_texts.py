from wiederholen.school import LANGUAGES
from wiederholen.whatsapp.texts import TEXTS


def test_every_language_of_the_bot_has_the_texts() -> None:
    assert set(TEXTS) == LANGUAGES
