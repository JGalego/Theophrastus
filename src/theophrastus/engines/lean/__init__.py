"""Lean 4 with Mathlib, for mathematics the other engines cannot express."""

import json
import re
import shlex
from collections.abc import Iterator, Mapping
from pathlib import PurePosixPath

from pydantic import BaseModel, ConfigDict

from theophrastus.domain import Assumption, Check, Evidence, Language, Location, Verdict
from theophrastus.engines.base import Engine, Task, plural
from theophrastus.engines.c_family import SPECIFICATION
from theophrastus.sandbox import Execution

_MODULE = "TheophrastusSpecification"
_CHECKER = "TheophrastusChecker.lean"
_STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A file imports at its start, where only comments stand among the imports.
_HEADER = re.compile(
    r"\s+|--.*|/-|module\b|prelude\b|(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?([\w.]+)"
)
_COMMENT = re.compile(r"(?s).*?(?:/-|-/)")
_STATED = re.compile(r"\b(?:theorem|lemma)\s+((?:«[^»\n]*»|[^\s:({\[⦃«])+)")
# Lean writes a module that uses the module system in several parts.
_PARTS = ("", ".server", ".private")
_DIAGNOSTIC = re.compile(r"^(.+?):(\d+):\d+: (error|warning)(?:\([\w.]+\))?: (.+)$", re.MULTILINE)
_VERSION = re.compile(r"version ([\w.+-]+)")
_MATHLIB = re.compile(r"mathlib4 ([0-9a-f]{40})")
# Lean runs what a file says while it compiles it, so nothing that a compilation writes can be
# believed. The checker runs in a second container, which receives the compiled modules and none
# of their sources. It imports the library alone, reads the modules as data, has the kernel check
# every constant in them and describes the theorems of the last one.
_CHECK = """import Lean
{imports}
run_cmd do
  let mut constants : Std.HashMap Lean.Name Lean.ConstantInfo := {{}}
  let mut stated : Array Lean.Name := #[]
  for files in ({modules} : List (List String)) do
    let parts ← Lean.readModuleDataParts (files.toArray.map System.FilePath.mk)
    let some (last, _) := parts.back? | throwError "A module is empty."
    for constant in last.constants do
      constants := constants.insert constant.name constant
    stated := last.constNames
  let env := Lean.Environment.ofKernelEnv (← (← Lean.getEnv).toKernelEnv.replay constants)
  let report : Lean.Meta.MetaM Unit := do
    for name in stated do
      if let some (.thmInfo info) := env.find? name then
        let axioms ← Lean.collectAxioms name
        let type ← Lean.Meta.ppExpr info.type
        IO.println (Lean.Json.mkObj [
          ("name", Lean.toJson (Lean.privateToUserName name).toString),
          ("axioms", Lean.toJson (axioms.toList.map toString)),
          ("type", Lean.toJson type.pretty)]).compress
  discard <| report.run'.toIO {{ fileName := "", fileMap := default }} {{ env }}
"""


