"""SymbiYosys, which runs Yosys and SMT solvers on Verilog."""

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from tree_sitter import Node

from theophrastus.analysis import Unit, language_of, parse, text_of, walk
from theophrastus.domain import (
    Assumption,
    Check,
    Counterexample,
    Evidence,
    Language,
    Location,
    Verdict,
)
from theophrastus.engines.base import Engine, SpecificationError, Task, passed, plural
from theophrastus.engines.c_family import SPECIFICATION, directives
from theophrastus.engines.sby.vcd import read_cycles
from theophrastus.sandbox import Execution

_DEFAULT_DEPTH = 20
_WRAPPER = "module theophrastus_specification;\n"
_DECLARATIONS = {"net_decl_assignment", "variable_decl_assignment", "param_assignment"}
_LVALUES = {"net_lvalue", "variable_lvalue"}
_FORBIDDEN = {
    "bind_directive": "bind other modules",
    "module_instantiation": "instantiate modules",
    "parameter_override": "override parameters",
}
_FUNCTIONS = {
    "$allconst",
    "$allseq",
    "$anyconst",
    "$anyseq",
    "$bits",
    "$changed",
    "$clog2",
    "$countones",
    "$fell",
    "$initstate",
    "$onehot",
    "$onehot0",
    "$past",
    "$rose",
    "$signed",
    "$stable",
    "$unsigned",
}
_COMMENT = re.compile(r"//\s*(.+?)\s*$")
_PLACE = re.compile(r"^(.+?):(\d+)\.")
_ERROR = re.compile(r"^SBY .*?((?:\S+:\d+: )?(?:ERROR|syntax error).*)$", re.MULTILINE)
_LISTED = re.compile(r'type="ASSERT" location="(\S+?)" id="(\S+?)"')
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


