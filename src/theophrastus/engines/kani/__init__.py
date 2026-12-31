"""Kani, a bounded model checker for Rust."""

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import count
from pathlib import PurePosixPath
from typing import Any

from theophrastus.analysis import parse, text_of, walk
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
from theophrastus.engines.base import Engine, Task, passed, plural
from theophrastus.engines.c_family import SPECIFICATION, directives
from theophrastus.engines.harness import ENTRY, audit
from theophrastus.engines.unwinding import DEFAULT, deepen, doublings, loop_bound
from theophrastus.sandbox import Execution

_FILE = "theophrastus_specification.rs"
_ENTRY = "theophrastus_entry"
_REPRODUCER = "reproducer"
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
    kani::cover!(true, "the end of the harness");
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

type Json = dict[str, Any]


@dataclass(frozen=True)
class _Workspace:
    files: dict[str, str]
    added: dict[str, str]
    command: str
    harness: str
    specification: str
    """The path of the file that holds the harness."""


@dataclass(frozen=True)
class _Output:
    report: Json
    checks: list[Check]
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
                f"{workspace.command} --harness {workspace.harness} --default-unwind {unwind}"
                " -Z export-json --export-json /tmp/out/report.json"
                " -Z concrete-playback --concrete-playback=print"
            )
            execution = await self._sandbox.run(self.image, workspace.files, script, seconds)
            output = _read(execution)
            evidence = _interpret(execution, output, assumptions, unwind).model_copy(
                update={"command": script, "inputs": workspace.added, "seconds": execution.seconds}
            )
            return evidence, output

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
        if not task.specification:
            return evidence
        files = dict(workspace.files)
        files[workspace.specification] += f"\n{test['code']}\n"
        command = workspace.command.replace("kani", "kani playback -Z concrete-playback", 1)
        script = f"{command} -- {test['name']}"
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
    """Appends a module to the target file that only exists while Kani compiles it."""
    unit = task.unit
    folder = PurePosixPath(unit.path).parent
    package = _package(unit.path, task.sources)
    command = f"kani {unit.path}"
    if package is not None:
        command = f"CARGO_NET_OFFLINE=true cargo kani --manifest-path {package}"
    if not task.specification:
        name = unit.name.rsplit("::", 1)[-1]
        return _Workspace(dict(task.sources), {}, command, name, unit.path)
    path = str(folder / _FILE)
    added = {path: f"{task.specification}\n{_PROOF}"}
    target = {unit.path: f"{task.sources[unit.path]}\n{_MODULE}"}
    return _Workspace({**task.sources, **target, **added}, added, command, _ENTRY, path)


def _package(path: str, sources: Mapping[str, str]) -> str | None:
    """Returns the manifest of the Cargo package that contains `path`."""
    manifests = (str(folder / "Cargo.toml") for folder in PurePosixPath(path).parents)
    return next((name for name in manifests if "[package]" in sources.get(name, "")), None)


def _read(execution: Execution) -> _Output:
    try:
        report: Json = json.loads(execution.files.get("report.json", "{}"))
    except json.JSONDecodeError:
        report = {}  # The tool was interrupted while writing.
    checks = [
        Check(
            description=_claim(match["text"]),
            status=_STATUS.get(match["status"], "unknown"),  # type: ignore[arg-type]
            location=_location(match["path"], match["line"]),
        )
        for match in _RESULT.finditer(execution.stdout)
        if ".cover." not in match["id"]
    ]
    return _Output(report, checks, list(_TEST.finditer(execution.stdout)), report.get("tools", {}))


def _interpret(
    execution: Execution, output: _Output, assumptions: list[Assumption], unwind: int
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
    return _judge(common, harnesses[0], unwind)


def _judge(common: Evidence, harness: Json, unwind: int) -> Evidence:
    failures = harness["failed_properties"]
    violations = [f for f in failures if f["class"] not in ("unwind", "unsupported_construct")]
    if violations:
        return _violated(common, violations[0])
    if unsupported := [f for f in failures if f["class"] == "unsupported_construct"]:
        reason = f"The code reaches something Kani does not model: {unsupported[0]['description']}"
        return common.model_copy(update={"verdict": Verdict.UNSUPPORTED, "reason": reason})
    limits = [loop_bound(f"{PurePosixPath(f['file']).name}:{f['line']}", unwind) for f in failures]
    assumptions = [*common.assumptions, *limits]
    covers = harness["covers"]
    if skipped := covers["total"] - len(covers["satisfied"]):
        reason = (
            "The pass is vacuous. No execution satisfies the assumptions and reaches "
            f"{plural(skipped, 'check')} of the specification."
        )
        update = {"verdict": Verdict.INCONCLUSIVE, "reason": reason, "assumptions": assumptions}
        return common.model_copy(update=update)
    if not limits and harness["outcome"]["verdict"] != "SUCCESS":
        return common
    total = harness["checks"]["total"] - len(failures)
    checks = common.checks
    if limits:
        # Kani withdraws every other result once a loop bound is too small. Within the bound,
        # which the assumptions state, the checks that did not fail passed.
        checks = [
            check.model_copy(update={"status": "passed"}) if check.status == "unknown" else check
            for check in checks
            if not check.description.startswith("unwinding assertion")
        ]
    return common.model_copy(
        update={
            "verdict": passed(assumptions),
            "reason": f"Kani found no violation in {plural(total, 'check')}.",
            "checks": checks,
            "assumptions": assumptions,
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
    name = SPECIFICATION if PurePosixPath(path).name == _FILE else path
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
