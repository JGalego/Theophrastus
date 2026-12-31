"""Compares the engines of the web page with those on a server on the same specifications.

The page runs Yosys and CBMC as WebAssembly. Here they run from the images of the server.
"""

import json
import re
import shlex

import pytest

from tests.conftest import Verify, example
from tests.engines.test_cbmc import AVERAGE, HEARTBEAT
from tests.engines.test_esbmc import TRANSFER
from tests.engines.test_sby import FIXED, GRANT, LEVEL
from theophrastus.browser import Page
from theophrastus.browser.cbmc import PreprocessorError, preprocess
from theophrastus.domain import Evidence, Run, RunStatus, Verdict
from theophrastus.engines import create_engines
from theophrastus.engines.base import SpecificationError
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FIFO = example("verilog/fifo_level.v")
SCRIPT = """yosys -s script.ys > stdout 2>&1
cp stdout *.json *.il *.txt *.vcd /tmp/out/ 2> /dev/null; true"""
LEAP = """void harness(void) {
    INPUT(int, year);
    CHECK(!is_leap_year(year) || year % 2 == 0, "leap years are even");
}"""
COUNTER = """module counter (input wire clk, input wire rst, output reg [7:0] count);
    always @(posedge clk) count <= rst ? 8'd0 : count == 8'd99 ? 8'd0 : count + 8'd1;
endmodule
"""


async def run(program: str, script: str, files: str, seconds: int) -> str:
    sandbox = Sandbox(Settings())
    engines = create_engines(sandbox)
    workspace: dict[str, str] = json.loads(files)
    if program == "yosys":
        image = engines["sby"].image
        execution = await sandbox.run(image, workspace | {"script.ys": script}, SCRIPT, seconds)
        return json.dumps(execution.files)
    calls = json.loads(script).items()
    commands = [f"cbmc {shlex.join(call)} > /tmp/out/{output}" for output, call in calls]
    execution = await sandbox.run(engines["cbmc"].image, workspace, "\n".join(commands), seconds)
    return json.dumps(execution.files | {"status": str(execution.status)})


async def version_of(program: str) -> str:
    return f"{program} from the image"


@pytest.fixture
def page() -> Page:
    return Page(run, version_of)


async def check(
    page: Page, source: str, symbol: str, specification: str, path: str = "design.v"
) -> Evidence:
    reply = await page.check(path, source, symbol, specification)
    return Evidence.model_validate_json(reply)


@pytest.mark.parametrize(
    ("path", "symbol", "specification"),
    [
        ("heartbleed.c", "heartbeat", HEARTBEAT),
        ("moving_average.c", "average", AVERAGE),
        ("moving_average.c", "average", AVERAGE.replace("CHECK(", "if (first != first) CHECK(")),
        ("moving_average.c", "average", AVERAGE.replace("CHECK(", "undeclared(")),
        ("leap_year.c", "is_leap_year", LEAP),
    ],
    ids=["heartbleed", "overflow", "vacuous", "broken", "proof"],
)
async def test_agrees_with_cbmc(
    page: Page, verify: Verify, path: str, symbol: str, specification: str
) -> None:
    ours = await check(page, example(f"c/{path}"), symbol, specification, path)
    theirs = await verify("cbmc", (path, symbol), specification)
    assert ours.verdict is theirs.verdict, ours.log
    assert ours.reason == theirs.reason
    assert ours.assumptions == theirs.assumptions
    if ours.counterexample and theirs.counterexample:
        assert ours.counterexample.location == theirs.counterexample.location
        assert not ours.counterexample.replayed


async def test_checks_references_in_cpp(page: Page) -> None:
    source = example("cpp/transfer.cpp")
    broken = await check(page, source, "transfer", TRANSFER, "transfer.cpp")
    assert broken.verdict is Verdict.COUNTEREXAMPLE, broken.log
    assert broken.counterexample is not None
    assert broken.counterexample.violated == "no money appears"
    fixed = source.replace("from.balance = remaining;", "from.balance -= amount;").replace(
        "to.balance = increased;", "to.balance += amount;"
    )
    proven = await check(page, fixed, "transfer", TRANSFER, "transfer.cpp")
    assert proven.verdict is Verdict.PROVEN, proven.log


async def test_finds_the_function_a_specification_is_about(page: Page) -> None:
    source = example("c/leap_year.c")
    evidence = await check(page, source, "", LEAP, "leap_year.c")
    assert evidence.verdict is Verdict.PROVEN, evidence.log
    with pytest.raises(SpecificationError, match="calls no function"):
        await check(page, source, "", LEAP.replace("is_leap_year", "other"), "leap_year.c")


def test_keeps_the_lines_of_the_specification() -> None:
    harness = '#include "a.c"\n#include <stdint.h>\n#line 1 "specification"\n'
    files = {"a.c": "\n" * 9 + "int first;", "h.c": harness + "\n" * 9 + "uint8_t tenth;"}
    output = preprocess(files, "h.c")
    assert '#line 10 "a.c"\nint first;' in output
    assert '#line 10 "specification"\nuint8_t tenth;' in output


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ("#include <threads.h>", "The playground has no header threads.h."),
        ('#error "Not for this platform"', 'a.c:1: "Not for this platform"'),
    ],
)
def test_explains_what_the_preprocessor_rejects(source: str, problem: str) -> None:
    with pytest.raises(PreprocessorError, match=re.escape(problem)):
        preprocess({"a.c": source}, "a.c")


