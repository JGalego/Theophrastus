"""Compares the engine of the web page with SymbiYosys on the same specifications.

The page runs Yosys as WebAssembly. Here it runs from the SymbiYosys image.
"""

import json

import pytest

from tests.conftest import Verify, example
from tests.engines.test_sby import FIXED, GRANT, LEVEL
from theophrastus.browser import Page
from theophrastus.domain import Evidence, Run, RunStatus, Verdict
from theophrastus.engines import create_engines
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FIFO = example("verilog/fifo_level.v")
SCRIPT = """yosys -s script.ys > stdout 2>&1
cp stdout *.json *.il *.txt *.vcd /tmp/out/ 2> /dev/null; true"""
COUNTER = """module counter (input wire clk, input wire rst, output reg [7:0] count);
    always @(posedge clk) count <= rst ? 8'd0 : count == 8'd99 ? 8'd0 : count + 8'd1;
endmodule
"""


async def run_yosys(script: str, files: str, seconds: int) -> str:
    sandbox = Sandbox(Settings())
    image = create_engines(sandbox)["sby"].image
    workspace = {**json.loads(files), "script.ys": script}
    return json.dumps((await sandbox.run(image, workspace, SCRIPT, seconds)).files)


@pytest.fixture
def page() -> Page:
    return Page(run_yosys, "test")


async def check(page: Page, source: str, module: str, specification: str) -> Evidence:
    reply = await page.check("design.v", source, module, specification)
    return Evidence.model_validate_json(reply)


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


async def test_investigates_with_the_model_of_the_visitor(page: Page) -> None:
    planned = {
        "understanding": "Counts entries.",
        "properties": [
            {
                "title": "Never too full",
                "statement": "The level never exceeds eight.",
                "concern": "safety",
                "unit": "design.v:fifo_level",
                "engine": "sby",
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
    code = iter([LEVEL, FIXED["fifo_level.v"]])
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
            answer = f"```verilog\n{next(code)}\n```"
        return json.dumps({"choices": [{"message": {"content": answer}}]})

    updates: list[Run] = []
    await page.investigate(
        "design.v",
        FIFO,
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
