import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from sqlalchemy.orm import close_all_sessions


_test_data = TemporaryDirectory(prefix="mmt-tests-")
os.environ["MMT_DB_PATH"] = str(Path(_test_data.name) / "app.db")


def pytest_unconfigure(config):
    close_all_sessions()
    for module_name in ("app.database", "backend.app.database"):
        module = sys.modules.get(module_name)
        engine = getattr(module, "engine", None)
        if engine is not None:
            engine.dispose()
    _test_data.cleanup()


@pytest.fixture
def parent_credentials(monkeypatch):
    password = "test-console-password"
    monkeypatch.setenv("MMT_PARENT_PASSWORD", password)
    return "parent", password
