from __future__ import annotations

import sys
from pathlib import Path

import pytest


@pytest.fixture
def stub_command() -> list[str]:
    """The stub MCP server, launched with the interpreter running the tests."""
    return [sys.executable, str(Path(__file__).with_name("stub_server.py"))]
