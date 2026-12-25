from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any, Final, Protocol

import pytest
import yaml

pytest_plugins = [
    "tests.plugins.tracing",
    "tests.plugins.telegram",
    "tests.plugins.telegram_login",
    "tests.plugins.aiogram",
    "tests.plugins.student_record_book",
    "tests.plugins.student_identity_store",
    "tests.plugins.curriculum",
    "tests.plugins.web",
]


class TmpYamlFile(Protocol):
    def __call__(
        self,
        data: Any,
        *,
        filename: str = "data.yaml",
    ) -> AbstractContextManager[Path]: ...


DEFAULT_TOPICS: Final = {
    "areas": {
        "grammar": {
            "title": {"ru": "Грамматика", "en": "Grammar"},
            "groups": {
                "government": {
                    "title": {"ru": "Управление", "en": "Government"},
                    "topics": {"government": None},
                }
            },
        }
    }
}


@pytest.fixture
def tmp_yaml_file(tmp_path: Path) -> TmpYamlFile:
    # A course needs course.yaml and topics.yaml. The topic of the default
    # topics.yaml is the one of make_exercise_data()
    (tmp_path / "course.yaml").write_text(
        yaml.safe_dump({"languages": ["ru", "en"], "default_language": "ru"})
    )
    (tmp_path / "topics.yaml").write_text(yaml.safe_dump(DEFAULT_TOPICS))
    (tmp_path / "exercises").mkdir()

    @contextmanager
    def factory(data: Any, *, filename: str = "data.yaml") -> Generator[Path]:
        text = yaml.safe_dump(data, sort_keys=False)
        yaml_file = tmp_path / filename
        yaml_file.parent.mkdir(parents=True, exist_ok=True)
        yaml_file.write_text(text)
        yield yaml_file
        yaml_file.unlink(missing_ok=True)

    return factory
