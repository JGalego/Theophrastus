"""SymbiYosys, which runs Yosys and SMT solvers on Verilog."""

import json
import re
import shlex
from typing import Any, override

from theophrastus.analysis import Unit
from theophrastus.domain import (
    Assumption,
    Check,
    Counterexample,
    Evidence,
    Language,
    Location,
    Verdict,
)
from theophrastus.engines.base import Engine, Task, passed, plural
from theophrastus.engines.c_family import SPECIFICATION, directives
from theophrastus.engines.sby.specification import (
    Design,
    assumptions_of,
    clock_edges,
    files_of,
    folders_of,
    insert,
    outline,
    unaudited,
    unreadable,
)
from theophrastus.engines.sby.vcd import read_cycles
from theophrastus.sandbox import Execution

_DEFAULT_DEPTH = 20
_ERROR = re.compile(r"^SBY .*?((?:\S+:\d+: )?(?:ERROR|syntax error).*)$", re.MULTILINE)
_LISTED = re.compile(r'type="ASSERT" location="(\S+?)" id="(\S+?)"')
_SEVERAL_CLOCKS = (
    "The design uses several clock edges. They were treated as independent of each other."
)
_VERSION = re.compile(r"^(SBY|Yosys|Bitwuzla) v?(\S+)", re.MULTILINE)
_TASK = """[tasks]
prove
bmc
cover

[options]
prove: mode prove
bmc: mode bmc
cover: mode cover
prove: timeout {half}
bmc: timeout {quarter}
cover: timeout {quarter}
prove: aigsmt bitwuzla
depth {depth}
multiclock {multiclock}

[engines]
prove: smtbmc bitwuzla
prove: abc pdr
bmc: smtbmc bitwuzla
cover: smtbmc bitwuzla

[script]
{read}
prep -top {top}
cover: chformal -assert2cover

[files]
{files}
"""
_NETLIST = """{read}
prep -top {top} -flatten
memory_map
opt_clean
write_json netlist.json
"""
_SCRIPT = """sby -f task.sby prove
result=$(cut -d ' ' -f 1 task_prove/status)
[ "$result" = PASS ] || [ "$result" = FAIL ] || sby -f task.sby bmc
grep -qs FAIL task_prove/status task_bmc/status || sby -f task.sby cover
for name in prove bmc cover; do cp task_$name/status /tmp/out/$name 2> /dev/null; done
sby --statusfmt jsonl task.sby > /tmp/out/properties.jsonl
cat task_prove/task_prove.xml task_bmc/task_bmc.xml > /tmp/out/properties.xml 2> /dev/null
find task_prove task_bmc -name trace.vcd -exec cp {} /tmp/out/ ';' 2> /dev/null
find task_prove task_bmc -name trace_tb.v -exec cp {} /tmp/out/ ';' 2> /dev/null
{ sby --version; yosys --version; echo "Bitwuzla $(bitwuzla --version)"; } > /tmp/out/versions
"""

type Json = dict[str, Any]


