import pytest

from tests.conftest import Verify, example
from theophrastus.domain import Concern, Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FIFO = ("fifo_level.v", "fifo_level")
FIXED = {
    "fifo_level.v": example("verilog/fifo_level.v").replace(
        "write && !(read", "write && !full && !(read"
    )
}
LEVEL = """reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // the design starts in reset
    if (started) assert (level <= 4'd8);
end"""
GRANT = """reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst);
    if (started) assert (grant != 2'b11);
    if (started && !$past(rst)) assert ((grant & ~$past(request)) == 0);
end"""


async def test_proves_every_reachable_state(verify: Verify) -> None:
    evidence = await verify("sby", ("arbiter.v", "arbiter"), GRANT)
    assert evidence.verdict is Verdict.PROVEN
    assert [check.status for check in evidence.checks] == ["passed", "passed"]


async def test_replays_a_waveform_in_a_simulator(verify: Verify) -> None:
    evidence = await verify("sby", FIFO, LEVEL, concern=Concern.SAFETY)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    assert "9" in {step.values["level"] for step in evidence.counterexample.steps}
    assert {"testbench.v", "trace.vcd"} <= evidence.artifacts.keys()
    assert evidence.assumptions[0].reason == "the design starts in reset"


async def test_proves_the_corrected_design(verify: Verify) -> None:
    evidence = await verify("sby", FIFO, LEVEL, replace=FIXED)
    assert evidence.verdict is Verdict.PROVEN


async def test_treats_clocks_as_independent(verify: Verify) -> None:
    """Both registers toggle, but nothing keeps their clocks in step."""
    source = """module two (input clk, input other, input rst, output reg a, output reg b);
    always @(posedge clk) a <= rst ? 1'b0 : !a;
    always @(posedge other) b <= rst ? 1'b0 : !b;
endmodule
"""
    specification = LEVEL.replace("level <= 4'd8", "a == b")
    evidence = await verify("sby", ("two.v", "two"), specification, replace={"two.v": source})
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert "independent" in evidence.limitations[0]
    together = {"two.v": source.replace("posedge other", "posedge clk")}
    evidence = await verify("sby", ("two.v", "two"), specification, replace=together)
    assert evidence.verdict is Verdict.PROVEN
    assert not evidence.limitations


async def test_withdraws_a_vacuous_pass(verify: Verify) -> None:
    unreachable = LEVEL.replace("if (started) assert", "if (started && rst && !rst) assert")
    evidence = await verify("sby", FIFO, unreachable)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason


@pytest.mark.parametrize(
    ("addition", "complaint"),
    [
        ("always @(posedge clk) level <= 0;", "must not drive `level`"),
        ("assign full = 0;", "must not drive `full`"),
        ("always @(*) assume (level < 8);", "must constrain an input"),
        ("reg level;", "The module already has level"),
        ("fifo_level other (.clk(clk));", "must not instantiate modules"),
        ('initial $readmemh("x", started);', "`$readmemh` is not allowed"),
        ("`define QUIET assume\nalways @* `QUIET (level < 9);", "macros or directives"),
        ("restrict property (level < 9);", "must not use `restrict`"),
        ("always @(posedge clk) assert (level < 9;", "is not valid Verilog"),
    ],
)
async def test_rejects_specifications_that_change_the_design(
    verify: Verify, addition: str, complaint: str
) -> None:
    evidence = await verify("sby", FIFO, f"{LEVEL}\n{addition}")
    assert evidence.verdict is Verdict.ERROR
    assert complaint in evidence.reason


async def test_names_what_the_design_assumes_out_of_sight(verify: Verify) -> None:
    macro = "`define QUIET(signal) always @(posedge clk) assume (!signal)\n"
    hidden = "    `QUIET(write);\n    restrict property (!read);\nendmodule"
    sources = {"fifo_level.v": macro + example("verilog/fifo_level.v").replace("endmodule", hidden)}
    evidence = await verify("sby", FIFO, LEVEL, replace=sources)
    assert evidence.verdict is Verdict.PROVEN
    assert [(a.condition, a.reason) for a in evidence.assumptions[1:]] == [
        ("`QUIET(write)", "In the sources at fifo_level.v:23"),
        ("restrict property (!read)", "In the sources at fifo_level.v:24"),
    ]


async def test_finds_a_check_that_is_a_statement_of_the_module(verify: Verify) -> None:
    """Yosys lets such a statement begin where the one before it ends."""
    specification = f"{LEVEL}\n\nassert property (!started || level <= 4'd8);"
    evidence = await verify("sby", FIFO, specification, replace=FIXED)
    assert evidence.verdict is Verdict.PROVEN
    assert [
        (check.description, check.location and check.location.line) for check in evidence.checks
    ] == [
        ("if (started) assert (level <= 4'd8)", 5),
        ("assert property (!started || level <= 4'd8)", 8),
    ]


async def test_finds_the_checks_of_a_file_in_a_folder_named_src(verify: Verify) -> None:
    sources = {"src/fifo_level.v": FIXED["fifo_level.v"]}
    evidence = await verify("sby", ("src/fifo_level.v", "fifo_level"), LEVEL, replace=sources)
    assert evidence.verdict is Verdict.PROVEN
    assert [check.description for check in evidence.checks] == [
        "if (started) assert (level <= 4'd8)"
    ]


async def test_checks_a_design_without_a_clock(verify: Verify) -> None:
    source = """module average (input [7:0] first, input [7:0] second, output [7:0] result);
    assign result = (first + second) >> 1;
endmodule
"""
    specification = "always @* if (first <= second) assert (first <= result && result <= second);"
    target = ("average.v", "average")
    evidence = await verify("sby", target, specification, replace={"average.v": source})
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    values = evidence.counterexample.steps[0].values
    assert (int(values["first"]) + int(values["second"])) % 256 // 2 == int(values["result"])
