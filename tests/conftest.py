"shared pytest fixtures for environment and cwd isolation"

import os

import pytest

from llm_ide_rules.detect import ALL_RUNTIME_ENV_VARS


@pytest.fixture(autouse=True)
def isolate_runtime_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    "strip vendor runtime env vars so target agent detection is deterministic"

    for var in ALL_RUNTIME_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


@pytest.fixture(autouse=True)
def ensure_cwd_is_restored():
    "restore current working directory after each test"

    original_cwd = os.getcwd()
    try:
        yield
    finally:
        os.chdir(original_cwd)
