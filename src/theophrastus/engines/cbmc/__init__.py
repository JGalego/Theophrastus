"""CBMC, a bounded model checker for C."""

import json
import re
from dataclasses import dataclass
from typing import Any, override

from theophrastus.analysis import Unit
from theophrastus.domain import (
    Assumption,
    Check,
    Counterexample,
    Coverage,
    Evidence,
    Language,
    Location,
    Step,
    Verdict,
)
from theophrastus.engines.base import Engine, Task, passed, plural
from theophrastus.engines.c_family import (
    PLATFORM,
    SPECIFICATION,
    Workspace,
    check_lines,
    directives,
    outline,
    prepare,
    replay,
    vocabulary,
)
from theophrastus.engines.harness import audit
from theophrastus.engines.unwinding import DEFAULT, deepen, doublings, is_limited, loop_bound
from theophrastus.sandbox import Execution

_OPTIONAL_CHECKS = {
    "conversion",
    "float-overflow",
    "memory-leak",
    "nan",
    "pointer-overflow",
    "unsigned-overflow",
}
_STATUS = {"SUCCESS": "passed", "FAILURE": "failed"}
_VERSION = re.compile(r"CBMC (\S+)")
_OBJECT = re.compile(r"&?(\w+)!\d+@\d+")
_CLAIM = "do { __CPROVER_assert(condition, claim); __CPROVER_cover(1); } while (0)"
"""Marks each claim that an execution gets past, because two claims can share a line."""
_MARKER = ".no-body.__CPROVER_cover"
_KILLED = 137
"""The exit status of a program that needed more memory than the sandbox offers."""

type Json = dict[str, Any]


@dataclass(frozen=True)
class _Output:
    results: list[Json]
    goals: list[Json]
    errors: str
    version: str

    def failures(self, *kinds: str) -> list[Json]:
        """Returns failed results whose property identifier names one of the given classes."""
        return [
            r
            for r in self.results
            if r["status"] == "FAILURE" and any(f".{kind}." in r["property"] for kind in kinds)
        ]

    @property
    def incomplete(self) -> list[Json]:
        """Loops and recursions that go on after the limit."""
        return self.failures("unwind", "recursion")

    @property
    def violations(self) -> list[Json]:
        """Starts with the claims of the specification, which are what its author asked about."""
        found = [r for r in self.results if r["status"] == "FAILURE" and r not in self.incomplete]
        return sorted(found, key=lambda r: r.get("sourceLocation", {}).get("file") != SPECIFICATION)


class Cbmc(Engine):
    name = "cbmc"
    title = "CBMC"
    languages = frozenset({Language.C})
    strengths = (
        "C functions. Memory safety, undefined behaviour and functional properties. Covers every "
        "input of loop-free code and of loops with a fixed limit. Otherwise bounded."
    )
    homepage = "https://github.com/diffblue/cbmc"
    licence = "BSD-4-Clause"

    @override
    def outline(self, unit: Unit) -> str:
        return outline(unit)

    async def _verify(self, task: Task) -> Evidence:
        assumptions = [*audit(task), PLATFORM]
        workspace = prepare(task, vocabulary("__CPROVER_assume", _CLAIM))
        options = directives(task.specification)
        checks = _OPTIONAL_CHECKS.intersection(re.split(r"[ ,]+", options.get("checks", "")))
        flags = "".join(f" --{check}-check" for check in sorted(checks))

        async def attempt(unwind: int, seconds: int) -> tuple[Evidence, _Output]:
            script = _script(workspace, flags, unwind)
            execution = await self._sandbox.run(self.image, workspace.files, script, seconds)
            evidence = _interpret(execution, assumptions, unwind).model_copy(
                update={"command": script, "inputs": workspace.added, "seconds": execution.seconds}
            )
            return evidence, _read(execution)

        unwind = int(options.get("unwind", DEFAULT))
        evidence, output = await deepen(attempt, doublings(unwind), task.timeout)
        evidence = _reject_vacuous(evidence, output, task)
        return await replay(task, evidence, _inputs(output.violations), self._sandbox, self.image)


