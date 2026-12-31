from collections.abc import Mapping
from typing import override

import pytest

from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Counterexample, Evidence, Target, Verdict
from theophrastus.engines.base import Task
from theophrastus.engines.c_family import replay
from theophrastus.sandbox import Execution, Sandbox
from theophrastus.settings import Settings

pytestmark = pytest.mark.anyio

SOURCES = {"half.c": "int half(int value) { return value / 2; }"}
BROKEN_SANITIZER = "AddressSanitizer: CHECK failed: sanitizer_allocator_primary32.h:292"


class _Printing(Sandbox):
    """Pretends that the reproducer printed something and failed."""

    def __init__(self, *outputs: str) -> None:
        super().__init__(Settings())
        self._outputs = list(outputs)

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        return Execution(1, {"stdout": "", "stderr": self._outputs.pop(0)}, 0.1, timed_out=False)


@pytest.mark.parametrize(
    ("outputs", "replayed"),
    [
        (["half.c:1:30: runtime error: signed integer overflow"], True),
        (["==1==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x1"], True),
        (["violated: the result is half"], True),
        ([BROKEN_SANITIZER, "violated: the result is half"], True),
        ([BROKEN_SANITIZER, "Segmentation fault"], False),
    ],
)
async def test_only_a_reported_violation_confirms_a_counterexample(
    outputs: list[str], replayed: bool
) -> None:
    task = Task(
        sources=SOURCES,
        code=CodeMap(SOURCES),
        target=Target(path="half.c", symbol="half"),
        concern=Concern.CORRECTNESS,
        specification="void harness(void) { half(1); }",
        timeout=10,
    )
    found = Evidence(
        verdict=Verdict.COUNTEREXAMPLE,
        reason="Found.",
        counterexample=Counterexample(violated="the result is half", steps=[]),
    )
    evidence = await replay(task, found, {}, _Printing(*outputs), "image")
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed is replayed
    assert bool(evidence.artifacts) is replayed