@pytest.mark.parametrize(
    ("source", "module", "specification"),
    [
        (example("verilog/arbiter.v"), "arbiter", GRANT),
        (FIFO, "fifo_level", LEVEL),
        (FIXED["fifo_level.v"], "fifo_level", LEVEL),
        (FIFO, "fifo_level", LEVEL.replace("if (started) assert", "if (rst && !rst) assert")),
        (FIFO, "fifo_level", "always @(posedge clk) assume (level < 8);"),
        (FIFO, "fifo_level", "always @(posedge clk) assert (undeclared);"),
    ],
    ids=["proof", "violation", "correction", "vacuous", "rejected", "broken"],
)
async def test_agrees_with_symbiyosys(
    page: Page, verify: Verify, source: str, module: str, specification: str
) -> None:
    ours = await check(page, source, module, specification)
    theirs = await verify("sby", ("design.v", module), specification, replace={"design.v": source})
    assert ours.verdict is theirs.verdict, ours.log
    assert ours.assumptions == theirs.assumptions
    assert (ours.counterexample is None) == (theirs.counterexample is None)
    if ours.counterexample and theirs.counterexample:
        assert ours.counterexample.violated == theirs.counterexample.violated


async def test_ends_a_trace_with_the_violation(page: Page) -> None:
    evidence = await check(page, FIFO, "fifo_level", LEVEL)
    assert evidence.counterexample is not None
    levels = [step.values["level"] for step in evidence.counterexample.steps]
    assert levels[1:] == [str(level) for level in range(10)]
    assert list(evidence.counterexample.steps[0].values)[:3] == ["rst", "write", "read"]
    assert [check.status for check in evidence.checks] == ["failed"]


async def test_checks_a_design_without_a_clock(page: Page) -> None:
    source = "module half (input [7:0] a, output [7:0] b); assign b = (a + 8'd1) >> 1; endmodule"
    evidence = await check(page, source, "half", "always @* assert (a == 0 || b != 0);")
    assert evidence.counterexample is not None
    assert [step.values for step in evidence.counterexample.steps] == [{"a": "255", "b": "0"}]


async def test_reports_a_bound_when_induction_fails(page: Page) -> None:
    specification = LEVEL.replace("level <= 4'd8", "count != 8'd200")
    evidence = await check(page, COUNTER, "counter", specification)
    assert evidence.verdict is Verdict.BOUNDED_PASS
    assert evidence.assumptions[-1].kind == "bound"


async def test_refuses_several_clocks(page: Page) -> None:
    source = COUNTER.replace("endmodule", "reg a; always @(negedge clk) a <= rst;\nendmodule")
    evidence = await check(
        page, source, "counter", LEVEL.replace("level <= 4'd8", "a || count != 8'd200")
    )
    assert evidence.verdict is Verdict.UNSUPPORTED


@pytest.mark.parametrize(
    ("path", "source", "unit", "engine", "specification", "fixed"),
    [
        ("design.v", FIFO, "fifo_level", "sby", LEVEL, FIXED["fifo_level.v"]),
        (
            "heartbleed.c",
            example("c/heartbleed.c"),
            "heartbeat",
            "cbmc",
            HEARTBEAT,
            example("c/heartbleed.c").replace(
                "    memcpy(", "    if (length > received) return 0;\n    memcpy("
            ),
        ),
    ],
    ids=["verilog", "c"],
)
async def test_investigates_with_the_model_of_the_visitor(  # noqa: PLR0913, PLR0917
    page: Page, path: str, source: str, unit: str, engine: str, specification: str, fixed: str
) -> None:
    planned = {
        "understanding": "Counts entries.",
        "properties": [
            {
                "title": "Never too full",
                "statement": "The level never exceeds eight.",
                "concern": "safety",
                "unit": f"{path}:{unit}",
                "engine": engine,
                "requested": True,
                "quote": "",
                "source": "",
                "priority": "high",
                "priority_reason": "Entries would be lost.",
            }
        ],
        "questions": [],
        "exclusions": [],
    }
    code = iter([specification, fixed])
    forms = {
        "Plan": planned,
        "Diagnosis": {"explanation": "x", "cause": "defect_in_code", "advice": ""},
        "Explanation": {"explanation": "Checks whether there is room."},
    }

    async def chat(request: str) -> str:
        form = json.loads(request).get("response_format")
        if form:
            schema = form["json_schema"]["schema"]
            if schema["title"] == "Plan":
                assert schema["properties"]["properties"]["maxItems"] == 1
            answer = json.dumps(forms[schema["title"]])
        else:
            answer = f"```\n{next(code)}\n```"
        return json.dumps({"choices": [{"message": {"content": answer}}]})

    updates: list[Run] = []
    await page.investigate(
        path,
        source,
        "Can it overflow?",
        chat,
        lambda _, run: updates.append(Run.model_validate_json(run)),
    )
    run = updates[-1]
    assert run.status is RunStatus.COMPLETED, run.error
    [item] = run.properties
    assert item.verdict is Verdict.COUNTEREXAMPLE
    assert item.fix is not None
    assert item.fix.evidence.verdict is Verdict.PROVEN
