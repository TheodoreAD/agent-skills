"""Registers this tier's marker here rather than in `pytest.ini`, which `configs.pull` overwrites."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "snippets: installs a reference snippet's packages and runs its tests; needs the network, opt-in"
    )