def _script(workspace: Workspace, flags: str, unwind: int) -> str:
    command = f"cbmc {workspace.arguments} --unwind {unwind} --drop-unused-functions --json-ui"
    return (
        f"{command} --trace{flags} > /tmp/out/result.json\n"
        "status=$?\n"
        f"{command} --cover location --cover cover > /tmp/out/coverage.json\n"
        "exit $status"
    )


def _read(execution: Execution) -> _Output:
    results: list[Json] = []
    goals: list[Json] = []
    errors: list[str] = []
    version = ""
    for name in ("result.json", "coverage.json"):
        try:
            messages: list[Json] = json.loads(execution.files.get(name, "[]"))
        except json.JSONDecodeError:
            continue  # The tool was interrupted while writing. The status explains why.
        for message in messages:
            found = message.get("result", [])
            results += [r for r in found if not r["property"].endswith(_MARKER)]
            goals += message.get("goals", [])
            if match := _VERSION.match(message.get("program", "")):
                version = match[1]
            if name == "result.json" and _is_error(message):
                place = message.get("sourceLocation", {})
                prefix = f"{place['file']}:{place['line']}: " if "line" in place else ""
                errors.append(prefix + message["messageText"])
    return _Output(results, goals, "\n".join(errors), version)


def _is_error(message: Json) -> bool:
    """CBMC only warns about a function without a declaration, whose type it has to guess."""
    text = message.get("messageText", "")
    guessed = text.endswith("is not declared") and not _is_builtin(message["sourceLocation"])
    return guessed or message.get("messageType") == "ERROR"


def _interpret(execution: Execution, assumptions: list[Assumption], unwind: int) -> Evidence:
    output = _read(execution)
    common = Evidence(
        verdict=Verdict.ERROR,
        reason="CBMC could not analyse the program.",
        checks=[_check(result) for result in output.results],
        assumptions=assumptions,
        tools={"cbmc": output.version},
        log=output.errors or execution.stderr,
    )
    if execution.timed_out or execution.status == _KILLED:
        limit = "reached the time limit" if execution.timed_out else "ran out of memory"
        update = {"verdict": Verdict.INCONCLUSIVE, "reason": f"CBMC {limit}."}
        return common.model_copy(update=update)
    if output.errors or not output.results:
        return common
    if missing := output.failures("no-body"):
        names = ", ".join(sorted({result["property"].rsplit(".", 1)[-1] for result in missing}))
        reason = f"The sources do not define {names}. The specification must provide a stub."
        return common.model_copy(update={"reason": reason})
    incomplete, violations = output.incomplete, output.violations
    own = [r for r in violations if _is_own_defect(r)]
    if own:
        reason = f"The specification itself is faulty: {_describe(own[0])}."
        return common.model_copy(update={"reason": reason})
    if violations:
        return common.model_copy(
            update={
                "verdict": Verdict.COUNTEREXAMPLE,
                "reason": f"CBMC found inputs that violate: {violations[0]['description']}.",
                "counterexample": _counterexample(violations[0]),
            }
        )
    assumptions = [*assumptions, *(loop_bound(_place(r), unwind) for r in incomplete)]
    count = plural(len(output.results) - len(incomplete), "check")
    return common.model_copy(
        update={
            "verdict": passed(assumptions),
            "reason": f"CBMC found no violation in {count}.",
            "checks": [_check(r) for r in output.results if r not in incomplete],
            "assumptions": assumptions,
        }
    )


def _reject_vacuous(evidence: Evidence, output: _Output, task: Task) -> Evidence:
    """Measures what the engine could reach and withdraws a pass that never got to its checks."""
    if evidence.verdict not in (Verdict.PROVEN, Verdict.BOUNDED_PASS):
        return evidence
    function = task.unit.name
    goals = [g for g in output.goals if _function(g) == function]
    unreached = [g for g in goals if g["status"] != "satisfied"]
    lines = sorted({int(g["sourceLocation"]["line"]) for g in unreached})
    coverage = Coverage(
        reached=len(goals) - len(unreached), total=len(goals), unreached_lines=lines
    )
    reached: set[int] = set()
    missed: set[int] = set()
    for goal in output.goals:
        if goal["description"].startswith("condition"):
            lines_of = reached if goal["status"] == "satisfied" else missed
            lines_of.add(int(goal["sourceLocation"]["line"]))
    skipped = [line for line in check_lines(task) if line in missed or line not in reached]
    if skipped or coverage.reached == 0:
        where = f"the check on line {skipped[0]} of the specification" if skipped else function
        reason = f"The pass is vacuous. No execution satisfies the assumptions and reaches {where}."
        if is_limited(evidence):
            reason += " A loop that needs more iterations than the limit can also be the cause."
        return evidence.model_copy(
            update={"verdict": Verdict.INCONCLUSIVE, "reason": reason, "coverage": coverage}
        )
    return evidence.model_copy(update={"coverage": coverage})


