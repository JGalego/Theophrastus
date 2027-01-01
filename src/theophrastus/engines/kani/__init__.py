"""Kani, a bounded model checker for Rust."""

import json
import re
import shlex
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import count
from pathlib import PurePosixPath
from typing import Any

from tree_sitter import Node

from theophrastus.analysis import Unit, parse, qualified_name, text_of, walk
from theophrastus.domain import (
    Assumption,
    Check,
    Counterexample,
    Evidence,
    Language,
    Location,
    Step,
    Verdict,
)
from theophrastus.engines.base import Engine, SpecificationError, Task, passed, plural
from theophrastus.engines.c_family import SPECIFICATION, directives
from theophrastus.engines.harness import ENTRY, audit
from theophrastus.engines.unwinding import (
    DEFAULT,
    deepen,
    doublings,
    loop_bound,
    recursion_bound,
)
from theophrastus.sandbox import Execution

_FILE = "theophrastus_specification.rs"
_ENTRY = "theophrastus_entry"
_REPRODUCER = "reproducer"
_END = 'kani::cover!(true, "the end of the harness");'
_ENTERED = "the target runs"
_MODULE = f"""
#[cfg(kani)]
#[allow(unused_imports, unused_macros)]
mod theophrastus {{
    use super::*;
    macro_rules! require {{ ($condition:expr, $reason:literal) => {{ kani::assume($condition) }}; }}
    macro_rules! bound {{ ($condition:expr, $reason:literal) => {{ kani::assume($condition) }}; }}
    macro_rules! check {{
        ($condition:expr, $claim:literal) => {{{{
            kani::cover!(true, $claim);
            assert!($condition, $claim);
        }}}};
    }}
    include!("{_FILE}");
}}
"""
_PROOF = f"""
#[kani::proof]
fn {_ENTRY}() {{
    {ENTRY}();
    {_END}
}}
"""
_RESULT = re.compile(
    r"^Check \d+: (?P<id>.+)\n\s+- Status: (?P<status>\w+)\n\s+- Description: \"(?P<text>.*)\""
    r"(?:\n\s+- Location: (?P<path>.+?):(?P<line>\d+):\d+ in function .+)?",
    re.MULTILINE,
)
_TEST = re.compile(
    r"/// Check for `\w+`: \"(?P<text>[^\n]*)\"\n\s*"
    r"(?P<code>#\[test\]\nfn (?P<name>\w+).*?\n\})",
    re.DOTALL,
)
_PANIC = re.compile(r"panicked at (.+?):(\d+):\d+:")
_VALUE = re.compile(r"^\s+// (.+)$", re.MULTILINE)
_ERROR = re.compile(r"^error.*(?:\n(?!warning|error).*){0,12}", re.MULTILINE)
_STATUS = {"SUCCESS": "passed", "UNREACHABLE": "passed", "FAILURE": "failed"}
_LIMITS = {"unwind", "recursion"}

type Json = dict[str, Any]


@dataclass(frozen=True)
class _Workspace:
    files: dict[str, str]
    added: dict[str, str]
    command: str
    specification: str
    """The path of the file that holds the harness."""
    target: Location | None
    """Where the marker is that shows whether the target runs. A proof from the sources has none."""


@dataclass(frozen=True)
class _Output:
    report: Json
    checks: list[Check]
    entered: list[Location]
    """The places where an execution entered the target."""
    tests: list[re.Match[str]]
    tools: dict[str, str]


