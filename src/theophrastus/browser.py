"""Runs Theophrastus inside a web page, where Yosys and the model are WebAssembly modules.

Planning, the rules for specifications and the evidence are the same as on a server. Only the
functions that reach the engine and the model differ. They exchange JSON with the page.
"""

import inspect
import json
import re
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self, override

import httpx

from theophrastus.agent import Investigation, Tools
from theophrastus.analysis import CodeMap
from theophrastus.domain import (
    Assumption,
    Check,
    Concern,
    Counterexample,
    Evidence,
    Run,
    RunStatus,
    Step,
    Target,
    Verdict,
)
from theophrastus.engines.base import Task, passed, plural
from theophrastus.engines.c_family import directives
from theophrastus.engines.sby import Sby
from theophrastus.engines.sby.specification import (
    Design,
    assumptions_of,
    clock_edges,
    files_of,
    folders_of,
    insert,
)
from theophrastus.models import Json, ModelError, OpenAICompatible
from theophrastus.sandbox import Execution, Sandbox, SandboxError
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree

_DEFAULT_DEPTH = 20
_TIMEOUT = 60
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

type RunYosys = Callable[[str, str, int], Awaitable[str]]
"""Takes a script, files as JSON and a time limit in seconds. Returns the files Yosys wrote as JSON,
with its output as `stdout`, or an empty object if it was stopped."""
type Chat = Callable[[str], Awaitable[str]]
"""Takes a request for a chat completion as JSON and returns the reply as JSON."""


class Page:
    """What the web page calls."""

    def __init__(self, run_yosys: RunYosys, version: str) -> None:
        self._settings = Settings(
            model_context=8192, properties=1, attempts=3, engine_timeout=_TIMEOUT
        )
        self._engine = Yosys(_WebAssembly(self._settings, run_yosys, version))

    async def check(self, path: str, source: str, module: str, specification: str) -> str:
        """Runs the engine on a specification the visitor wrote. No model is involved."""
        sources = {path: source}
        task = Task(
            sources=sources,
            code=CodeMap(sources),
            target=Target(path=path, symbol=module),
            concern=Concern.CORRECTNESS,
            specification=specification,
            timeout=_TIMEOUT,
        )
        return (await self._engine.verify(task)).model_dump_json()

    async def investigate(
        self, path: str, source: str, objective: str, chat: Chat, report: Callable[[str, str], None]
    ) -> None:
        """Lets the model of the visitor investigate. `report` gets a message and the run."""
        tree = SourceTree({path: source})
        model = _PageModel(self._settings, chat)
        run = Run(project_id="", snapshot=tree.digest, objective=objective, model=model.name)
        run.status = RunStatus.RUNNING
        tools = Tools(model=model, engines={"sby": self._engine}, settings=self._settings)

        def tell(message: str, _: str | None = None) -> None:
            report(message, run.model_dump_json())

        try:
            await Investigation(run, tree, None, tools, tell).conduct()
        except ModelError as error:
            run.status, run.error = RunStatus.FAILED, str(error)
            tell("The investigation failed.")
        else:
            run.status = RunStatus.COMPLETED
            tell("The investigation is complete.")


class _PageModel(OpenAICompatible):
    def __init__(self, settings: Settings, chat: Chat) -> None:
        super().__init__(settings, httpx.AsyncClient())
        self._complete = chat

    @override
    async def _post(self, path: str, body: Json, headers: dict[str, str]) -> Json:
        reply: Json = json.loads(await self._complete(json.dumps(body)))
        return reply


class _WebAssembly(Sandbox):
    """The browser confines WebAssembly, so it takes the place of a container."""

    def __init__(self, settings: Settings, run_yosys: RunYosys, version: str) -> None:
        super().__init__(settings)
        self._run_yosys = run_yosys
        self._version = version

    @override
    async def image_id(self, image: str) -> str:
        return self._version

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        started = time.monotonic()
        results = json.loads(await self._run_yosys(script, json.dumps(dict(files)), seconds))
        if "stdout" not in results:
            raise SandboxError("Yosys was stopped because it reached the time limit.")
        return Execution(0, results, time.monotonic() - started, timed_out=False)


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
    for number, assertion in enumerate(netlist.assertions):
        if _VIOLATED not in files.get(f"reach{number}.txt", ""):
            check = design.statement(design.location(assertion.place))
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
