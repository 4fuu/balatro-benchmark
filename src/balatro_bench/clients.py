"""Pluggable client adapters.

An adapter owns the agent loop. The runner hands it the command that starts the
MCP server, the environment the server needs, the agent's working directory, and
one prompt; the adapter returns a :class:`Transcript`. Nothing in the runner
assumes a particular agent CLI, model, or transport beyond MCP over stdio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable


@dataclass
class Transcript:
    """What an agent client did during one run."""

    final_text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "final_text": self.final_text,
            "tool_calls": self.tool_calls,
            "error": self.error,
        }


@runtime_checkable
class ClientAdapter(Protocol):
    """The seam between the benchmark runner and an agent harness."""

    name: str
    description: str

    def run(
        self,
        server_command: Sequence[str],
        env: Mapping[str, str],
        cwd: Path,
        prompt: str,
    ) -> Transcript:
        """Play one run and report what happened."""
        ...


AdapterFactory = Callable[[], ClientAdapter]

_ADAPTERS: dict[str, AdapterFactory] = {}


class UnknownClientError(LookupError):
    """Raised when no adapter is registered under the requested name."""


def register_adapter(name: str, factory: AdapterFactory) -> None:
    """Register an adapter factory under ``name``."""
    if not name:
        raise ValueError("adapter name must not be empty")
    if name in _ADAPTERS:
        raise ValueError(f"adapter already registered: {name}")
    _ADAPTERS[name] = factory


def adapter_names() -> list[str]:
    return sorted(_ADAPTERS)


def get_adapter(name: str) -> ClientAdapter:
    try:
        factory = _ADAPTERS[name]
    except KeyError:
        available = ", ".join(adapter_names()) or "none"
        raise UnknownClientError(f"unknown client {name!r}; available: {available}") from None
    return factory()


def list_adapters() -> list[tuple[str, str]]:
    return [(name, get_adapter(name).description) for name in adapter_names()]


# Built-in adapters register themselves when imported.
from . import scripted as _scripted  # noqa: E402,F401