class Kani(Engine):
    name = "kani"
    title = "Kani"
    languages = frozenset({Language.RUST})
    strengths = (
        "Rust functions and methods. Panics, arithmetic overflow, undefined behaviour in unsafe "
        "code and functional properties. Covers every input of loop-free code. Otherwise bounded."
    )
    homepage = "https://github.com/model-checking/kani"
    licence = "MIT OR Apache-2.0"

    async def _verify(self, task: Task) -> Evidence:
        assumptions = audit(task)
        workspace = _prepare(task)

        async def attempt(unwind: int, seconds: int) -> tuple[Evidence, _Output]:
            script = (
                f"{workspace.command} --harness {_ENTRY} --default-unwind {unwind}"
                " -Z export-json --export-json /tmp/out/report.json"
                " -Z concrete-playback --concrete-playback=print"
            )
            execution = await self._sandbox.run(self.image, workspace.files, script, seconds)
            output = _read(execution)
            evidence = _interpret(execution, output, assumptions, unwind, workspace.target)
            update = {"command": script, "inputs": workspace.added, "seconds": execution.seconds}
            return evidence.model_copy(update=update), output

        unwind = int(directives(task.specification).get("unwind", DEFAULT))
        evidence, output = await deepen(attempt, doublings(unwind), task.timeout)
        return await self._replay(task, evidence, output, workspace)

    async def _replay(
        self, task: Task, evidence: Evidence, output: _Output, workspace: _Workspace
    ) -> Evidence:
        """Executes the unit test Kani derived from the counterexample against the real code."""
        example = evidence.counterexample
        test = next(
            (t for t in output.tests if example and _claim(t["text"]) == example.violated), None
        )
        if example is None or test is None:
            return evidence
        names = _input_names(task.specification or task.unit.text)
        found = _VALUE.findall(test["code"])
        values = dict(zip(_labels(names, found), found, strict=False))
        steps = [Step(label="Inputs", values=values)] if values else []
        evidence = evidence.model_copy(
            update={"counterexample": example.model_copy(update={"steps": steps})}
        )
        # Without values there is nothing a reader could run, so no replay is claimed.
        if not task.specification or not steps:
            return evidence
        files = dict(workspace.files)
        files[workspace.specification] += f"\n{test['code']}\n"
        command = workspace.command.replace("kani", "kani playback -Z concrete-playback", 1)
        script = f"{command} -- {shlex.quote(test['name'])}"
        execution = await self._sandbox.run(self.image, files, script, task.timeout)
        log = f"{execution.stdout}{execution.stderr}"
        panic = _PANIC.search(log)
        if panic is None:
            return evidence
        artifacts = {f"{_REPRODUCER}.rs": f"{test['code']}\n", f"{_REPRODUCER}.log": log}
        location = _location(panic[1], panic[2])
        replayed = example.model_copy(
            update={"location": location, "steps": steps, "replayed": True}
        )
        return evidence.model_copy(update={"artifacts": artifacts, "counterexample": replayed})


def _prepare(task: Task) -> _Workspace:
    """Changes the target file in ways that only exist while Kani compiles it."""
    unit = task.unit
    folder = PurePosixPath(unit.path).parent
    package = _package(unit.path, task.sources)
    command = f"kani {_quoted(unit.path)}"
    if package is not None:
        command = f"CARGO_NET_OFFLINE=true cargo kani --manifest-path {_quoted(package)}"
    source = task.sources[unit.path].encode(errors="surrogateescape")
    function = _function(source, unit)
    if not task.specification:
        files = {**task.sources, unit.path: _wrapped(source, function)}
        return _Workspace(files, {}, command, unit.path, None)
    path = str(folder / _FILE)
    added = {path: f"{task.specification}\n{_PROOF}"}
    marked, line = _marked(source, function)
    files = {**task.sources, unit.path: f"{marked}\n{_MODULE}", **added}
    return _Workspace(files, added, command, path, Location(path=unit.path, line=line))


def _quoted(path: str) -> str:
    """Quotes a path for the shell. A leading dash would otherwise read as an option."""
    return shlex.quote(f"./{path}" if path.startswith("-") else path)


def _function(source: bytes, unit: Unit) -> Node:
    return next(
        node
        for node in walk(parse(source.decode(errors="surrogateescape"), Language.RUST))
        if node.type == "function_item"
        and node.start_point.row + 1 == unit.line
        and qualified_name(node, text_of(node.child_by_field_name("name"))) == unit.name
    )


def _marked(source: bytes, function: Node) -> tuple[str, int]:
    """Puts a marker first in the target and returns its line. Kani reports whether an execution
    gets there, which no reading of the harness can tell."""
    body = function.child_by_field_name("body")
    if body is None:
        raise SpecificationError("The target has no body.")
    # Inner attributes have to stay first in a block.
    inner = [node for node in body.named_children if node.type == "inner_attribute_item"]
    position = inner[-1].end_byte if inner else body.start_byte + 1
    marker = f' kani::cover!(true, "{_ENTERED}");'.encode()
    marked = source[:position] + marker + source[position:]
    return marked.decode(errors="surrogateescape"), source.count(b"\n", 0, position) + 1


