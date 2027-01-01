"""Checks Verilog with Yosys alone, because the rest of SymbiYosys cannot run in a page."""

import inspect
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self, override

from theophrastus.browser.webassembly import WebAssembly
from theophrastus.domain import (
    Assumption,
    Check,
    Counterexample,
    Evidence,
    Location,
    Step,
    Verdict,
)
from theophrastus.engines.base import Task, passed, plural
from theophrastus.engines.c_family import SPECIFICATION, directives
from theophrastus.engines.sby import Sby
from theophrastus.engines.sby.specification import (
    Design,
    assumptions_of,
    clock_edges,
    files_of,
    folders_of,
    insert,
)
from theophrastus.models import Json

_DEFAULT_DEPTH = 20
_GENERATED = "theophrastus_"
_PREPARE = """prep -top {top} -flatten
async2sync
chformal -lower
chformal -early
memory_map
dffunmap
setundef -undriven -anyseq
setundef -anyseq
opt_clean
rename -enumerate -pattern {generated}%_
write_json netlist.json
write_rtlil netlist.il
"""
_PROVE = """read_rtlil netlist.il
tee -q -o prove.txt sat -tempinduct -prove-asserts -set-assumes -maxsteps {depth} -show-all \
-dump_vcd trace.vcd -dump_json trace.json
"""
_REACH = """tee -q -o reach{number}.txt sat -tempinduct -set-assumes -maxsteps {depth} \
-prove {enable} 1'0
"""
_PROVED = "Induction step proven: SUCCESS"
_VIOLATED = "model found for base case: FAIL"
_EXHAUSTED = "Reached maximum number of time steps"
_VERSION = re.compile(r"^\s*(?:Yosys|yosys -- .*?) (\d\S*)", re.MULTILINE)
_ERROR = re.compile(r"^.*ERROR: .*$", re.MULTILINE)
_TIMED_OUT = {"verdict": Verdict.INCONCLUSIVE, "reason": "Yosys reached the time limit."}


@dataclass(frozen=True)
class _Signal:
    """A bit of a wire, or a constant such as `1'0`."""

    wire: str
    index: int | None = None

    def __str__(self) -> str:
        return self.wire if self.index is None else f"{self.wire}[{self.index}]"

    def bit(self, cycle: Mapping[str, str]) -> str:
        return cycle.get(self.wire, self.wire)[-1 - (self.index or 0)]


@dataclass(frozen=True)
class _Assertion:
    """An assertion in the netlist. It is violated when `enable` is 1 and `condition` is 0."""

    place: str
    condition: _Signal
    enable: _Signal


@dataclass(frozen=True)
class _Netlist:
    assertions: list[_Assertion]
    names: list[str]
    """The signals to show in a trace. Ports come first, and clocks are left out."""
    clocked: bool

    @classmethod
    def read(cls, module: Json) -> Self:
        wires: Json = module["netnames"]
        signals: dict[object, _Signal] = {}
        for name, wire in wires.items():
            single = len(wire["bits"]) == 1
            for index, bit in enumerate(wire["bits"]):
                signals.setdefault(bit, _Signal(name, None if single else index))

        def signal(cell: Json, port: str) -> _Signal:
            [bit] = cell["connections"][port]
            return signals.get(bit, _Signal(f"1'{bit}"))

        cells = module["cells"].values()
        clocks = [cell["connections"]["CLK"] for cell in cells if "CLK" in cell["connections"]]
        return cls(
            assertions=[
                _Assertion(cell["attributes"].get("src", ""), signal(cell, "A"), signal(cell, "EN"))
                for cell in cells
                if cell["type"] == "$assert"
            ],
            names=[
                name
                for name in [
                    *module["ports"],
                    *(name for name in wires if name not in module["ports"]),
                ]
                if wires[name]["bits"] not in clocks
                and not name.startswith(_GENERATED)
                and "." not in name
            ],
            clocked=bool(clocks),
        )


class YosysModule(WebAssembly):
    program = "yosys"


class Yosys(Sby):
    """Checks Verilog with the SAT solver inside Yosys, which needs no other program."""

    title = "Yosys"
    strengths = (
        "Synthesisable Verilog modules. Proves safety properties for every reachable state by "
        "k-induction, or finds a waveform that violates them."
    )
    image = "@yowasp/yosys"
    directory = Path(inspect.getfile(Sby)).parent

    @override
    async def _verify(self, task: Task) -> Evidence:
        design = insert(task)
        depth = int(directives(task.specification).get("depth", _DEFAULT_DEPTH))
        sources = files_of(task)
        prepare = "\n".join(
            [
                *(f"read -incdir {folder}" for folder in folders_of(sources)),
                *(f"read -formal {path}" for path in sources if not path.endswith(("vh", "svh"))),
                _PREPARE.format(top=task.unit.name, generated=_GENERATED),
            ]
        )
        first = await self._sandbox.run(self.image, design.files, prepare, task.timeout)
        version = _VERSION.search(first.stdout)
        evidence = Evidence(
            verdict=Verdict.ERROR,
            reason="Yosys could not analyse the design.",
            assumptions=list(assumptions_of(task)),
            tools={"yosys": version[1]} if version else {},
            log="\n".join(_ERROR.findall(first.stdout)),
            seconds=first.seconds,
        )
        if first.timed_out:
            return evidence.model_copy(update=_TIMED_OUT)
        if "netlist.json" not in first.files:
            return evidence
        modules = json.loads(first.files["netlist.json"])
        if len(clock_edges(modules)) > 1:
            reason = "The design uses more than one clock edge, which this engine cannot model."
            return evidence.model_copy(update={"verdict": Verdict.UNSUPPORTED, "reason": reason})
        netlist = _Netlist.read(modules["modules"][task.unit.name])
        prove = _PROVE.format(depth=depth) + "".join(
            _REACH.format(number=number, enable=assertion.enable, depth=depth)
            for number, assertion in enumerate(netlist.assertions)
        )
        files = {"netlist.il": first.files["netlist.il"]}
        second = await self._sandbox.run(self.image, files, prove, task.timeout)
        evidence = evidence.model_copy(
            update={
                "command": "yosys prepare.ys && yosys prove.ys",
                "inputs": {
                    "prepare.ys": prepare,
                    "prove.ys": prove,
                    task.unit.path: design.files[task.unit.path],
                },
                "log": second.files.get("prove.txt", second.stdout)[-4000:],
                "seconds": first.seconds + second.seconds,
            }
        )
        if second.timed_out:
            return evidence.model_copy(update=_TIMED_OUT)
        return _interpret(second.files, evidence, design, netlist, depth)


