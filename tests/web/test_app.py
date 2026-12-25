import os
from collections.abc import Callable
from datetime import timedelta

import pytest
from litestar import Litestar
from litestar.datastructures import State
from litestar.testing import AsyncTestClient

from tests.conftest import TmpYamlFile
from tests.plugins.curriculum import make_exercise, make_exercise_data
from tests.plugins.telegram_login import TelegramLoginPayloadFactory
from wiederholen.school import (
    Course,
    Exercise,
    Language,
    RedisStudentIdentityStore,
    RedisStudentRecordBook,
    StudentIdentityStore,
    StudentRecordBook,
)
from wiederholen.school.curriculum import Area, TopicGroup
from wiederholen.web.app import (
    check_answer,
    check_recall,
    client_error,
    create_app,
    next_exercise,
    request_recall,
    telegram_login_callback,
)
from wiederholen.web.session import WebSessionStore
from wiederholen.web.web_student_id import WebStudentID

type WebAppFactory = Callable[[Course], Litestar]


@pytest.fixture
def web_app_factory(
    # Depended on only to flush their DBs before the test — see
    # docs/web-frontend.md for why these aren't the objects handed to the app.
    student_record_book: StudentRecordBook,
    web_session_store: WebSessionStore,
    student_identity_store: StudentIdentityStore,
    telegram_bot_token: str,
) -> WebAppFactory:
    def factory(course: Course) -> Litestar:
        return Litestar(
            route_handlers=[
                next_exercise,
                check_answer,
                request_recall,
                check_recall,
                client_error,
                telegram_login_callback,
            ],
            state=State(
                {
                    "course": course,
                    "student_record_book": RedisStudentRecordBook.from_url(
                        os.environ["STUDENT_RECORD_STORAGE_URL"]
                    ),
                    "session_store": WebSessionStore.from_url(
                        os.environ["WEB_SESSION_STORAGE_URL"]
                    ),
                    "student_identity_store": RedisStudentIdentityStore.from_url(
                        os.environ["STUDENT_IDENTITY_STORAGE_URL"]
                    ),
                    "bot_token": telegram_bot_token,
                    "cookie_domain": "testserver.local",
                    "allowed_origins": ["https://testserver.local"],
                }
            ),
        )

    return factory


