import sys
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

import pytest

from theophrastus import cli
from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Evidence, Target
from theophrastus.engines import create_engines
from theophrastus.engines.base import Task
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings

EXAMPLES = Path(__file__).parent.parent / "examples"
_FOLDERS = {
    "cbmc": "c",
    "esbmc": "cpp",
    "kani": "rust",
    "lean": "lean",
    "sby": "verilog",
    "verus": "rust",
}

type Verify = Callable[..., Awaitable[Evidence]]
type Command = Callable[..., int]


def example(path: str) -> str:
    return (EXAMPLES / path).read_text()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> Command:
    """Runs the command line with the given arguments and returns its exit code."""

    def run(*arguments: str) -> int:
        monkeypatch.setattr(sys, "argv", ["theophrastus", *arguments])
        with pytest.raises(SystemExit) as exit_:
            cli.main()
        return int(exit_.value.code or 0)

    return run


@pytest.fixture
def verify() -> Verify:
    """Runs one engine on one example, optionally with some files replaced."""

    async def run(
        engine: str,
        target: tuple[str, str],
        specification: str,
        *,
        concern: Concern = Concern.CORRECTNESS,
        replace: Mapping[str, str] | None = None,
    ) -> Evidence:
        adapter = create_engines(Sandbox(Settings()))[engine]
        root = EXAMPLES / _FOLDERS[engine]
        files = {str(p.relative_to(root)): p.read_text() for p in root.rglob("*") if p.is_file()}
        sources = {**files, **(replace or {})}
        path, symbol = target
        task = Task(
            sources=sources,
            code=CodeMap(sources),
            target=Target(path=path, symbol=symbol),
            concern=concern,
            specification=specification,
            timeout=90,
        )
        return await adapter.verify(task)

    return run
