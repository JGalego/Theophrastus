"""ESBMC, a context-bounded model checker for C and C++ with k-induction."""

import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any, override

from theophrastus.analysis import Unit, parse, text_of, walk
from theophrastus.domain import (
    Assumption,
    Check,
    Concern,
    Counterexample,
    Evidence,
    Language,
    Location,
    Step,
    Verdict,
)
from theophrastus.engines.base import Engine, SpecificationError, Task, passed, plural
from theophrastus.engines.c_family import (
    HEADER,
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
from theophrastus.engines.unwinding import (
    DEFAULT,
    context_bound,
    deepen,
    doublings,
    is_limited,
    loop_bound,
)
from theophrastus.sandbox import Execution

_MIN_CONTEXTS = 2
_MAX_INDUCTION_DEPTH = 32
_CHECKS = "--overflow-check --memory-leak-check --ub-shift-check"
_ASSUME = "__ESBMC_assume"
# ESBMC loses track of a structure that never got a value once a reference to it goes to one of
# two calls, and then reports a violation that is none. An explicit arbitrary value avoids that.
_INPUTS = """#ifdef __cplusplus
extern "C"
#endif
void __ESBMC_init_object(void *);
#define INPUT(type, name) type name; __ESBMC_init_object(&name)
#define INPUT_ARRAY(type, name, size) type name[size]; __ESBMC_init_object(&name)"""
_CANARY = "theophrastus_canary"
_FALSE_CLAIM = "do { (void)(condition); __ESBMC_assert(0, claim); } while (0)"
_ENTERED = '__ESBMC_assert(0, "the target");'
_STATUS = {"PASSED": "passed", "FAILED": "failed"}
_VERSION = re.compile(r"ESBMC version (\S+)")
_SECTION = re.compile(r"^(\S.*), function .+$")
# ESBMC writes some members as a choice from the whole, such as `{ .size=3 }.size`.
_MEMBER = re.compile(r"\{.*?\.(\w+)=([^,{}]+?)(?:,.*)? \}\.\1")
_RESULT = re.compile(r"^\s+([A-Z]+)\s+\[(.+?)\]\s+line\s+(\d+)\s+(.+)$")
_BASE_CASE = "Checking base case, k ="
_VERDICT = re.compile(r"^VERIFICATION (\w+)$", re.MULTILINE)
_VIOLATED = 1
"""The exit status of ESBMC after it found a violation."""
_NO_BODY = re.compile(r"no body for function (\w+)")
_ERROR = re.compile(r"^(?:ERROR: .+|\S+:\d+:\d+: error: .+)$", re.MULTILINE)

type Json = dict[str, Any]


@dataclass(frozen=True)
class _Result:
    """A row of the table in which ESBMC lists what it checked."""

    status: str
    identifier: str
    description: str
    location: Location

    @property
    def is_own_defect(self) -> bool:
        return self.location.path == SPECIFICATION and ".assertion." not in self.identifier


class Esbmc(Engine):
    name = "esbmc"
    title = "ESBMC"
    languages = frozenset({Language.C, Language.CPP})
    strengths = (
        "C++ classes and templates, C and C++ threads, and loops without a fixed limit, which it "
        "can prove by k-induction. Also checks memory safety, leaks and undefined behaviour."
    )
    homepage = "https://github.com/esbmc/esbmc"
    licence = "Apache-2.0"

    @override
    def outline(self, unit: Unit) -> str:
        return outline(unit)

    async def _verify(self, task: Task) -> Evidence:
        assumptions = [*audit(task), PLATFORM]
        header = vocabulary(_ASSUME, "__ESBMC_assert(condition, claim)", _INPUTS)
        workspace = prepare(task, header)
        options = directives(task.specification)
        unwind = int(options.get("unwind", DEFAULT))
        first = int(options.get("contexts", _MIN_CONTEXTS))
        if min(unwind, first) < 1:
            raise SpecificationError("`// unwind:` and `// contexts:` take a bound of at least 1.")
        threaded = task.concern is Concern.CONCURRENCY

        async def attempt(contexts: int, seconds: int) -> tuple[Evidence, Execution]:
            if threaded:
                mode = f"--unwind {unwind} --no-unwinding-assertions --context-bound {contexts}"
                flags = f"{mode} --data-races-check"
                bounds = [loop_bound("every location", unwind), context_bound(contexts)]
            else:
                depth = max(unwind, _MAX_INDUCTION_DEPTH)
                flags, bounds = f"--k-induction --max-k-step {depth} --multi-property", []
            script = _script(workspace, flags)
            execution = await self._sandbox.run(self.image, workspace.files, script, seconds)
            evidence = _interpret(execution, [*assumptions, *bounds]).model_copy(
                update={"command": script, "inputs": workspace.added, "seconds": execution.seconds}
            )
            return evidence, execution

        contexts = range(first, first + _MIN_CONTEXTS + 1) if threaded else [0]
        evidence, execution = await deepen(attempt, contexts, task.timeout)
        if evidence.verdict in (Verdict.PROVEN, Verdict.BOUNDED_PASS):
            limit = _depth(execution) or unwind
            bounds = [limit] if is_limited(evidence) else doublings(unwind)
            return await self._reject_vacuous(evidence, workspace, task, bounds)
        values = _inputs(_violations(execution))
        return await replay(task, evidence, values, self._sandbox, self.image)

    async def _reject_vacuous(
        self, evidence: Evidence, workspace: Workspace, task: Task, bounds: list[int]
    ) -> Evidence:
        """Replaces every claim with a false one. An engine that still passes never got there."""
        path = f"{_CANARY}{PurePosixPath(workspace.units[0]).suffix}"
        end = '__ESBMC_assert(0, "the end of the harness");'
        files = {
            **workspace.files,
            HEADER: vocabulary(_ASSUME, _FALSE_CLAIM, _INPUTS),
            path: f'#include "{workspace.units[0]}"\n'
            f"void {_CANARY}(void) {{ {workspace.entry}(); {end} }}\n",
        }
        # ESBMC does not list the claims that it finds unreachable while it simplifies.
        claims = Counter([(path, 2), *((SPECIFICATION, line) for line in check_lines(task))])
        target = task.unit
        if task.specification:
            # A harness can call something else by the name of the target. A claim that is
            # false at the start of the target tells whether an execution gets there.
            files[target.path], line = _marked(task)
            claims[target.path, line] += 1
        canary = replace(workspace, units=[path, *workspace.units[1:]], entry=_CANARY, files=files)
        reached: set[tuple[str, int, str]] = set()
        remaining = float(task.timeout)
        for bound in bounds:
            script = (
                f"esbmc {canary.arguments} --unwind {bound} --no-unwinding-assertions"
                " --no-standard-checks --multi-property 2>&1"
            )
            seconds = max(int(remaining), 1)
            execution = await self._sandbox.run(self.image, canary.files, script, seconds)
            for result in _results(execution.stdout):
                if result.status == "FAILED":
                    reached.add((result.location.path, result.location.line, result.identifier))
            remaining -= execution.seconds
            missed = claims - Counter((file, line) for file, line, _ in reached)
            if not missed or remaining <= 1:
                break
        if not missed:
            return evidence
        file, line = min(missed)
        where = {SPECIFICATION: f"line {line} of the specification", path: "its end"}.get(
            file, target.name
        )
        reason = (
            f"The pass may be vacuous. Within {bound} loop iterations, ESBMC found no execution of "
            f"the harness that reaches {where}."
        )
        return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})


