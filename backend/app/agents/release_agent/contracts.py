"""仅传递服务端已授权的执行环境与版本信息，不接收自由文本命令。"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from ...agent_engine.sandbox import SandboxProvider


class ReleaseCommands(Protocol):
    repo_id: int | None
    regression: list[str]
    deploy: list[str]
    health: list[str]
    target: str


@dataclass(frozen=True, slots=True)
class ReleaseTask:
    entry: Literal["workbench", "agent_task"]
    action: Literal["regression", "deploy"]
    commit: str | None = None
    tree: str | None = None
    unit_tree: str | None = None
    tested_tree: str | None = None
    repo_id: int | None = None
    target: str = ""
    confirmed: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class ReleaseRuntime:
    box: SandboxProvider
    commands: ReleaseCommands
    clean: Callable[[str], str]
    record: Callable[[str, str, int, str], Awaitable[None]]
    read_tree: Callable[[SandboxProvider, str], Awaitable[str]] | None = None


@dataclass(frozen=True, slots=True)
class ReleaseResult:
    summary: str
    tested_tree: str | None = None
