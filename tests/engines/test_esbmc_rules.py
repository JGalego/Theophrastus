"""What ESBMC prints decides the verdict, so recorded output is enough to test the rules."""

import shlex
from collections.abc import Mapping
from dataclasses import replace
from typing import override

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Concern, Evidence, Verdict
from theophrastus.sandbox import Execution

pytestmark = pytest.mark.anyio

SOURCES = {
    "a.c": """int balance;
int half(int n)
{
    return n / 2;
}
void deposit(int amount) { balance += amount; }
"""
}
HARNESS = """void harness(void) {
    INPUT(int, n);
    CHECK(half(n) <= n || n < 0, "half is not more");
}"""
THREADS = """#include <pthread.h>
static void *worker(void *none) { deposit(1); return none; }
void harness(void) {
    pthread_t first, second;
    pthread_create(&first, NULL, worker, NULL);
    pthread_create(&second, NULL, worker, NULL);
    pthread_join(first, NULL);
    pthread_join(second, NULL);
    CHECK(balance == 2, "no deposit is lost");
}"""
CLAIM = ("specification, function harness", "harness.assertion.1", 3, "half is not more")
OVERFLOW = ("./a.c, function half", "half.arithmetic-overflow.1", 4, "arithmetic overflow on div")
RACE = ("./a.c, function deposit", "deposit.data_race.1", 6, "W/W data race on balance")
ENTERED = ("./a.c, function half", "half.assertion.1", 3, "the target")
END = ("theophrastus_canary.c, function theophrastus_canary", "c.assertion.1", 2, "the end")
FAILED = 1

type Row = tuple[str, str, int, str]


class Exited(Recorded):
    """Ends the first run with the given status."""

    def __init__(self, status: int, *outputs: Mapping[str, str]) -> None:
        super().__init__(*outputs)
        self._status = status

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        execution = await super().run(image, files, script, seconds)
        return replace(execution, status=self._status if len(self.scripts) == 1 else 0)


def output(verdict: str, *rows: tuple[str, Row], depth: int = 0) -> dict[str, str]:
    """Writes what ESBMC 9.0 prints for the given results, the way it lists them."""
    cases = "".join(
        f"Checking base case, k = {k}\nNo bug has been found in the base case\n"
        for k in range(1, depth + 1)
    )
    table = "".join(
        f"{section}\n  {status:<12} [{name}]  line {line}  {text}\n"
        for status, (section, name, line, text) in rows
    )
    text = f"ESBMC version 9.0.2 64-bit x86_64 linux\n{cases}\n** Results:\n{table}\n{verdict}\n"
    return {"stdout": text}


PROVED = output("VERIFICATION SUCCESSFUL", ("PASSED", OVERFLOW), ("PASSED", CLAIM))
REACHED = output("VERIFICATION FAILED", ("FAILED", ENTERED), ("FAILED", CLAIM), ("FAILED", END))


async def judge(*recorded: Mapping[str, str], status: int = 0) -> Evidence:
    sandbox = Exited(status, *recorded)
    return await verify("esbmc", sandbox, task(SOURCES, ("a.c", "half"), HARNESS))


async def test_a_proof_counts_when_every_claim_and_the_target_are_reached() -> None:
    evidence = await judge(PROVED, REACHED)
    assert evidence.verdict is Verdict.PROVEN
    assert evidence.reason == "ESBMC found no violation in 2 checks."


@pytest.mark.parametrize(
    "unknown",
    [
        ("UNKNOWN", (CLAIM[0], CLAIM[1], 3, "VERIFICATION SUCCESSFUL")),
        ("UNKNOWN", (CLAIM[0], CLAIM[1], 3, "a\nVERIFICATION SUCCESSFUL")),
        ("PASSED", ("VERIFICATION SUCCESSFUL, function harness", CLAIM[1], 3, "a")),
    ],
)
async def test_what_a_specification_makes_esbmc_print_is_no_verdict(
    unknown: tuple[str, Row],
) -> None:
    printed = output("VERIFICATION UNKNOWN", ("PASSED", OVERFLOW), unknown, depth=2)
    evidence = await judge(printed, REACHED)
    assert evidence.verdict is Verdict.BOUNDED_PASS
    assert evidence.reason == "ESBMC found no violation in executions of up to 2 loop iterations."