async def test_next_exercise_sets_a_cookie_for_a_new_visitor(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.status_code == 200
    assert response.cookies.get("wiederholen_student_id") is not None
    body = response.json()
    assert body["word"] == "warten"
    assert body["topic"] == "government"
    assert sorted(body["choices"]) == sorted(["auf", "für", "an", "um"])


async def test_next_exercise_hides_the_answer_field(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert "answer" not in response.json()


async def test_next_exercise_omits_choices_for_a_typed_input_exercise(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", distractors=[])
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.json()["choices"] is None


async def test_next_exercise_omits_word_bank_when_exercise_has_none(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", distractors=[])
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.json()["word_bank"] is None


async def test_next_exercise_returns_a_shuffled_word_bank(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(
        word="weil",
        topic="nebensatzkonjunktion_wortstellung",
        answer="weil er heute keine Zeit hat",
        distractors=[],
        word_bank=["weil", "er", "heute", "keine Zeit", "hat"],
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next",
            json={"topics": ["nebensatzkonjunktion_wortstellung"]},
        )

    body = response.json()
    assert body["choices"] is None
    assert exercise.word_bank is not None
    assert sorted(body["word_bank"]) == sorted(exercise.word_bank)


async def test_next_exercise_gives_a_word_bank_with_distractors_as_tiles_only(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(
        word="weil",
        topic="nebensatzkonjunktion_wortstellung",
        answer="ich krank bin",
        distractors=["ich bin krank", "bin ich krank"],
        word_bank=["ich", "krank", "bin"],
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next",
            json={"topics": ["nebensatzkonjunktion_wortstellung"]},
        )

    body = response.json()
    assert body["choices"] is None
    assert sorted(body["word_bank"]) == ["bin", "ich", "krank"]


async def test_next_exercise_word_bank_for_a_single_chunk_answer_is_unshuffled(
    web_app_factory: WebAppFactory,
) -> None:
    # A single chunk has no other order to land on, so shuffle_word_bank()
    # returns it as-is without reshuffling.
    exercise = make_exercise(
        word="weil",
        topic="nebensatzkonjunktion_wortstellung",
        answer="Ja",
        distractors=[],
        word_bank=["Ja"],
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next",
            json={"topics": ["nebensatzkonjunktion_wortstellung"]},
        )

    assert response.json()["word_bank"] == ["Ja"]


async def test_next_exercise_sets_the_same_cookie_again(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        first = await client.post("/api/exercise/next", json={"topics": ["government"]})
        second = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    first_cookie = first.cookies.get("wiederholen_student_id")
    assert first_cookie is not None
    assert second.cookies.get("wiederholen_student_id") == first_cookie


def _course_with_an_opt_in_area(*exercises: Exercise) -> Course:
    title: dict[Language, str] = {"ru": "Тема", "en": "Topic"}
    return Course(
        list(exercises),
        areas={
            "grammar": Area(title=title),
            "vocabulary": Area(title=title, opt_in=True),
        },
        topic_groups={
            "verbs": TopicGroup(title, frozenset({"government"}), area="grammar"),
            "art": TopicGroup(title, frozenset({"art_meaning"}), area="vocabulary"),
        },
    )


async def test_next_exercise_restricts_to_the_given_topics(
    web_app_factory: WebAppFactory,
) -> None:
    government = make_exercise(word="warten", topic="government")
    partizip = make_exercise(word="sprechen", topic="partizip_ii")
    app = web_app_factory(Course([government, partizip]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["partizip_ii"]}
        )

    assert response.json()["topic"] == "partizip_ii"


async def test_next_exercise_with_empty_topics_draws_from_the_empty_selection(
    web_app_factory: WebAppFactory,
) -> None:
    government = make_exercise(word="warten", topic="government")
    art = make_exercise(word="das Gemälde", topic="art_meaning")
    app = web_app_factory(_course_with_an_opt_in_area(government, art))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post("/api/exercise/next", json={"topics": []})

    assert response.json()["topic"] == "government"


async def test_next_exercise_with_empty_topics_leaves_out_an_opt_in_area(
    web_app_factory: WebAppFactory,
) -> None:
    art = make_exercise(word="das Gemälde", topic="art_meaning")
    app = web_app_factory(_course_with_an_opt_in_area(art))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post("/api/exercise/next", json={"topics": []})

    assert response.status_code == 200
    assert response.json() is None


async def test_next_exercise_gives_the_topics_of_an_opt_in_area_it_names(
    web_app_factory: WebAppFactory,
) -> None:
    art = make_exercise(word="das Gemälde", topic="art_meaning")
    app = web_app_factory(_course_with_an_opt_in_area(art))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["art_meaning"]}
        )

    assert response.json()["topic"] == "art_meaning"


async def test_next_exercise_returns_null_when_nothing_matches_the_topics(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", topic="government")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["partizip_ii"]}
        )

    assert response.status_code == 200
    assert response.json() is None


async def test_check_answer_without_a_shown_exercise_is_a_conflict(
    web_app_factory: WebAppFactory,
) -> None:
    app = web_app_factory(Course([make_exercise()]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post("/api/exercise/check", json={"answer": "auf"})

    assert response.status_code == 409


async def test_check_answer_reports_correctness_and_explanation(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["correct"] is True
    assert body["answer"] == "auf"
    assert body["explanation"] == exercise.explanation["ru"]


async def test_check_answer_reports_wrong_answers_too(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "für", "topics": ["government"]}
        )

    assert response.json()["correct"] is False
    assert response.json()["new"] is True


async def test_check_answer_reports_a_known_pair_as_not_new(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "für", "topics": ["government"]}
        )

    assert response.json()["correct"] is False
    assert response.json()["new"] is False


async def test_check_answer_reports_every_correct_answer(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="kommen", answer=["Komm", "Komme"], distractors=[])
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "Kommt", "topics": ["government"]}
        )

    assert response.json()["answer"] == "Komm / Komme"


async def test_check_answer_reports_only_the_primary_answer_with_the_setting(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"], distractors=[])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    app = web_app_factory(course)

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "Stadt", "topics": ["government"]}
        )

    assert response.json()["answer"] == "Städte"


async def test_check_answer_accepts_another_answer_with_the_setting(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(answer=["Städte", "die Städte"], distractors=[])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    app = web_app_factory(course)

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check",
            json={"answer": "die Städte", "topics": ["government"]},
        )

    assert response.json()["correct"] is True


async def test_next_exercise_offers_only_the_primary_answer_with_the_setting(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(answer=["auf", "an"], distractors=["für", "um"])
    course = Course([exercise], primary_answer_only_topics=frozenset({exercise.topic}))
    app = web_app_factory(course)

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert sorted(response.json()["choices"]) == sorted(["auf", "für", "um"])


async def test_check_answer_respects_the_requested_language(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check",
            json={"answer": "auf", "language": "en", "topics": ["government"]},
        )

    assert response.json()["explanation"] == exercise.explanation["en"]


async def test_check_answer_is_scoped_to_its_own_topics(
    web_app_factory: WebAppFactory,
) -> None:
    # The reported bug this scoping scheme exists to fix: visiting a second
    # landing page (different topics) between loading a question and
    # answering it used to make check_answer() compare the answer against
    # the *second* page's exercise instead — reporting "incorrect" and
    # citing the wrong page's answer as correct, even for a genuinely
    # correct answer. Same student (one shared cookie/client), two
    # different topics — simulating two different pages open in sequence.
    government = make_exercise(word="warten", topic="government", answer="auf")
    partizip = make_exercise(word="sprechen", topic="partizip_ii", answer="gesprochen")
    app = web_app_factory(Course([government, partizip]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        # Visiting the second page's widget in between — this used to
        # overwrite the *same* server-side slot the first page's answer
        # would later be checked against.
        await client.post("/api/exercise/next", json={"topics": ["partizip_ii"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["correct"] is True
    assert body["answer"] == "auf"


async def test_request_recall_returns_a_recall_question(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", recalls=True)
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        response = await client.post(
            "/api/exercise/recall", json={"topics": ["government"]}
        )

    assert response.status_code == 200
    assert response.json()["question"] == exercise.recalls[0].question


async def test_request_recall_respects_the_requested_language(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(
        word="warten",
        recalls=[{"hint": {"ru": "подсказка", "en": "hint"}}],
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        response = await client.post(
            "/api/exercise/recall",
            json={"language": "en", "topics": ["government"]},
        )

    assert response.json()["hint"] == "hint"


async def test_request_recall_without_a_shown_exercise_is_a_conflict(
    web_app_factory: WebAppFactory,
) -> None:
    app = web_app_factory(Course([make_exercise(recalls=True)]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post("/api/exercise/recall", json={})

    assert response.status_code == 409


async def test_check_recall_reports_correctness(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(
        word="warten", recalls=[{"answer": ["Ich warte auf den Bus."]}]
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        await client.post("/api/exercise/recall", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/recall/check",
            json={"answer": "Ich warte auf den Bus.", "topics": ["government"]},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["correct"] is True
    assert body["answer"] == "Ich warte auf den Bus."


async def test_check_recall_reports_wrong_answers_too(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(
        word="warten", recalls=[{"answer": ["Ich warte auf den Bus."]}]
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        await client.post("/api/exercise/recall", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/recall/check",
            json={"answer": "wrong", "topics": ["government"]},
        )

    assert response.json()["correct"] is False


async def test_check_recall_without_a_shown_recall_is_a_conflict(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", recalls=True)
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )
        response = await client.post(
            "/api/exercise/recall/check",
            json={"answer": "anything", "topics": ["government"]},
        )

    assert response.status_code == 409


async def test_client_error_accepts_a_report_with_a_status(
    web_app_factory: WebAppFactory,
) -> None:
    app = web_app_factory(Course([make_exercise()]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/client-error", json={"step": "submitAnswer", "status": 409}
        )

    assert response.status_code == 204


async def test_client_error_accepts_a_report_without_a_status(
    web_app_factory: WebAppFactory,
) -> None:
    app = web_app_factory(Course([make_exercise()]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post("/api/client-error", json={"step": "loadNext"})

    assert response.status_code == 204


async def test_two_visitors_get_distinct_student_ids(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise()
    # Two separate app instances, not one shared between two clients: each
    # AsyncTestClient serves its app in its own event loop (see
    # web_app_factory's own comment above), so sharing one app's Redis
    # clients across two clients would hit the same cross-loop issue.
    first_app = web_app_factory(Course([exercise]))
    second_app = web_app_factory(Course([exercise]))

    async with (
        AsyncTestClient(
            app=first_app, base_url="https://testserver.local"
        ) as first_client,
        AsyncTestClient(
            app=second_app, base_url="https://testserver.local"
        ) as second_client,
    ):
        first = await first_client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )
        second = await second_client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    first_id = first.cookies.get("wiederholen_student_id")
    second_id = second.cookies.get("wiederholen_student_id")
    assert first_id is not None
    assert second_id is not None
    assert first_id != second_id


async def test_next_exercise_treats_a_foreign_cookie_as_a_new_visitor(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(
        app=app,
        base_url="https://testserver.local",
        cookies={"wiederholen_student_id": "telegram:999"},
    ) as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.status_code == 200
    new_id = response.cookies.get("wiederholen_student_id")
    assert new_id is not None
    assert new_id != "telegram:999"


async def test_next_exercise_treats_an_unlinked_browser_cookie_as_a_new_visitor(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(
        app=app,
        base_url="https://testserver.local",
        cookies={"wiederholen_student_id": "browser:unknown-token"},
    ) as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.status_code == 200
    new_cookie = response.cookies.get("wiederholen_student_id")
    assert new_cookie is not None
    assert new_cookie != "browser:unknown-token"


async def test_telegram_login_callback_sets_a_logged_in_cookie(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([]))
    payload = telegram_login_payload_factory()

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback",
            params=payload,
            follow_redirects=False,
        )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["location"] == "/"
    cookie = response.cookies.get("wiederholen_student_id")
    assert cookie is not None
    assert cookie.startswith("browser:")


async def test_telegram_login_callback_resolves_the_same_id_the_bot_would(
    web_app_factory: WebAppFactory,
    telegram_user_id: int,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
    student_identity_store: StudentIdentityStore,
) -> None:
    app = web_app_factory(Course([]))
    payload = telegram_login_payload_factory()
    expected_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", str(telegram_user_id)
    )

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    cookie = response.cookies.get("wiederholen_student_id")
    assert cookie is not None
    token = cookie.removeprefix("browser:")
    resolved = await student_identity_store.resolve_student_id("browser", token)
    assert resolved == expected_id


async def test_telegram_login_callback_rejects_a_bad_signature(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([]))
    payload = telegram_login_payload_factory()
    payload["id"] = "tampered"

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    assert response.status_code == 400


async def test_telegram_login_callback_redirects_to_a_relative_return_to(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([]))
    payload = {**telegram_login_payload_factory(), "return_to": "/progress"}

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    assert response.headers["location"] == "/progress"


async def test_telegram_login_callback_redirects_to_an_allowed_absolute_origin(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([]))
    payload = {
        **telegram_login_payload_factory(),
        "return_to": "https://testserver.local/landing",
    }

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    assert response.headers["location"] == "https://testserver.local/landing"


async def test_telegram_login_callback_ignores_a_disallowed_redirect_target(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([]))
    payload = {
        **telegram_login_payload_factory(),
        "return_to": "https://evil.example.com/",
    }

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    assert response.headers["location"] == "/"


async def test_telegram_login_callback_ignores_a_protocol_relative_redirect_target(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    # //evil.example.com/ is a real open-redirect vector — browsers resolve
    # it as an absolute URL on whatever scheme the current page uses, not a
    # same-origin path, even though it passes a naive startswith("/") check.
    app = web_app_factory(Course([]))
    payload = {
        **telegram_login_payload_factory(),
        "return_to": "//evil.example.com/",
    }

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )

    assert response.headers["location"] == "/"


async def test_next_exercise_after_login_uses_the_resolved_student_id(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
    student_identity_store: StudentIdentityStore,
    student_record_book: StudentRecordBook,
) -> None:
    exercise = make_exercise(word="warten")
    app = web_app_factory(Course([exercise]))
    payload = telegram_login_payload_factory(id="777")
    expected_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "777"
    )
    async with student_record_book.check_out(expected_id) as student_record:
        student_record["marker"] = "already this student"

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.get(
            "/api/auth/telegram/callback", params=payload, follow_redirects=False
        )
        await client.post("/api/exercise/next", json={"topics": ["government"]})

    async with student_record_book.check_out(expected_id) as student_record:
        # Untouched by our own marker check above, but next_exercise() only
        # ever mutates via check_out() if something actually changes — the
        # real assertion is that this checkout addresses the same record
        # rather than a fresh, empty one.
        assert student_record["marker"] == "already this student"


async def test_create_app_builds_a_working_app(
    monkeypatch: pytest.MonkeyPatch,
    tmp_yaml_file: TmpYamlFile,
    student_record_book: StudentRecordBook,
    web_session_store: WebSessionStore,
    telegram_bot_token: str,
) -> None:
    exercise_data = make_exercise_data(word="warten")
    monkeypatch.setenv("WEB_ALLOWED_ORIGINS", "https://example.com")
    monkeypatch.setenv("WEB_COOKIE_DOMAIN", "example.com")
    monkeypatch.setenv("BOT_TOKEN", telegram_bot_token)
    with tmp_yaml_file([exercise_data], filename="exercises/government.yaml") as path:
        monkeypatch.setenv("COURSE_PATH", str(path.parents[1]))
        app = create_app()

    assert isinstance(app, Litestar)

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    assert response.status_code == 200
    assert response.json()["word"] == "warten"


async def test_widget_js_is_served_as_a_static_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_yaml_file: TmpYamlFile,
    student_record_book: StudentRecordBook,
    web_session_store: WebSessionStore,
    telegram_bot_token: str,
) -> None:
    monkeypatch.setenv("WEB_ALLOWED_ORIGINS", "https://example.com")
    monkeypatch.setenv("WEB_COOKIE_DOMAIN", "example.com")
    monkeypatch.setenv("BOT_TOKEN", telegram_bot_token)
    with tmp_yaml_file([], filename="exercises/government.yaml") as path:
        monkeypatch.setenv("COURSE_PATH", str(path.parents[1]))
        app = create_app()

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get("/widget/widget.js")

    assert response.status_code == 200
    assert "customElements.define" in response.text


async def test_standalone_app_is_served_at_the_root_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_yaml_file: TmpYamlFile,
    student_record_book: StudentRecordBook,
    web_session_store: WebSessionStore,
    telegram_bot_token: str,
) -> None:
    monkeypatch.setenv("WEB_ALLOWED_ORIGINS", "https://example.com")
    monkeypatch.setenv("WEB_COOKIE_DOMAIN", "example.com")
    monkeypatch.setenv("BOT_TOKEN", telegram_bot_token)
    with tmp_yaml_file([], filename="exercises/government.yaml") as path:
        monkeypatch.setenv("COURSE_PATH", str(path.parents[1]))
        app = create_app()

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.get("/")

    assert response.status_code == 200
    assert "german-exercise-widget" in response.text


async def test_answering_the_last_exercise_finishes_the_stored_lesson(
    web_app_factory: WebAppFactory,
    web_session_store: WebSessionStore,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        student_id = WebStudentID.validate(client.cookies["wiederholen_student_id"])
        shown_lesson = await web_session_store.get_lesson(student_id, ["government"])
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )

    assert shown_lesson["exercise_keys"] == []
    answered_lesson = await web_session_store.get_lesson(student_id, ["government"])
    assert answered_lesson["finished"] is True


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/exercise/next", {"topics": ["government"]}),
        ("/api/exercise/check", {"answer": "auf", "topics": ["government"]}),
        ("/api/exercise/recall", {"topics": ["government"]}),
    ],
)
async def test_a_language_beyond_the_course_is_a_client_error(
    web_app_factory: WebAppFactory, path: str, body: dict
) -> None:
    app = web_app_factory(
        Course([make_exercise()], languages=("en",), default_language="en")
    )

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        response = await client.post(path, json=body | {"language": "ru"})

    assert response.status_code == 400


async def test_a_request_without_a_language_gets_the_default_language(
    web_app_factory: WebAppFactory,
) -> None:
    exercise = make_exercise(word="warten", answer="auf")
    app = web_app_factory(
        Course([exercise], languages=("ru", "en"), default_language="en")
    )

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        response = await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )

    assert response.json()["explanation"] == exercise.explanation["en"]


async def test_next_exercise_sets_a_logged_in_cookie_again(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
) -> None:
    app = web_app_factory(Course([make_exercise(word="warten")]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        login = await client.get(
            "/api/auth/telegram/callback",
            params=telegram_login_payload_factory(),
            follow_redirects=False,
        )
        response = await client.post(
            "/api/exercise/next", json={"topics": ["government"]}
        )

    login_cookie = login.cookies.get("wiederholen_student_id")
    assert login_cookie is not None
    assert login_cookie.startswith("browser:")
    assert response.cookies.get("wiederholen_student_id") == login_cookie


async def _record_ttl(
    student_record_book: StudentRecordBook, student_id: str
) -> timedelta:
    assert isinstance(student_record_book, RedisStudentRecordBook)
    ttl = await student_record_book.redis.ttl(f"student_record:{student_id}")
    return timedelta(seconds=ttl)


async def test_an_anonymous_record_expires_90_days_after_its_last_change(
    web_app_factory: WebAppFactory,
    student_record_book: StudentRecordBook,
) -> None:
    exercise = make_exercise(
        word="warten", answer="auf", recalls=[{"answer": ["Ich warte auf den Bus."]}]
    )
    app = web_app_factory(Course([exercise]))

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        student_id = WebStudentID.validate(client.cookies["wiederholen_student_id"])
        await client.post(
            "/api/exercise/check", json={"answer": "um", "topics": ["government"]}
        )
        await client.post("/api/exercise/recall", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/recall/check",
            json={"answer": "Ich warte auf den Bus.", "topics": ["government"]},
        )

    ttl = await _record_ttl(student_record_book, student_id)
    assert timedelta(days=90) - timedelta(minutes=1) < ttl <= timedelta(days=90)


async def test_a_logged_in_learners_record_doesnt_expire(
    web_app_factory: WebAppFactory,
    telegram_login_payload_factory: TelegramLoginPayloadFactory,
    student_identity_store: StudentIdentityStore,
    student_record_book: StudentRecordBook,
) -> None:
    app = web_app_factory(Course([make_exercise(word="warten", answer="auf")]))
    student_id = await student_identity_store.resolve_or_create_student_id(
        "telegram", "777"
    )

    async with AsyncTestClient(app=app, base_url="https://testserver.local") as client:
        await client.get(
            "/api/auth/telegram/callback",
            params=telegram_login_payload_factory(id="777"),
            follow_redirects=False,
        )
        await client.post("/api/exercise/next", json={"topics": ["government"]})
        await client.post(
            "/api/exercise/check", json={"answer": "auf", "topics": ["government"]}
        )

    async with student_record_book.check_out(student_id) as student_record:
        assert student_record != {}
    assert await _record_ttl(student_record_book, student_id) == timedelta(seconds=-1)