class Sby(Engine):
    name = "sby"
    title = "SymbiYosys"
    languages = frozenset({Language.VERILOG})
    strengths = (
        "Synthesisable Verilog modules. Proves safety properties for every reachable state by "
        "k-induction and property directed reachability, or finds a waveform that violates them."
    )
    homepage = "https://github.com/YosysHQ/sby"
    licence = "ISC"

    @override
    def outline(self, unit: Unit) -> str:
        return outline(unit)

    async def _verify(self, task: Task) -> Evidence:
        unit = task.unit
        sources = files_of(task)
        if path := unreadable(sources):
            reason = (
                f"SymbiYosys cannot read a file named `{path}`. Rename it so that its path has "
                "only letters, digits and the characters `_ . / + -`."
            )
            return Evidence(verdict=Verdict.UNSUPPORTED, reason=reason)
        design = insert(task)
        assumptions = list(assumptions_of(task))
        depth = int(directives(task.specification).get("depth", _DEFAULT_DEPTH))
        read = "\n".join(
            [
                *(f"read -incdir {folder}" for folder in folders_of(sources)),
                *(f"read -formal {path}" for path in sources if not path.endswith(("vh", "svh"))),
            ]
        )
        script = "yosys -q -s netlist.ys; cp netlist.json /tmp/out/"
        files = {**design.files, "netlist.ys": _NETLIST.format(read=read, top=unit.name)}
        synthesis = await self._sandbox.run(self.image, files, script, task.timeout)
        # If the design is broken, there is no netlist and SymbiYosys explains why.
        netlist = json.loads(synthesis.files.get("netlist.json", '{"modules": {}}'))
        assumptions += unaudited(task, design, netlist)
        several = len(clock_edges(netlist)) > 1
        configuration = _TASK.format(
            multiclock="on" if several else "off",
            half=max(task.timeout // 2, 1),
            quarter=max(task.timeout // 4, 1),
            depth=depth,
            read=read,
            top=unit.name,
            files="\n".join(f"{path} {path}" for path in sources),
        )
        files = {**design.files, "task.sby": configuration}
        execution = await self._sandbox.run(self.image, files, _SCRIPT, task.timeout + 10)
        evidence = _interpret(execution, design, assumptions, depth, several=several).model_copy(
            update={
                "command": "sby -f task.sby",
                "inputs": {"task.sby": configuration, unit.path: design.files[unit.path]},
                "seconds": execution.seconds,
            }
        )
        accepted = evidence.verdict in (Verdict.PROVEN, Verdict.BOUNDED_PASS)
        if accepted and "netlist.json" not in synthesis.files:
            # The clocks and the assumptions of the design are only known from the netlist.
            reason = "Yosys wrote no netlist, so what the design assumes is not known."
            return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
        if evidence.counterexample is None:
            return evidence
        return await self._replay(evidence, execution, design, sources, unit)

    async def _replay(
        self,
        evidence: Evidence,
        execution: Execution,
        design: Design,
        sources: list[str],
        unit: Unit,
    ) -> Evidence:
        """Simulates the generated testbench with Icarus Verilog, independently of the solver."""
        example = evidence.counterexample
        testbench = execution.files.get("trace_tb.v", "")
        waveform = execution.files.get("trace.vcd", "")
        if example is None or not testbench:
            return evidence
        artifacts = {"testbench.v": testbench, "trace.vcd": waveform}
        steps = read_cycles(waveform, unit.name)
        compiled = [path for path in sources if not path.endswith(("vh", "svh"))]
        includes = [f"-I{folder}" for folder in folders_of(sources)]
        compiler = ["iverilog", "-g2012", *includes, "-o", "simulation", "testbench.v", *compiled]
        script = f"{shlex.join(compiler)} || exit 0\nvvp -n simulation"
        files = {**design.files, "testbench.v": testbench}
        simulation = await self._sandbox.run(self.image, files, script, 60)
        line = design.merged_line(example.location)
        replayed = f"{design.path}:{line}: " in simulation.stdout + simulation.stderr
        if replayed:
            artifacts["simulation.log"] = simulation.stdout + simulation.stderr
        example = example.model_copy(update={"steps": steps, "replayed": replayed})
        return evidence.model_copy(update={"counterexample": example, "artifacts": artifacts})


def _interpret(
    execution: Execution,
    design: Design,
    assumptions: list[Assumption],
    depth: int,
    *,
    several: bool,
) -> Evidence:
    """Reads the results. With several clocks, a step is less than a cycle of any of them."""
    rows: list[Json] = [
        json.loads(line) for line in execution.files.get("properties.jsonl", "").splitlines()
    ]
    failed = [row for row in rows if row["kind"] == "ASSERT" and row["status"] == "FAIL"]
    listed = dict.fromkeys(_LISTED.findall(execution.files.get("properties.xml", "")))
    outcome = {
        name: execution.files.get(name, "").partition(" ")[0].strip()
        for name in ("prove", "bmc", "cover")
    }
    proved = outcome["prove"] == "PASS"
    cycle = "time step" if several else "cycle"
    succeeded = proved or outcome["bmc"] == "PASS"
    versions = _VERSION.findall(execution.files.get("versions", ""))
    log = "\n".join(dict.fromkeys(_ERROR.findall(execution.stdout)))
    common = Evidence(
        verdict=Verdict.ERROR,
        reason="SymbiYosys could not analyse the design.",
        checks=[
            _check(
                place, design, name in {row["name"].split(".", 1)[-1] for row in failed}, succeeded
            )
            for place, name in listed
        ],
        assumptions=assumptions,
        limitations=[_SEVERAL_CLOCKS] if several else [],
        tools={name.lower(): version for name, version in versions},
        log=log or execution.stdout[-4000:],
    )
    if failed:
        location = design.location(failed[0]["location"])
        violated = design.statement(location) or failed[0]["name"]
        # Property directed reachability does not report the length of its trace.
        length = f" of {plural(failed[0]['depth'] + 1, cycle)}" if "depth" in failed[0] else ""
        return common.model_copy(
            update={
                "verdict": Verdict.COUNTEREXAMPLE,
                "reason": f"A trace{length} violates `{violated}`.",
                "counterexample": Counterexample(violated=violated, location=location, steps=[]),
            }
        )
    if not succeeded:
        if "ERROR" in outcome.values() or not any(outcome.values()):
            return common
        reason = "The solvers reached the time limit."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    reached = [
        row["location"] for row in rows if row["kind"] == "COVER" and row["status"] == "PASS"
    ]
    skipped = [
        line
        for line, column in design.asserts()
        if not any(
            design.holds(place, Location(path=SPECIFICATION, line=line), column)
            for place in reached
        )
    ]
    if skipped or outcome["cover"] != "PASS":
        where = f"the check on line {skipped[0]} of the specification" if skipped else "a check"
        reason = f"The pass is vacuous. No trace of {depth} {cycle}s reaches {where}."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if not proved:
        condition = f"Only the first {depth} {cycle}s were examined"
        assumptions = [
            *assumptions,
            Assumption(kind="bound", condition=condition, reason="No proof by induction was found"),
        ]
    reason = f"No reachable state violates {plural(len(listed), 'check')}."
    if not proved:
        reason = f"No trace of {depth} {cycle}s violates {plural(len(listed), 'check')}."
    return common.model_copy(
        update={"verdict": passed(assumptions), "reason": reason, "assumptions": assumptions}
    )


def _check(place: str, design: Design, failed: bool, succeeded: bool) -> Check:
    location = design.location(place)
    return Check(
        description=design.statement(location) or place,
        status="failed" if failed else "passed" if succeeded else "unknown",
        location=location,
    )