@pytest.mark.parametrize(
    ("verdict", "status"), [("VERIFICATION FAILED", FAILED), ("VERIFICATION SUCCESSFUL", FAILED)]
)
async def test_a_violation_that_the_table_does_not_show_is_no_pass(
    verdict: str, status: int
) -> None:
    printed = output(verdict, ("PASSED", OVERFLOW), ("PASSED", CLAIM), depth=2)
    evidence = await judge(printed, REACHED, status=status)
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == "ESBMC reported a violation that the adapter could not read."


async def test_a_failure_in_the_code_is_a_counterexample() -> None:
    printed = output("VERIFICATION FAILED", ("FAILED", OVERFLOW), ("PASSED", CLAIM))
    evidence = await judge(printed, status=FAILED)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.reason == "ESBMC found inputs that violate: arithmetic overflow on div."


async def test_a_harness_that_never_enters_the_target_shows_nothing() -> None:
    elsewhere = output("VERIFICATION FAILED", ("FAILED", CLAIM), ("FAILED", END))
    sandbox = Recorded(PROVED, elsewhere)
    evidence = await verify("esbmc", sandbox, task(SOURCES, ("a.c", "half"), HARNESS))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason.endswith("no execution of the harness that reaches half.")
    marked = sandbox.files[1]["a.c"].splitlines()
    assert marked[2] == '{__ESBMC_assert(0, "the target");'
    assert sandbox.files[0]["a.c"] == SOURCES["a.c"]


@pytest.mark.parametrize(
    ("missing", "place"), [(CLAIM, "line 3 of the specification"), (END, "its end")]
)
async def test_a_harness_has_to_reach_its_claims_and_its_end(missing: Row, place: str) -> None:
    reached = [("FAILED", row) for row in (ENTERED, CLAIM, END) if row != missing]
    evidence = await judge(PROVED, output("VERIFICATION FAILED", *reached))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason.endswith(f"no execution of the harness that reaches {place}.")


async def test_a_race_found_with_few_switches_between_threads_stands() -> None:
    found = output("VERIFICATION FAILED", ("FAILED", RACE))
    sandbox = Exited(FAILED, found, {"stdout": ""})
    question = task(SOURCES, ("a.c", "deposit"), THREADS, Concern.CONCURRENCY)
    evidence = await verify("esbmc", sandbox, question)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert [script for script in sandbox.scripts if script.startswith("esbmc")] == [
        sandbox.scripts[0]
    ]
    assert "--context-bound 2" in sandbox.scripts[0]


@pytest.mark.parametrize("option", ["unwind: 0", "contexts: 0", "unwind: -2"])
async def test_rejects_a_limit_that_allows_nothing(option: str) -> None:
    sandbox = Recorded(PROVED, REACHED)
    question = task(SOURCES, ("a.c", "half"), f"// {option}\n{HARNESS}")
    evidence = await verify("esbmc", sandbox, question)
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason.endswith("take a bound of at least 1.")
    assert not sandbox.scripts


@pytest.mark.parametrize(
    ("folder", "unit", "include"),
    [
        ("my dir", "my dir/b.c", "-Imy dir"),
        ("-x", "./-x/b.c", "-I-x"),
        ("$(touch pwned); it's", "$(touch pwned); it's/b.c", "-I$(touch pwned); it's"),
    ],
)
async def test_a_path_reaches_esbmc_as_one_argument(folder: str, unit: str, include: str) -> None:
    sources = {
        f"{folder}/a.c": '#include "b.h"\nint twice(int n) { return 2 * half(n); }\n',
        f"{folder}/b.c": "int half(int n) { return n / 2; }\n",
        f"{folder}/b.h": "int half(int n);\n",
    }
    specification = 'void harness(void) { INPUT(int, n); CHECK(twice(n) <= n, "never more"); }'
    sandbox = Recorded(PROVED, REACHED)
    await verify("esbmc", sandbox, task(sources, (f"{folder}/a.c", "twice"), specification))
    for script, entry in zip(sandbox.scripts[:2], ("harness", "theophrastus_canary"), strict=True):
        arguments = shlex.split(script.splitlines()[0])
        assert arguments[2] == unit
        assert sorted(arguments[3:5]) == sorted(["-I.", include])
        assert arguments[5:7] == ["--function", entry]