def _interpret(
    files: Mapping[str, str],
    evidence: Evidence,
    design: Design,
    netlist: _Netlist,
    depth: int,
) -> Evidence:
    outcome = files.get("prove.txt", "")
    if _VIOLATED in outcome:
        return _violation(files, evidence, design, netlist)
    if _PROVED not in outcome and _EXHAUSTED not in outcome:
        return evidence
    unreached = [
        design.location(assertion.place)
        for number, assertion in enumerate(netlist.assertions)
        if _VIOLATED not in files.get(f"reach{number}.txt", "")
    ]
    ends = [end for assertion in netlist.assertions for end in _ends(design, assertion.place)]
    # Yosys leaves out a check that can never run, such as one in code that is not generated.
    unreached += [
        place
        for line in design.assert_lines()
        if (place := Location(path=SPECIFICATION, line=line)) not in ends
    ]
    if unreached:
        check = design.statement(unreached[0])
        reason = f"The pass is vacuous. No trace of {depth} cycles reaches `{check}`."
        return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    assumptions = evidence.assumptions
    reason = f"No reachable state violates {plural(len(netlist.assertions), 'check')}."
    if _PROVED not in outcome:
        reason = f"No trace of {depth} cycles violates {plural(len(netlist.assertions), 'check')}."
        condition = f"Only the first {depth} cycles were examined"
        why = "No proof by induction was found"
        assumptions = [*assumptions, Assumption(kind="bound", condition=condition, reason=why)]
    return evidence.model_copy(
        update={
            "verdict": passed(assumptions),
            "reason": reason,
            "assumptions": assumptions,
            "checks": [_check(design, a, None) for a in netlist.assertions],
        }
    )


def _violation(
    files: Mapping[str, str], evidence: Evidence, design: Design, netlist: _Netlist
) -> Evidence:
    """Reads the trace. Its last cycle violates at least one assertion."""
    # With a clock, the first entry is the state before the first cycle.
    cycles = list(_cycles(json.loads(files["trace.json"])))[int(netlist.clocked) :]
    last = cycles[-1]
    broken = [
        assertion
        for assertion in netlist.assertions
        if (assertion.enable.bit(last), assertion.condition.bit(last)) == ("1", "0")
    ]
    location = design.location(broken[0].place)
    violated = design.statement(location)
    steps = [
        Step(
            label=f"Cycle {number}",
            values={name: str(int(cycle[name], 2)) for name in netlist.names if name in cycle},
        )
        for number, cycle in enumerate(cycles)
    ]
    return evidence.model_copy(
        update={
            "verdict": Verdict.COUNTEREXAMPLE,
            "reason": f"A trace of {plural(len(steps), 'cycle')} violates `{violated}`.",
            "checks": [_check(design, a, broken) for a in netlist.assertions],
            "counterexample": Counterexample(violated=violated, location=location, steps=steps),
            "artifacts": {"trace.vcd": files["trace.vcd"]},
        }
    )


def _ends(design: Design, place: str) -> Iterator[Location]:
    """Yields the lines on which an assertion starts and ends.

    Yosys lets one that is a statement of the module start where the statement before it ends, so
    only its end is sure to be on a line of its own.
    """
    path, _, span = place.rpartition(":")
    for end in span.split("-"):
        if location := design.location(f"{path}:{end}"):
            yield location


def _check(design: Design, assertion: _Assertion, broken: list[_Assertion] | None) -> Check:
    """Describes a check. After a violation, nothing is known about the others."""
    location = design.location(assertion.place)
    description = design.statement(location)
    if broken is None:
        return Check(description=description, status="passed", location=location)
    status: Literal["failed", "unknown"] = "failed" if assertion in broken else "unknown"
    return Check(description=description, status=status, location=location)


def _cycles(trace: Json) -> Iterator[dict[str, str]]:
    """Decodes a WaveJSON file into the bits of every signal in each clock cycle."""
    signals = {}
    for signal in trace["signal"]:
        labels = iter(signal.get("data", []))
        bits: list[str] = []
        for symbol in signal["wave"]:
            bits.append(
                bits[-1] if symbol == "." else next(labels, "") if symbol in "=4" else symbol
            )
        signals[signal["name"]] = bits
    for number in range(max(len(bits) for bits in signals.values())):
        yield {name: bits[number] for name, bits in signals.items() if number < len(bits)}
