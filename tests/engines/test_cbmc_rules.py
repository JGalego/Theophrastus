"""What CBMC reports decides the verdict, so recorded reports are enough to test the rules."""

import json
import re
import shlex
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, override

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Evidence, Verdict
from theophrastus.sandbox import Execution

pytestmark = pytest.mark.anyio

SOURCES = {
    "a.c": """unsigned fact(unsigned n) { return n < 2 ? 1 : n * fact(n - 1); }
void proof(void) {
    unsigned n;
    __CPROVER_assume(n < 5);
    __CPROVER_assert(fact(n) > 0, "a factorial is positive");
}
"""
}
HARNESS = """void harness(void) {
    INPUT(unsigned, n);
    CHECK(fact(n) > 0, "a factorial is positive");
}"""
CLAIM = {"file": "specification", "line": "3", "function": "harness"}
CODE = {"file": "a.c", "line": "1", "function": "fact"}
END = {"file": "a.c", "line": "6", "function": "proof"}
HOLDS = {"property": "harness.assertion.1", "description": "a factorial is positive"}
OVERFLOW = {"property": "fact.overflow.1", "description": "arithmetic overflow on unsigned *"}
TOO_DEEP = {"property": "fact.recursion", "description": "recursion unwinding assertion"}
REACHED = [
    {"description": "block 1 (lines a.c:fact:1)", "status": "satisfied", "sourceLocation": CODE},
    {"description": "condition `1'", "status": "satisfied", "sourceLocation": CLAIM},
]

type Json = dict[str, Any]


class Stopped(Recorded):
    """Ends every run the way the sandbox does when it has to stop the engine."""

    def __init__(self, status: int, *outputs: Mapping[str, str]) -> None:
        super().__init__(*outputs)
        self._status = status

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        execution = await super().run(image, files, script, seconds)
        return replace(execution, status=self._status, timed_out=self._status != KILLED)


KILLED = 137
TIMED_OUT = 124


def result(found: Json, status: str = "SUCCESS", place: Json = CLAIM) -> Json:
    return {**found, "status": status, "sourceLocation": place}


def output(*results: Json, goals: list[Json] | None = REACHED) -> dict[str, str]:
    """Writes what CBMC 6.11 prints for the given results and for what the checks reach."""
    written = {"result.json": json.dumps([{"program": "CBMC 6.11.0"}, {"result": results}])}
    if goals is not None:
        written["coverage.json"] = json.dumps([{"goals": goals}])
    return written


def bounds(evidence: Evidence) -> list[str]:
    return [found.condition for found in evidence.assumptions if found.kind == "bound"]


async def judge(recorded: Mapping[str, str], specification: str = HARNESS) -> Evidence:
    symbol = "fact" if specification else "proof"
    return await verify("cbmc", Recorded(recorded), task(SOURCES, ("a.c", symbol), specification))


async def test_a_recursion_limit_bounds_the_pass() -> None:
    limit = result(TOO_DEEP, "FAILURE", CODE)
    sandbox = Recorded(output(result(HOLDS), limit))
    evidence = await verify("cbmc", sandbox, task(SOURCES, ("a.c", "fact"), HARNESS))
    assert evidence.verdict is Verdict.BOUNDED_PASS
    assert bounds(evidence) == ["The recursion at a.c:1 goes at most 256 calls deep"]
    assert "--unwind 256" in sandbox.scripts[-1]


async def test_a_failure_in_the_code_is_a_counterexample() -> None:
    evidence = await judge(output(result(HOLDS), result(OVERFLOW, "FAILURE", CODE)))
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.reason == "CBMC found inputs that violate: arithmetic overflow on unsigned *."


@pytest.mark.parametrize("status", ["UNKNOWN", "ERROR"])
async def test_only_a_success_counts_as_passed(status: str) -> None:
    evidence = await judge(output(result(HOLDS), result(OVERFLOW, status, CODE)))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "CBMC did not decide: arithmetic overflow on unsigned * at a.c:1."


async def test_a_pass_needs_the_report_of_what_the_checks_reach() -> None:
    evidence = await judge(output(result(HOLDS), goals=[]))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "CBMC did not report which code the checks reach."


@pytest.mark.parametrize(
    ("status", "reason"),
    [(TIMED_OUT, "CBMC reached the time limit."), (KILLED, "CBMC ran out of memory.")],
)
async def test_a_search_that_was_stopped_decides_nothing(status: int, reason: str) -> None:
    question = task(SOURCES, ("a.c", "fact"), HARNESS)
    for written in [{}, {"result.json": '[{"program": "CBMC 6.11.0"}, {"result": [{"prop'}]:
        evidence = await verify("cbmc", Stopped(status, written), question)
        assert evidence.verdict is Verdict.INCONCLUSIVE
        assert evidence.reason == reason


async def test_a_pass_whose_reach_was_not_measured_in_time_is_no_pass() -> None:
    sandbox = Stopped(TIMED_OUT, output(result(HOLDS), goals=None))
    evidence = await verify("cbmc", sandbox, task(SOURCES, ("a.c", "fact"), HARNESS))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "CBMC reached the time limit."