def _wrapped(source: bytes, function: Node) -> str:
    """Adds a proof that calls one from the sources and then marks the end of it.

    The proof from the sources keeps its body. The new one repeats its attributes, because they
    decide how Kani runs it, and stays on its last line, so that no line number changes.
    """
    attributes: list[str] = []
    sibling = function.prev_named_sibling
    while sibling is not None and sibling.type in (
        "attribute_item",
        "line_comment",
        "block_comment",
    ):
        if sibling.type == "attribute_item":
            attributes.insert(0, text_of(sibling))
        sibling = sibling.prev_named_sibling
    scope = function.parent.parent if function.parent is not None else None
    owner = "Self::" if scope is not None and scope.type == "impl_item" else ""
    name = text_of(function.child_by_field_name("name"))
    proof = f" {' '.join(attributes)} fn {_ENTRY}() {{ {owner}{name}(); {_END} }}".encode()
    wrapped = source[: function.end_byte] + proof + source[function.end_byte :]
    return wrapped.decode(errors="surrogateescape")


def _package(path: str, sources: Mapping[str, str]) -> str | None:
    """Returns the manifest of the Cargo package that contains `path`."""
    manifests = (str(folder / "Cargo.toml") for folder in PurePosixPath(path).parents)
    return next((name for name in manifests if "[package]" in sources.get(name, "")), None)


def _read(execution: Execution) -> _Output:
    try:
        report: Json = json.loads(execution.files.get("report.json", "{}"))
    except json.JSONDecodeError:
        report = {}  # The tool was interrupted while writing.
    results = list(_RESULT.finditer(execution.stdout))
    checks = [
        Check(
            description=_claim(match["text"]),
            status=_STATUS.get(match["status"], "unknown"),  # type: ignore[arg-type]
            location=_location(match["path"], match["line"]),
        )
        for match in results
        if ".cover." not in match["id"]
    ]
    entered = [
        location
        for match in results
        if ".cover." in match["id"] and match["text"] == _ENTERED and match["status"] == "SATISFIED"
        if (location := _location(match["path"], match["line"])) is not None
    ]
    tests = list(_TEST.finditer(execution.stdout))
    return _Output(report, checks, entered, tests, report.get("tools", {}))


def _interpret(
    execution: Execution,
    output: _Output,
    assumptions: list[Assumption],
    unwind: int,
    target: Location | None,
) -> Evidence:
    common = Evidence(
        verdict=Verdict.ERROR,
        reason="Kani could not analyse the program.",
        checks=[check for check in output.checks if _is_relevant(check)],
        assumptions=assumptions,
        tools=output.tools,
        log="\n".join(_ERROR.findall(execution.stderr + execution.stdout))[:8000],
    )
    if execution.timed_out:
        reason = "Kani reached the time limit."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    harnesses = output.report.get("harnesses", [])
    if len(harnesses) != 1 or harnesses[0]["outcome"]["kind"] != "COMPLETED":
        return common
    # The marker is in the target file, where a specification cannot put one of its own. Kani
    # names a file of a package from the root of the package.
    entered = target is None or any(
        place.line == target.line and f"/{target.path}".endswith(f"/{place.path}")
        for place in output.entered
    )
    return _judge(common, harnesses[0], unwind, entered)


def _judge(common: Evidence, harness: Json, unwind: int, entered: bool) -> Evidence:
    failures = harness["failed_properties"]
    limits = [_limit(f, unwind) for f in failures if f["class"] in _LIMITS]
    limited = common.model_copy(update={"assumptions": [*common.assumptions, *limits]})
    violations = [f for f in failures if f["class"] not in _LIMITS | {"unsupported_construct"}]
    if own := [f for f in violations if _is_own_defect(f)]:
        place = f"{SPECIFICATION}:{own[0]['line']}"
        reason = f"The specification itself is faulty: {own[0]['description']} at {place}."
        return common.model_copy(update={"reason": reason})
    if not entered:
        # A violation found without the target says nothing about it. The bounds are kept,
        # because a larger one may be what lets an execution get there.
        reason = (
            "The harness never runs the target. No execution satisfies the assumptions and "
            "enters it."
        )
        return limited.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if violations:
        return _violated(common, violations[0])
    if unsupported := [f for f in failures if f["class"] == "unsupported_construct"]:
        reason = f"The code reaches something Kani does not model: {unsupported[0]['description']}"
        return common.model_copy(update={"verdict": Verdict.UNSUPPORTED, "reason": reason})
    return _passed(limited, harness, bool(limits))