def _script(workspace: Workspace, flags: str) -> str:
    return (
        f"esbmc {workspace.arguments} {flags} {_CHECKS} --generate-json-report 2>&1\n"
        "status=$?\n"
        "cp report.json /tmp/out 2> /dev/null\n"
        "exit $status"
    )


def _interpret(execution: Execution, assumptions: list[Assumption]) -> Evidence:
    output = execution.stdout
    results = list(_results(output))
    version = _VERSION.search(output)
    common = Evidence(
        verdict=Verdict.ERROR,
        reason="ESBMC could not analyse the program.",
        checks=[_check(result) for result in results],
        assumptions=assumptions,
        tools={"esbmc": version[1] if version else ""},
        log="\n".join(_ERROR.findall(output)) or output[-4000:],
    )
    if missing := sorted(set(_NO_BODY.findall(output))):
        names = ", ".join(missing)
        reason = f"The sources do not define {names}. The specification must provide a stub."
        return common.model_copy(update={"reason": reason})
    failed = [result for result in results if result.status == "FAILED"]
    if own := [result for result in failed if result.is_own_defect]:
        place = f"{own[0].location.path}:{own[0].location.line}"
        reason = f"The specification itself is faulty: {own[0].description} at {place}."
        return common.model_copy(update={"reason": reason})
    if failed:
        return common.model_copy(
            update={
                "verdict": Verdict.COUNTEREXAMPLE,
                "reason": f"ESBMC found inputs that violate: {failed[0].description}.",
                "counterexample": _counterexample(failed[0], _violations(execution)),
            }
        )
    # ESBMC repeats the text of claims and the names of files, so only a whole line counts, and
    # only the last one, which nothing follows that a specification could have written.
    verdict = (_VERDICT.findall(output) or [""])[-1]
    if verdict == "FAILED" or execution.status == _VIOLATED:
        reason = "ESBMC reported a violation that the adapter could not read."
        return common.model_copy(update={"reason": reason})
    count = plural(len(results), "check")
    proved = verdict == "SUCCESSFUL" and execution.status == 0
    if proved and all(result.status == "PASSED" for result in results):
        return common.model_copy(
            update={
                "verdict": passed(assumptions),
                "reason": f"ESBMC found no violation in {count}.",
            }
        )
    return _undecided(common, execution)


