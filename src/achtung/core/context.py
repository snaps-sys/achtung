"""Shared context passed to every plugin."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from achtung.core.models import UserQuery
    from achtung.core.store import InMemoryStore
    from achtung.db.store import SqlStore

type LogFn = Callable[[str], None]


class PluginConfig(TypedDict, total=False):
    offline: bool
    query: UserQuery


@dataclass
class PluginContext:
    store: InMemoryStore | SqlStore
    config: PluginConfig = field(default_factory=lambda: PluginConfig())
    log: LogFn = print  # swap in tests