async def test_a_violation_found_before_the_time_ran_out_stands() -> None:
    violated = output(result(HOLDS, "FAILURE"), goals=None)
    sandbox = Stopped(TIMED_OUT, violated)
    evidence = await verify("cbmc", sandbox, task(SOURCES, ("a.c", "fact"), HARNESS))
    assert evidence.verdict is Verdict.COUNTEREXAMPLE


async def test_measures_what_the_checks_reach_only_after_a_pass() -> None:
    sandbox = Recorded(output(result(HOLDS)))
    await verify("cbmc", sandbox, task(SOURCES, ("a.c", "fact"), HARNESS))
    search, _, rest = sandbox.scripts[0].partition("\n")
    guard, _, measurement = rest.rpartition("&& exit $status\n")
    assert search.endswith("/result.json")
    assert guard.startswith("status=$?\nawk ")
    assert measurement.startswith("cbmc ")
    assert measurement.endswith(
        "--cover location --cover cover > /tmp/out/coverage.json\nexit $status"
    )


async def test_the_page_finds_both_commands_in_the_script() -> None:
    sandbox = Recorded(output(result(HOLDS)))
    await verify("cbmc", sandbox, task(SOURCES, ("a.c", "fact"), HARNESS))
    commands = re.findall(r"^cbmc (.+) > /tmp/out/(\S+)$", sandbox.scripts[0], re.MULTILINE)
    assert [name for _, name in commands] == ["result.json", "coverage.json"]


@pytest.mark.parametrize(
    ("last", "verdict"), [("satisfied", "bounded_pass"), ("failed", "inconclusive")]
)
async def test_a_proof_from_the_sources_has_to_reach_its_end(last: str, verdict: str) -> None:
    goals = [
        {
            "description": "block 1 (lines a.c:proof:3,4)",
            "status": "satisfied",
            "sourceLocation": END,
        },
        {"description": "block 2 (lines a.c:proof:5,6)", "status": last, "sourceLocation": END},
    ]
    passed = result({"property": "proof.assertion.1", "description": "a factorial is positive"})
    evidence = await judge(output(passed, goals=goals), specification="")
    assert evidence.verdict.value == verdict
    assert bounds(evidence) == ["n < 5"]
    if last == "failed":
        assert evidence.reason.endswith("reaches the end of proof.")


async def test_rejects_a_loop_limit_that_allows_no_iteration() -> None:
    evidence = await judge(output(result(HOLDS)), f"// unwind: 0\n{HARNESS}")
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == "Specification rejected. `// unwind: 0` is not a bound of at least 1."


@pytest.mark.parametrize(
    ("folder", "unit", "include"),
    [
        ("my dir", "my dir/b.c", "-Imy dir"),
        ("-x", "./-x/b.c", "-I-x"),
        ("$(touch pwned); it's", "$(touch pwned); it's/b.c", "-I$(touch pwned); it's"),
    ],
)
async def test_a_path_reaches_cbmc_as_one_argument(folder: str, unit: str, include: str) -> None:
    sources = {
        f"{folder}/a.c": '#include "b.h"\nint twice(int n) { return 2 * half(n); }\n',
        f"{folder}/b.c": "int half(int n) { return n / 2; }\n",
        f"{folder}/b.h": "int half(int n);\n",
    }
    specification = 'void harness(void) { INPUT(int, n); CHECK(twice(n) <= n, "never more"); }'
    sandbox = Recorded(output(result(HOLDS)))
    await verify("cbmc", sandbox, task(sources, (f"{folder}/a.c", "twice"), specification))
    arguments = shlex.split(sandbox.scripts[0].splitlines()[0])
    assert arguments[:3] == ["cbmc", "theophrastus_harness.c", unit]
    assert sorted(arguments[3:5]) == sorted(["-I.", include])
    assert arguments[5:7] == ["--function", "harness"]


async def test_links_the_definition_next_to_the_target() -> None:
    sources = {
        "src/a.c": "int half(int n);\nint twice(int n) { return 2 * half(n); }\n",
        "src/half.c": "int half(int n) { return n / 2; }\n",
        "mocks/half.c": "int half(int n) { return 0; }\n",
    }
    specification = 'void harness(void) { INPUT(int, n); CHECK(twice(n) <= n, "never more"); }'
    sandbox = Recorded(output(result(HOLDS)))
    await verify("cbmc", sandbox, task(sources, ("src/a.c", "twice"), specification))
    assert sandbox.scripts[0].startswith("cbmc theophrastus_harness.c src/half.c -I. --function")


async def test_does_not_guess_which_of_two_definitions_the_target_calls() -> None:
    sources = {
        "src/a.c": "int half(int n);\nint twice(int n) { return 2 * half(n); }\n",
        "drivers/half.c": "int half(int n) { return n / 2; }\n",
        "mocks/half.c": "int half(int n) { return 0; }\n",
    }
    specification = 'void harness(void) { INPUT(int, n); CHECK(twice(n) <= n, "never more"); }'
    sandbox = Recorded(output(result(HOLDS)))
    evidence = await verify("cbmc", sandbox, task(sources, ("src/a.c", "twice"), specification))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == (
        "Specification rejected. half is defined in drivers/half.c and mocks/half.c, and nothing "
        "tells which of them twice calls."
    )
    assert not sandbox.scripts