@dataclass(frozen=True)
class _Design:
    """The sources with the specification inserted at the end of the target module."""

    files: dict[str, str]
    path: str
    first: int
    """The line of the merged file on which the specification starts."""
    length: int

    def location(self, place: str) -> Location | None:
        """Maps a position in the merged design back to the file the user knows."""
        match = _PLACE.match(place)
        if match is None:
            return None
        path, line = match[1].removeprefix("src/"), int(match[2])
        if path != self.path or line < self.first or not self.length:
            return Location(path=path, line=line)
        if line < self.first + self.length:
            return Location(path=SPECIFICATION, line=line - self.first + 1)
        return Location(path=path, line=line - self.length)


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

    async def _verify(self, task: Task) -> Evidence:
        unit = task.unit
        design = _insert(task)
        assumptions = list(_assumptions(task))
        depth = int(directives(task.specification).get("depth", _DEFAULT_DEPTH))
        sources = _files(task)
        read = "\n".join(
            [
                *(f"read -incdir {folder}" for folder in _folders(sources)),
                *(f"read -formal {path}" for path in sources if not path.endswith(("vh", "svh"))),
            ]
        )
        configuration = _TASK.format(
            half=max(task.timeout // 2, 1),
            quarter=max(task.timeout // 4, 1),
            depth=depth,
            read=read,
            top=unit.name,
            files="\n".join(f"{path} {path}" for path in sources),
        )
        files = {**design.files, "task.sby": configuration}
        execution = await self._sandbox.run(self.image, files, _SCRIPT, task.timeout + 10)
        evidence = _interpret(execution, design, assumptions, depth).model_copy(
            update={
                "command": "sby -f task.sby",
                "inputs": {"task.sby": configuration, unit.path: design.files[unit.path]},
                "seconds": execution.seconds,
            }
        )
        if evidence.counterexample is None:
            return evidence
        return await self._replay(evidence, execution, design, sources, unit)

    async def _replay(
        self,
        evidence: Evidence,
        execution: Execution,
        design: _Design,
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
        compiled = " ".join(path for path in sources if not path.endswith(("vh", "svh")))
        includes = " ".join(f"-I {folder}" for folder in _folders(sources))
        script = (
            f"iverilog -g2012 {includes} -o simulation testbench.v {compiled} || exit 0\n"
            "vvp -n simulation"
        )
        files = {**design.files, "testbench.v": testbench}
        simulation = await self._sandbox.run(self.image, files, script, 60)
        line = _merged_line(design, example.location)
        replayed = f"{design.path}:{line}: " in simulation.stdout + simulation.stderr
        if replayed:
            artifacts["simulation.log"] = simulation.stdout + simulation.stderr
        example = example.model_copy(update={"steps": steps, "replayed": replayed})
        return evidence.model_copy(update={"counterexample": example, "artifacts": artifacts})


def _insert(task: Task) -> _Design:
    unit = task.unit
    text = task.sources[unit.path]
    if not task.specification:
        return _Design(dict(task.sources), unit.path, 0, 0)
    _audit(task.specification, unit)
    lines = text.splitlines()
    end = unit.end_line - 1
    before, _, after = lines[end].rpartition("endmodule")
    added = task.specification.splitlines()
    merged = [*lines[:end], before, *added, f"endmodule{after}", *lines[end + 1 :]]
    files = {**task.sources, unit.path: "\n".join(merged) + "\n"}
    return _Design(files, unit.path, end + 2, len(added) + 1)


def _audit(specification: str, unit: Unit) -> None:
    """Rejects anything that could change the design instead of observing it."""
    root = parse(f"{_WRAPPER}{specification}\nendmodule", Language.VERILOG)
    declared = _declared(root)
    known = _identifiers(parse(unit.text, Language.VERILOG))
    if clash := sorted(declared & known):
        raise SpecificationError(f"Choose names the module does not use: {', '.join(clash)}.")
    for node in walk(root):
        if node.type in _FORBIDDEN:
            raise SpecificationError(f"A specification must not {_FORBIDDEN[node.type]}.")
        if node.type in _LVALUES and not any(child.type in _LVALUES for child in node.children):
            name = next((text_of(n) for n in walk(node) if n.type == "simple_identifier"), "")
            if name not in declared:
                raise SpecificationError(f"A specification must not drive `{name}`.")
        if node.type == "system_tf_identifier" and text_of(node) not in _FUNCTIONS:
            raise SpecificationError(f"`{text_of(node)}` is not allowed in a specification.")
    if not any(node.type == "assert" for node in walk(root)):
        raise SpecificationError("A specification needs at least one `assert`.")
    inputs = _inputs(unit) | _symbolic(root)
    for assume in _assumes(root):
        if not inputs & _identifiers(assume):
            condition = " ".join(text_of(assume).split())
            raise SpecificationError(f"An assumption must constrain an input: {condition}")


def _assumptions(task: Task) -> Iterator[Assumption]:
    texts = [(unit.text, "In the sources") for unit in [task.unit, *_modules(task)]]
    if task.specification:
        wrapped = f"{_WRAPPER}{task.specification}\nendmodule"
        texts.append((wrapped, "Stated by the specification"))
    for text, origin in texts:
        lines = text.splitlines()
        for assume in _assumes(parse(text, Language.VERILOG)):
            comment = _COMMENT.search(lines[assume.end_point.row])
            yield Assumption(
                kind="precondition",
                condition=_guarded(assume),
                reason=comment[1] if comment else origin,
            )
    parameters = [
        text_of(node)
        for node in walk(parse(task.unit.text, Language.VERILOG))
        if node.type == "param_assignment"
        and node.parent is not None
        and node.parent.parent is not None
        and node.parent.parent.type == "parameter_declaration"
    ]
    if parameters:
        condition = f"Parameters keep their default values: {', '.join(parameters)}"
        yield Assumption(kind="bound", condition=condition, reason="Other values not examined")


def _assumes(root: Node) -> Iterator[Node]:
    kinds = {"simple_immediate_assume_statement", "assume_property_statement"}
    return (node for node in walk(root) if node.type in kinds)


def _guarded(assume: Node) -> str:
    """Writes an assumption together with the conditions under which it applies."""
    condition = re.sub(r"^assume\s*(?:property\s*)?|;$", "", " ".join(text_of(assume).split()))
    guards = []
    child, parent = assume, assume.parent
    while parent is not None:
        if parent.type == "conditional_statement":
            predicate = next((n for n in parent.children if n.type == "cond_predicate"), None)
            branches = [n for n in parent.children if n.type == "statement_or_null"]
            negated = child in branches[1:]
            guards.append(f"{'not ' if negated else ''}({text_of(predicate)})")
        child, parent = parent, parent.parent
    return f"{condition} when {' and '.join(reversed(guards))}" if guards else condition


def _declared(root: Node) -> set[str]:
    nodes = (node for node in walk(root) if node.type in _DECLARATIONS)
    return {text_of(name) for node in nodes for name in node.children[:1]}


def _symbolic(root: Node) -> set[str]:
    """Returns the specification's own variables that a solver may choose freely."""
    return {
        name
        for node in walk(root)
        if node.type in ("data_declaration", "package_or_generate_item_declaration")
        and re.search(r"\(\*\s*any(?:const|seq)\s*\*\)", _with_attributes(node))
        for name in _declared(node)
    }


def _with_attributes(node: Node) -> str:
    before = node.prev_named_sibling
    return (text_of(before) if before and before.type == "attribute_instance" else "") + text_of(
        node
    )


def _inputs(unit: Unit) -> set[str]:
    names, direction = set(), ""
    for node in walk(parse(unit.text, Language.VERILOG)):
        if node.type == "ansi_port_declaration":
            stated = next((text_of(n) for n in walk(node) if n.type == "port_direction"), "")
            direction = stated or direction
            name = node.child_by_field_name("port_name")
            if direction != "output" and name is not None:
                names.add(text_of(name))
        elif node.type == "input_declaration":
            names |= _identifiers(node)
    return names


def _identifiers(root: Node) -> set[str]:
    return {text_of(node) for node in walk(root) if node.type == "simple_identifier"}


def _modules(task: Task) -> list[Unit]:
    return task.code.dependencies(task.unit)


def _files(task: Task) -> list[str]:
    """Returns the files that define the modules in use, and every header."""
    headers = [
        path
        for path in task.sources
        if language_of(path) is Language.VERILOG and path.endswith(("vh", "svh"))
    ]
    return [*headers, *dict.fromkeys(u.path for u in [task.unit, *_modules(task)])]


def _folders(paths: Iterable[str]) -> list[str]:
    return sorted({str(PurePosixPath(path).parent) for path in paths})


def _merged_line(design: _Design, location: Location | None) -> int:
    if location is None:
        return 0
    if location.path == SPECIFICATION:
        return location.line + design.first - 1
    return location.line


def _interpret(
    execution: Execution, design: _Design, assumptions: list[Assumption], depth: int
) -> Evidence:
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
        tools={name.lower(): version for name, version in versions},
        log=log or execution.stdout[-4000:],
    )
    if failed:
        location = design.location(failed[0]["location"])
        violated = _statement(location, design) or failed[0]["name"]
        return common.model_copy(
            update={
                "verdict": Verdict.COUNTEREXAMPLE,
                "reason": f"A trace of {plural(failed[0]['depth'] + 1, 'cycle')} violates "
                f"`{violated}`.",
                "counterexample": Counterexample(violated=violated, location=location, steps=[]),
            }
        )
    if not succeeded:
        if "ERROR" in outcome.values() or not any(outcome.values()):
            return common
        reason = "The solvers reached the time limit."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    reached = {
        location.line
        for row in rows
        if row["kind"] == "COVER" and row["status"] == "PASS"
        if (location := design.location(row["location"])) and location.path == SPECIFICATION
    }
    skipped = [line for line in _assert_lines(design) if line not in reached]
    if skipped or outcome["cover"] != "PASS":
        where = f"the check on line {skipped[0]} of the specification" if skipped else "a check"
        reason = f"The pass is vacuous. No trace of {depth} cycles reaches {where}."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if not proved:
        condition = f"Only the first {depth} clock cycles were examined"
        assumptions = [
            *assumptions,
            Assumption(kind="bound", condition=condition, reason="No proof by induction was found"),
        ]
    reason = f"No reachable state violates {plural(len(listed), 'check')}."
    if not proved:
        reason = f"No trace of {depth} cycles violates {plural(len(listed), 'check')}."
    return common.model_copy(
        update={"verdict": passed(assumptions), "reason": reason, "assumptions": assumptions}
    )


def _assert_lines(design: _Design) -> list[int]:
    """Returns the lines of the specification that hold an assertion."""
    if not design.length:
        return []
    lines = design.files[design.path].splitlines()[design.first - 1 :][: design.length - 1]
    root = parse(_WRAPPER + "\n".join(lines) + "\nendmodule", Language.VERILOG)
    return sorted({node.start_point.row for node in walk(root) if node.type == "assert"})


def _check(place: str, design: _Design, failed: bool, succeeded: bool) -> Check:
    location = design.location(place)
    return Check(
        description=_statement(location, design) or place,
        status="failed" if failed else "passed" if succeeded else "unknown",
        location=location,
    )


def _statement(location: Location | None, design: _Design) -> str:
    """Returns the source line of a check, which says more than its generated name."""
    if location is None:
        return ""
    path = design.path if location.path == SPECIFICATION else location.path
    lines = design.files.get(path, "").splitlines()
    line = _merged_line(design, location)
    return lines[line - 1].strip() if 0 < line <= len(lines) else ""
