"""The audit of a specification and the reading of what Yosys and SymbiYosys report need no
engine, only output the way the engines write it."""

import json

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Location, Verdict

pytestmark = pytest.mark.anyio

SOURCE = """module fifo (
    input wire clk,
    input wire rst,
    input wire write,
    output reg [3:0] level
);
    always @(posedge clk) level <= rst ? 4'd0 : level + {3'd0, write && level != 4'd8};
endmodule
"""
LEVEL = """reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // the design starts in reset
    if (started) assert (level <= 4'd8);
end"""
# The specification begins on line 9 of the file that the engines read.
ASSUMED, ASSERTED = "fifo.v:12.19-12.31", "fifo.v:13.18-13.40"
MODULE_LEVEL = """reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst);
    if (started && rst && !rst) assert (level == 4'd3); end

assert property (level <= 4'd9);"""
GUARDED, AFTER_IT = "fifo.v:13.33-13.55", "fifo.v:13.60-15.32"


def netlist(*assumed: str) -> dict[str, str]:
    """Writes the netlist of Yosys with an assumption at each of the given places."""
    cells = {
        f"check{number}": {
            "type": "$check",
            "parameters": {"FLAVOR": "assume"},
            "attributes": {"src": place},
            "connections": {},
        }
        for number, place in enumerate(assumed)
    }
    return {"netlist.json": json.dumps({"modules": {"fifo": {"cells": cells}}})}


def proof(*reached: str, unreached: tuple[str, ...] = ()) -> dict[str, str]:
    """Writes what SymbiYosys reports after a proof, with a trace to each reached assertion."""
    covers = [(place, "PASS") for place in reached] + [(place, "FAIL") for place in unreached]
    rows = [
        {"kind": "COVER", "status": status, "location": place, "name": "fifo.check"}
        for place, status in covers
    ]
    listed = [
        f'<testcase type="ASSERT" location="{place}" id="check{number}">'
        for number, (place, _) in enumerate(covers)
    ]
    return {
        "prove": "PASS 0 0\n",
        "cover": "PASS 0 0\n" if not unreached else "FAIL 0 0\n",
        "properties.jsonl": "".join(f"{json.dumps(row)}\n" for row in rows),
        "properties.xml": "\n".join(listed),
        "versions": "SBY v0.72\n",
    }


@pytest.mark.parametrize(
    ("addition", "complaint"),
    [
        (
            "`define QUIET assume\nalways @(posedge clk) `QUIET (level == 0);",
            "macros or directives",
        ),
        ("always @(posedge clk) `QUIET (level == 0);", "macros or directives"),
        ('`include "quiet.vh"', "macros or directives"),
        ("`ifdef FORMAL\n`endif", "macros or directives"),
        ("restrict property (level == 0);", "must not use `restrict`"),
        (
            "always @(posedge clk) restrict (level == 0);",
            "Line 7 of the specification is not valid",
        ),
        (
            "always @(posedge clk) assert (level <= 4'd8;",
            "Line 7 of the specification is not valid",
        ),
        ("endmodule\nmodule other (input clk);", "must not end the module or begin another"),
        ("always @* assume #0 (level == 0);", "An assumption must constrain an input"),
    ],
)
async def test_rejects_a_specification_that_assumes_where_the_audit_cannot_look(
    addition: str, complaint: str
) -> None:
    sandbox = Recorded(netlist(ASSUMED), proof(ASSERTED))
    question = task({"fifo.v": SOURCE}, ("fifo.v", "fifo"), f"{LEVEL}\n{addition}")
    evidence = await verify("sby", sandbox, question)
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason.startswith("Specification rejected.")
    assert complaint in evidence.reason
    assert not sandbox.scripts


async def test_lists_an_assumption_that_only_the_netlist_shows() -> None:
    hidden = SOURCE.replace("endmodule", "    `QUIET(write);\nendmodule")
    sandbox = Recorded(
        netlist("fifo.v:8.27-8.42", "fifo.v:13.19-13.31"), proof("fifo.v:14.18-14.40")
    )
    evidence = await verify("sby", sandbox, task({"fifo.v": hidden}, ("fifo.v", "fifo"), LEVEL))
    assert evidence.verdict is Verdict.PROVEN
    assert [(a.condition, a.reason) for a in evidence.assumptions] == [
        ("rst when !started", "the design starts in reset"),
        ("`QUIET(write)", "In the sources at fifo.v:8"),
    ]


async def test_an_assumption_the_netlist_places_in_the_specification_must_be_one_of_its_own() -> (
    None
):
    sandbox = Recorded(netlist(ASSUMED, "fifo.v:13.5-13.17"), proof(ASSERTED))
    evidence = await verify("sby", sandbox, task({"fifo.v": SOURCE}, ("fifo.v", "fifo"), LEVEL))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == (
        "Specification rejected. Line 5 of the specification assumes something in a way that "
        "cannot be audited."
    )


async def test_a_pass_without_a_netlist_is_withdrawn() -> None:
    sandbox = Recorded({}, proof(ASSERTED))
    evidence = await verify("sby", sandbox, task({"fifo.v": SOURCE}, ("fifo.v", "fifo"), LEVEL))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "Yosys wrote no netlist, so what the design assumes is not known."


async def test_a_statement_of_the_module_is_found_where_it_is_written() -> None:
    """Yosys lets it begin where the statement before it ends, two lines further up."""
    sandbox = Recorded(netlist("fifo.v:12.19-12.31"), proof(GUARDED, AFTER_IT))
    question = task({"fifo.v": SOURCE}, ("fifo.v", "fifo"), MODULE_LEVEL)
    evidence = await verify("sby", sandbox, question)
    assert evidence.verdict is Verdict.PROVEN
    assert [(check.description, check.location) for check in evidence.checks] == [
        (
            "if (started && rst && !rst) assert (level == 4'd3); end",
            Location(path="specification", line=5),
        ),
        ("assert property (level <= 4'd9)", Location(path="specification", line=7)),
    ]


async def test_a_reached_statement_does_not_stand_in_for_the_one_before_it() -> None:
    sandbox = Recorded(netlist("fifo.v:12.19-12.31"), proof(AFTER_IT, unreached=(GUARDED,)))
    question = task({"fifo.v": SOURCE}, ("fifo.v", "fifo"), MODULE_LEVEL)
    evidence = await verify("sby", sandbox, question)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason.endswith("reaches the check on line 5 of the specification.")


async def test_a_file_in_a_folder_named_src_keeps_its_place() -> None:
    sandbox = Recorded(netlist(f"src/{ASSUMED}"), proof(f"src/{ASSERTED}"))
    question = task({"src/fifo.v": SOURCE}, ("src/fifo.v", "fifo"), LEVEL)
    evidence = await verify("sby", sandbox, question)
    assert evidence.verdict is Verdict.PROVEN
    assert [(check.description, check.location) for check in evidence.checks] == [
        ("if (started) assert (level <= 4'd8)", Location(path="specification", line=5))
    ]


@pytest.mark.parametrize("path", ["my rtl/fifo.v", "-fifo.v", "a;b.v", "$(touch pwned).v", "#.v"])
async def test_a_path_the_engines_cannot_name_is_not_supported(path: str) -> None:
    sandbox = Recorded(netlist(), proof())
    evidence = await verify("sby", sandbox, task({path: SOURCE}, (path, "fifo"), LEVEL))
    assert evidence.verdict is Verdict.UNSUPPORTED
    assert evidence.reason.startswith(f"SymbiYosys cannot read a file named `{path}`. Rename it")
    assert not sandbox.scripts
