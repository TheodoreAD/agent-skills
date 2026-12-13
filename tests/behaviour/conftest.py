"""Registers this tier's marker here rather than in `pytest.ini`, which `configs.pull` overwrites."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "behaviour: drives a real agent through claude -p; costs money, opt-in, Linux only (tests/behaviour)"
    )
