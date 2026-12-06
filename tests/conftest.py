import os
from unittest.mock import patch

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="run integration tests against an already running local service",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: requires an already running local service and a real model key",
    )


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-integration"):
        skip_integration = pytest.mark.skip(reason="need --run-integration option to run")
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_integration)


@pytest.fixture
def mock_env():
    """Fixture to ensure environment is clean for each test."""
    # pathlib.Path.home() needs these values on Windows. Preserve only the
    # operating-system paths while still clearing application configuration.
    preserved_system_env = {
        key: os.environ[key]
        for key in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "SYSTEMROOT")
        if key in os.environ
    }
    with patch.dict(os.environ, preserved_system_env, clear=True):
        yield