def _passed(common: Evidence, harness: Json, limited: bool) -> Evidence:
    """Decides what a run without a violation shows. `limited` says that it reached a bound."""
    covers = harness["covers"]
    if skipped := covers["total"] - len(covers["satisfied"]):
        reason = (
            "The pass is vacuous. No execution satisfies the assumptions and reaches "
            f"{plural(skipped, 'check')} of the specification."
        )
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if not limited and harness["outcome"]["verdict"] != "SUCCESS":
        return common
    total = harness["checks"]["total"] - len(harness["failed_properties"])
    checks = common.checks
    if limited:
        # Kani withdraws every other result once a bound is too small. Within the bound, which
        # the assumptions state, the checks that did not fail passed.
        checks = [
            check.model_copy(update={"status": "passed"}) if check.status == "unknown" else check
            for check in checks
            if "unwinding assertion" not in check.description
        ]
    return common.model_copy(
        update={
            "verdict": passed(common.assumptions),
            "reason": f"Kani found no violation in {plural(total, 'check')}.",
            "checks": checks,
        }
    )


def _violated(common: Evidence, failure: Json) -> Evidence:
    claim = _claim(failure["description"])
    check = next(
        (c for c in common.checks if c.status == "failed" and c.description == claim), None
    )
    location = check.location if check else None
    return common.model_copy(
        update={
            "verdict": Verdict.COUNTEREXAMPLE,
            "reason": f"Kani found inputs that violate: {claim}.",
            "counterexample": Counterexample(violated=claim, location=location, steps=[]),
        }
    )


def _limit(failure: Json, unwind: int) -> Assumption:
    place = f"{PurePosixPath(failure['file']).name}:{failure['line']}"
    return (recursion_bound if failure["class"] == "recursion" else loop_bound)(place, unwind)


def _is_own_defect(failure: Json) -> bool:
    """Tells whether the specification fails by itself, as with an overflow in its own arithmetic.

    Kani quotes the message of a claim and starts that of a bare assertion the same way each time.
    Any other failure there is a check the compiler added or a panic, neither of which is a claim.
    """
    stated = failure["class"] == "assertion" or failure["description"].startswith(
        ('"', "assertion failed")
    )
    return PurePosixPath(failure["file"]).name == _FILE and not stated


def _is_relevant(check: Check) -> bool:
    """Leaves out passing checks inside the standard library, which outnumber all others."""
    if check.status == "failed":
        return True
    return check.location is not None and not check.location.path.startswith(
        ("..", "/", "library/")
    )


def _location(path: str | None, line: str | None) -> Location | None:
    if path is None or line is None:
        return None
    name = SPECIFICATION if PurePosixPath(path).name == _FILE else str(PurePosixPath(path))
    return Location(path=name, line=int(line))


def _claim(description: str) -> str:
    return description.replace('\\"', '"').strip('"')


def _input_names(harness: str) -> list[tuple[str, int]]:
    """Returns the variable each `kani::any()` initialises and how many values it takes."""
    names = []
    for call in walk(parse(harness, Language.RUST)):
        if call.type != "call_expression":
            continue
        if not text_of(call.child_by_field_name("function")).startswith("kani::any"):
            continue
        parent = call.parent
        name, length = "", 1
        if parent is not None and parent.type == "let_declaration":
            name = text_of(parent.child_by_field_name("pattern")).removeprefix("mut ")
            size = re.search(r";\s*(\d+)\]$", text_of(parent.child_by_field_name("type")))
            length = int(size[1]) if size else 1
        elif parent is not None and parent.type == "field_initializer":
            name = text_of(parent.child_by_field_name("field"))
        names.append((name, length))
    return names


def _labels(names: list[tuple[str, int]], values: list[str]) -> Iterator[str]:
    """Labels values with variable names, or numbers them when the two do not line up."""
    if sum(length for _, length in names) != len(values):
        yield from (f"input {number}" for number, _ in zip(count(1), values, strict=False))
        return
    for number, (name, length) in enumerate(names, 1):
        label = name or f"input {number}"
        yield from [label] if length == 1 else (f"{label}[{index}]" for index in range(length))
