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
    #: Token and cost accounting, when the client reports it.
    usage: dict[str, Any] = field(default_factory=dict)
    #: The client's own event stream, kept verbatim. Formats differ between
    #: vendors, so nothing here is normalised: reasoning, tool calls, tool
    #: results and usage stay exactly as the client emitted them, for later
    #: analysis to interpret per vendor.
    raw_events: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "final_text": self.final_text,
            "tool_calls": self.tool_calls,
            "error": self.error,
            "usage": self.usage,
            "raw_events": self.raw_events,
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
        client_config: Path | None = None,
    ) -> Transcript:
        """Play one run and report what happened.

        ``client_config`` is the client's own configuration, passed through
        untouched: for pi, a directory holding its ``models.json``. An adapter
        that needs no configuration ignores it.
        """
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
from . import dima_client as _dima_client  # noqa: E402,F401
from . import pi_client as _pi_client  # noqa: E402,F401
from . import scripted as _scripted  # noqa: E402,F401
from . import uat_client as _uat_client  # noqa: E402,F401