class _Theorem(BaseModel):
    """One line of the checker. Nothing else writes to its output, so a line of another shape
    means that none of it can be believed."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    axioms: list[str]
    type: str


class Lean(Engine):
    name = "lean"
    title = "Lean 4"
    languages = frozenset({Language.LEAN})
    strengths = (
        "Mathematical facts behind an algorithm, stated as theorems about a model written in "
        "Lean. Proves them for every input but says nothing about the original code by itself."
    )
    homepage = "https://github.com/leanprover/lean4"
    licence = "Apache-2.0"

    async def _verify(self, task: Task) -> Evidence:
        text = task.specification or task.sources[task.target.path]
        module = _MODULE if task.specification else PurePosixPath(task.target.path).stem
        if not _NAME.fullmatch(module):
            reason = (
                f"Lean cannot import `{task.target.path}`. Rename the file so that its name is a "
                "word of letters, digits and underscores."
            )
            return Evidence(verdict=Verdict.UNSUPPORTED, reason=reason)
        files, order, library = _modules(module, text, task.sources)
        building = "\n".join(
            [
                "export LEAN_PATH=$LEAN_PATH:/tmp/build",
                "lean --version > /tmp/out/version",
                *(_compile(number, path) for number, path in enumerate(order)),
            ]
        )
        runs = [await self._sandbox.run(self.image, files, building, task.timeout)]
        subject = "" if task.unit.language is Language.LEAN else task.unit.name
        evidence = _compilation(runs[0], f"{module}.lean", subject)
        scripts = [building]
        inputs = {f"{_MODULE}.lean": text} if task.specification else {}
        if not runs[0].status:
            given, checking = _check(runs[0].files, len(order), library)
            runs.append(await self._sandbox.run(self.image, given, checking, task.timeout))
            evidence = _interpret(runs[1], evidence, text, subject)
            scripts.append(checking)
            inputs[_CHECKER] = given[_CHECKER]
        mathlib = _MATHLIB.search((self.directory / "Dockerfile").read_text(encoding="utf-8"))
        tools = {"mathlib": mathlib[1]} if mathlib else {}
        return evidence.model_copy(
            update={
                "tools": {**_version(runs[-1]), **tools},
                "command": "\n\n".join(scripts),
                "inputs": inputs,
                "seconds": sum(run.seconds for run in runs),
            }
        )


def _compile(number: int, path: str) -> str:
    """Writes the commands for one module. Its path comes from its name and starts with no dash.
    The compiled module leaves the container as text, under a name that its number decides."""
    built = PurePosixPath("build", path).with_suffix(".olean")
    folder, library, source = (shlex.quote(str(p)) for p in (built.parent, built, path))
    return (
        f"mkdir -p /tmp/{folder} && lean -o /tmp/{library} {source} || exit 1\n"
        f"for part in {shlex.join(_PARTS)}; do [ ! -e /tmp/{library}$part ] || "
        f"base64 --wrap=0 /tmp/{library}$part > /tmp/out/olean.{number}$part || exit 1; done"
    )


def _check(
    written: Mapping[str, str], count: int, library: list[str]
) -> tuple[dict[str, str], str]:
    """Prepares the second run from the modules that the first one compiled."""
    given: dict[str, str] = {}
    modules: list[list[str]] = []
    script = ["# In a second container with these modules and the checker alone:"]
    script.append("lean --version > /tmp/out/version")
    for number in range(count):
        parts = [part for part in _PARTS if f"olean.{number}{part}" in written]
        modules.append([f"{number}.olean{part}" for part in parts])
        for part, decoded in zip(parts, modules[-1], strict=True):
            given[f"olean.{number}{part}"] = written[f"olean.{number}{part}"]
            script.append(f"base64 --decode olean.{number}{part} > {decoded} || exit 1")
    imports = "\n".join(f"import {name}" for name in library)
    given[_CHECKER] = _CHECK.format(imports=imports, modules=json.dumps(modules))
    script.append(f"lean {_CHECKER} > /tmp/out/theorems")
    return given, "\n".join(script)


def _version(execution: Execution) -> dict[str, str]:
    version = _VERSION.search(execution.files.get("version", ""))
    return {"lean": version[1]} if version else {}


def _imports(text: str) -> Iterator[str]:
    """Yields what a file imports. A comment may hold another comment."""
    position = depth = 0
    while match := (_COMMENT if depth else _HEADER).match(text, position):
        position = match.end()
        if depth or match[0] == "/-":
            depth += 1 if match[0].endswith("/-") else -1
        elif match[1]:
            yield match[1]


def _modules(
    module: str, text: str, sources: Mapping[str, str]
) -> tuple[dict[str, str], list[str], list[str]]:
    """Lays out a module with the project modules it imports, in the order they must compile, and
    names the modules of the library that they import."""
    files: dict[str, str] = {}
    order: list[str] = []
    library: dict[str, None] = {}

    def place(name: str, content: str) -> None:
        path = f"{name.replace('.', '/')}.lean"
        files[path] = content
        for imported in _imports(content):
            suffix = f"{imported.replace('.', '/')}.lean"
            found = next((p for p in sources if f"/{p}".endswith(f"/{suffix}")), None)
            if found is None:
                library[imported] = None
            elif suffix not in files:
                place(imported, sources[found])
        order.append(path)

    place(module, text)
    return files, order, list(library)


def _compilation(execution: Execution, path: str, subject: str) -> Evidence:
    """Describes a file that Lean has not accepted. A compilation can show nothing else."""
    output = execution.stdout + execution.stderr
    diagnostics = [
        Check(description=match[4], status="unknown", location=_location(match, path))
        for match in _DIAGNOSTIC.finditer(output)
        if match[3] == "error"
    ]
    reason = "Lean did not accept the proof. This does not refute the statement."
    return Evidence(
        verdict=Verdict.INCONCLUSIVE,
        reason="Lean reached the time limit." if execution.timed_out else reason,
        checks=diagnostics,
        limitations=[
            f"The theorems are about the Lean definitions. That these definitions match `{subject}`"
            " was not verified."
        ]
        if subject
        else [],
        log=output[:8000],
    )


def _interpret(execution: Execution, common: Evidence, text: str, subject: str) -> Evidence:
    listed = execution.files.get("theorems", "")
    if execution.timed_out:
        return common.model_copy(update={"reason": "Lean reached the time limit."})
    if execution.status:
        reason = "Lean compiled the file but its kernel did not accept the result."
        log = (listed + execution.stderr)[:8000]
        return common.model_copy(update={"reason": reason, "log": log})
    stated = {_spelt(name) for name in _STATED.findall(text)}
    theorems = [
        theorem
        for theorem in map(_Theorem.model_validate_json, listed.splitlines())
        if any(f".{_spelt(theorem.name)}".endswith(f".{name}") for name in stated)
    ]
    if not theorems:
        reason = "The file states no theorem."
        return common.model_copy(update={"verdict": Verdict.ERROR, "reason": reason})
    unproved = [
        {_claim(axiom) for axiom in set(theorem.axioms) - _STANDARD_AXIOMS} for theorem in theorems
    ]
    checks = [
        Check(
            description=f"{theorem.name} : {' '.join(theorem.type.split())}",
            status="unknown" if claims else "passed",
        )
        for theorem, claims in zip(theorems, unproved, strict=True)
    ]
    common = common.model_copy(
        update={"checks": checks, "assumptions": list(_assumptions(theorems, subject))},
    )
    names = [theorem.name for theorem, claims in zip(theorems, unproved, strict=True) if claims]
    if names:
        used = ", ".join(sorted(set().union(*unproved)))
        reason = f"The proof of {', '.join(names)} relies on something unproved: {used}."
        return common.model_copy(update={"reason": reason})
    reason = f"Lean accepted the proof of {plural(len(theorems), 'theorem')}."
    return common.model_copy(update={"verdict": Verdict.PROVEN, "reason": reason})


def _spelt(name: str) -> str:
    """Spells a name one way, whether the file wrote it or Lean did."""
    return name.replace("«", "").replace("»", "").removeprefix("_root_.").rstrip(".")


def _claim(axiom: str) -> str:
    """Names an axiom the way its user wrote it. `native_decide` adds one for every use."""
    if axiom == "sorryAx":
        return "sorry"
    return "native_decide" if "._native.native_decide." in f".{axiom}" else axiom


def _assumptions(theorems: list[_Theorem], subject: str) -> Iterator[Assumption]:
    if subject:
        condition = f"The Lean definitions match `{subject}`"
        yield Assumption(kind="model", condition=condition, reason="Not verified")
    used = {axiom for theorem in theorems for axiom in theorem.axioms}
    if standard := sorted(used & _STANDARD_AXIOMS):
        condition = f"The standard axioms {', '.join(standard)}"
        yield Assumption(kind="model", condition=condition, reason="Part of Lean's logic")


def _location(match: re.Match[str], path: str) -> Location:
    name = SPECIFICATION if match[1] == path and path.startswith(_MODULE) else match[1]
    return Location(path=name, line=int(match[2]))
