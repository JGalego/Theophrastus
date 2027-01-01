"""Stands in for the sandbox, so that the rules of an adapter meet recorded output of its engine."""

from collections.abc import Callable, Mapping
from typing import override

from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Evidence, Target
from theophrastus.engines import create_engines
from theophrastus.engines.base import Task
from theophrastus.sandbox import Execution, Sandbox
from theophrastus.settings import Settings

type Output = Mapping[str, str] | Callable[[Mapping[str, str]], Mapping[str, str]]


class Recorded(Sandbox):
    """Answers each run with the next recorded output, repeats the last one and keeps what it was
    asked to run. An output that depends on the files of the run is a function of them."""

    def __init__(self, *outputs: Output) -> None:
        super().__init__(Settings())
        self._outputs = list(outputs)
        self.scripts: list[str] = []
        self.files: list[Mapping[str, str]] = []

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        self.scripts.append(script)
        self.files.append(files)
        output = self._outputs.pop(0) if len(self._outputs) > 1 else self._outputs[0]
        written = output(files) if callable(output) else output
        return Execution(0, {"stdout": "", "stderr": "", **written}, 0.1, timed_out=False)

    @override
    async def image_id(self, image: str) -> str:
        return "sha256:recorded"


def task(
    sources: Mapping[str, str],
    target: tuple[str, str],
    specification: str,
    concern: Concern = Concern.CORRECTNESS,
) -> Task:
    path, symbol = target
    return Task(
        sources=sources,
        code=CodeMap(sources),
        target=Target(path=path, symbol=symbol),
        concern=concern,
        specification=specification,
        timeout=60,
    )


async def verify(engine: str, sandbox: Sandbox, question: Task) -> Evidence:
    return await create_engines(sandbox)[engine].verify(question)