def _is_builtin(place: Json) -> bool:
    """Tells whether a place is in the library with which CBMC models functions like `malloc`."""
    file: str = place.get("file", "")
    return file.startswith("<builtin")


def _function(goal: Json) -> str:
    """Returns the name of a function without its parameters, which CBMC adds in C++."""
    name: str = goal["sourceLocation"].get("function", "")
    return name.partition("(")[0]


def _is_own_defect(result: Json) -> bool:
    """Tells whether the specification fails by itself and not because the sources called it."""
    place = result.get("sourceLocation", {})
    if ".assertion." in result["property"]:
        return False
    if place.get("file") != SPECIFICATION and not _is_builtin(place):
        return False
    callers: list[str] = []
    for step in result.get("trace", []):
        if step["stepType"] == "function-call":
            callers.append(step.get("sourceLocation", {}).get("file", SPECIFICATION))
        elif step["stepType"] == "function-return":
            callers.pop()
    return all(file == SPECIFICATION or file.startswith("<") for file in callers)


def _check(result: Json) -> Check:
    return Check(
        description=result["description"],
        status=_STATUS.get(result["status"], "unknown"),  # type: ignore[arg-type]
        location=_location(result),
    )


def _location(result: Json) -> Location | None:
    place = result.get("sourceLocation", {})
    if "file" not in place or "line" not in place:
        return None
    return Location(path=place["file"], line=int(place["line"]))


def _place(result: Json) -> str:
    location = _location(result)
    return f"{location.path}:{location.line}" if location else result["property"]


def _describe(result: Json) -> str:
    return f"{result['description']} at {_place(result)}"


def _counterexample(result: Json) -> Counterexample:
    steps: list[Step] = []
    for step in result.get("trace", []):
        place = step.get("sourceLocation", {})
        if step["stepType"] != "assignment" or step["hidden"] or "function" not in place:
            continue
        if _is_builtin(place):
            continue
        name = step["lhs"]
        if "$" in name or name.startswith("return_value"):
            continue
        label = f"{place['file']}:{place['line']}"
        if not steps or steps[-1].label != label:
            steps.append(Step(label=label, values={}))
        steps[-1].values[name] = _render(step["value"])
    location = _location(result)
    return Counterexample(violated=result["description"], location=location, steps=steps)


def _inputs(violations: list[Json]) -> dict[str, str]:
    """Returns the initial value of every harness variable in the trace of the reported failure."""
    values: dict[str, str] = {}
    for step in violations[0].get("trace", []) if violations else []:
        place = step.get("sourceLocation", {})
        if step["stepType"] == "assignment" and place.get("file") == SPECIFICATION:
            values.setdefault(step["lhs"], _render(step["value"]))
    return {name: value for name, value in values.items() if name.isidentifier()}


def _render(value: Json) -> str:
    """Writes a trace value as a C initialiser."""
    if "members" in value:
        # In C++, the name of a member includes its type.
        names = [member["name"].rpartition("::")[2] for member in value["members"]]
        values = [_render(member["value"]) for member in value["members"]]
        members = (f".{name} = {text}" for name, text in zip(names, values, strict=True))
        return f"{{ {', '.join(members)} }}"
    if "elements" in value:
        return f"{{ {', '.join(_render(e['value']) for e in value['elements'])} }}"
    data = value.get("data", "?")
    return str(data).lower() if isinstance(data, bool) else _OBJECT.sub(r"&\1", str(data))
