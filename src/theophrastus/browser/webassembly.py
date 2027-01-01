"""Runs a program that is a WebAssembly module of the page."""

import json
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import override

from theophrastus.sandbox import Execution, Sandbox
from theophrastus.settings import Settings

type RunProgram = Callable[[str, str, str, int], Awaitable[str]]
"""Takes the name of a program, a script, files as JSON and a time limit in seconds. Returns the
files the program wrote as JSON, or an empty object if it was stopped."""
type VersionOf = Callable[[str], Awaitable[str]]


class WebAssembly(Sandbox):
    """The browser confines WebAssembly, so it takes the place of a container."""

    program: str

    def __init__(self, settings: Settings, run: RunProgram, version_of: VersionOf) -> None:
        super().__init__(settings)
        self._run = run
        self._version_of = version_of

    @override
    async def image_id(self, image: str) -> str:
        return await self._version_of(self.program)

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        started = time.monotonic()
        reply = await self._run(self.program, script, json.dumps(dict(files)), seconds)
        results: dict[str, str] = json.loads(reply)
        elapsed = time.monotonic() - started
        if not results:
            return Execution(1, {"stdout": "", "stderr": ""}, elapsed, timed_out=True)
        status = int(results.pop("status", "0"))
        return Execution(status, results, elapsed, timed_out=False)
