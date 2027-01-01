"""Shows a person at a terminal which step is under way and for how long."""

import asyncio
import contextlib
import time
from types import TracebackType
from typing import Self, TextIO

_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_ERASE = "\r\033[K"


class Progress:
    """Call it with each step as it starts. Nothing is written unless the stream is a terminal."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self._live = stream.isatty()
        self._step = ""
        self._started = 0.0
        self._ticker: asyncio.Task[None] | None = None
        self.shown = False
        """Whether any step reached the terminal."""

    def __call__(self, step: str) -> None:
        if not self._live:
            return
        self._finish()
        self._step, self._started = step, time.monotonic()
        self.shown = True
        self._draw(_FRAMES[0])

    async def __aenter__(self) -> Self:
        if self._live:
            self._ticker = asyncio.create_task(self._tick())
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        if self._ticker:
            self._ticker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ticker
        # An interrupted step is not a finished one.
        if kind is None:
            self._finish()
        elif self._step:
            print(file=self._stream)

    async def _tick(self) -> None:
        frame = 0
        while True:
            await asyncio.sleep(0.1)
            frame = (frame + 1) % len(_FRAMES)
            if self._step:
                self._draw(_FRAMES[frame])

    def _draw(self, mark: str) -> None:
        seconds = time.monotonic() - self._started
        print(
            f"{_ERASE}{mark} {self._step} ({seconds:.0f}s)", end="", file=self._stream, flush=True
        )

    def _finish(self) -> None:
        if self._step:
            self._draw("✓")
            print(file=self._stream, flush=True)
            self._step = ""