def _marked(task: Task) -> tuple[str, int]:
    """Returns the file of the target with a false claim where the target starts, and its line."""
    unit = task.unit
    source = task.sources[unit.path]
    for node in walk(parse(source, unit.language)):
        body = node.child_by_field_name("body")
        if body is None or body.type != "compound_statement" or text_of(node) != unit.text:
            continue
        data = source.encode(errors="surrogateescape")
        start = body.start_byte + 1
        marked = data[:start] + _ENTERED.encode() + data[start:]
        return marked.decode(errors="surrogateescape"), body.start_point.row + 1
    return source, unit.line


def _depth(execution: Execution) -> int:
    """Returns how many loop iterations the finished base cases examined."""
    depth = 0
    for section in execution.stdout.split(_BASE_CASE)[1:]:
        if "No bug has been found in the base case" in section:
            depth = int(section.split(maxsplit=1)[0])
    return depth


def _undecided(common: Evidence, execution: Execution) -> Evidence:
    """Without a proof, the executions that the finished base cases examined still count."""
    if depth := _depth(execution):
        reason = f"ESBMC found no violation in executions of up to {depth} loop iterations."
        assumptions = [*common.assumptions, loop_bound("every location", depth)]
        update = {"verdict": Verdict.BOUNDED_PASS, "reason": reason, "assumptions": assumptions}
        return common.model_copy(update=update)
    if execution.timed_out:
        reason = "ESBMC reached the time limit."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    return common


def _results(output: str) -> Iterator[_Result]:
    path = ""
    for line in output.partition("** Results:")[2].splitlines():
        if match := _SECTION.match(line):
            path = str(PurePosixPath(match[1]))
        elif match := _RESULT.match(line):
            place = Location(path=path, line=int(match[3]))
            yield _Result(match[1], match[2], match[4].strip(), place)


def _violations(execution: Execution) -> list[Json]:
    try:
        reports: list[Json] = json.loads(execution.files.get("report.json", "[]"))
    except json.JSONDecodeError:
        return []  # The tool was interrupted while writing.
    return [report for report in reports if report.get("status") == "violation"]


def _check(result: _Result) -> Check:
    return Check(
        description=result.description,
        status=_STATUS.get(result.status, "unknown"),  # type: ignore[arg-type]
        location=result.location,
    )


def _counterexample(result: _Result, violations: list[Json]) -> Counterexample:
    matching = [report for report in violations if _violated(report) == result.description]
    steps: list[Step] = []
    for step in matching[0]["steps"] if matching else []:
        if step["type"] == "assignment":
            label = f"{PurePosixPath(step['file'])}:{step['line']}"
            if not steps or steps[-1].label != label:
                steps.append(Step(label=label, values={}))
            steps[-1].values[step["assignment"]["lhs"]] = _render(step["assignment"]["rhs"])
    return Counterexample(violated=result.description, location=result.location, steps=steps)


def _render(value: str | Json) -> str:
    """Writes a value as an initialiser."""
    if isinstance(value, str):
        member = _MEMBER.fullmatch(value)
        return member[2] if member else value
    members = (f".{name} = {_render(content)}" for name, content in value["members"].items())
    return f"{{ {', '.join(members)} }}"


def _violated(report: Json) -> str:
    claims = [step["assertion"]["comment"] for step in report["steps"] if "assertion" in step]
    return claims[-1] if claims else ""


def _inputs(violations: list[Json]) -> dict[str, str]:
    """Returns the initial value of every harness variable in the first reported trace."""
    values: dict[str, str] = {}
    for step in violations[0]["steps"] if violations else []:
        if step["type"] == "assignment" and step["file"] == SPECIFICATION:
            values.setdefault(step["assignment"]["lhs"], _render(step["assignment"]["rhs"]))
    return {name: value for name, value in values.items() if name.isidentifier()}
