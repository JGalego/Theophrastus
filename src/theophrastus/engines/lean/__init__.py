"""Lean 4 with Mathlib, for mathematics the other engines cannot express."""

import re
from collections.abc import Iterator, Mapping

from theophrastus.domain import Assumption, Check, Evidence, Language, Location, Verdict
from theophrastus.engines.base import Engine, SpecificationError, Task, plural
from theophrastus.engines.c_family import SPECIFICATION
from theophrastus.sandbox import Execution

_MODULE = "TheophrastusSpecification"
_CHECKER = "TheophrastusChecker.lean"
_STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_COMPILER_AXIOMS = {"Lean.ofReduceBool", "Lean.trustCompiler"}
_IMPORT = re.compile(r"^\s*(?:public\s+)?import\s+(?:all\s+)?([\w.]+)", re.MULTILINE)
_METAPROGRAM = re.compile(
    r"^\s*(?:run_cmd|run_elab|run_meta|elab|elab_rules|macro|macro_rules|syntax|initialize|"
    r"builtin_initialize|@\[(?:implemented_by|extern|csimp)|set_option\s+debug|#eval)\b",
    re.MULTILINE,
)
_DIAGNOSTIC = re.compile(r"^(.+?):(\d+):\d+: (error|warning)(?:\([\w.]+\))?: (.+)$", re.MULTILINE)
_THEOREM = re.compile(r"^theorem\|(.+?)\|\[(.*?)\]\|(.+)$", re.MULTILINE)
_CHECK = """import Lean
import {module}
open Lean Elab Command in
run_cmd do
  let env ← getEnv
  let some index := env.getModuleIdx? `{module} | throwError "The module is missing."
  for name in env.header.moduleData[index]!.constNames do
    if let some (.thmInfo info) := env.find? name then
      unless name.isInternalDetail do
        let axioms ← liftCoreM (collectAxioms name)
        let type ← liftTermElabM (Meta.ppExpr info.type)
        IO.println s!"theorem|{{name}}|{{axioms.toList}}|{{type.pretty.replace "\\n" " "}}"
"""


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
        if task.specification and (match := _METAPROGRAM.search(task.specification)):
            raise SpecificationError(f"A specification must not use `{match[0].strip()}`.")
        text = task.specification or task.sources[task.target.path]
        module = _MODULE if task.specification else task.target.path.rsplit("/", 1)[-1][:-5]
        files, order = _modules(module, text, task.sources)
        compile_all = "\n".join(
            f"mkdir -p $(dirname /tmp/build/{path}) && lean -o /tmp/build/{path[:-5]}.olean {path}"
            " || exit 1"
            for path in order
        )
        script = (
            f"export LEAN_PATH=$LEAN_PATH:/tmp/build\n{compile_all}\n"
            f"lean {_CHECKER} > /tmp/out/theorems"
        )
        files[_CHECKER] = _CHECK.format(module=module)
        execution = await self._sandbox.run(self.image, files, script, task.timeout)
        subject = "" if task.unit.language is Language.LEAN else task.unit.name
        added = {f"{_MODULE}.lean": text} if task.specification else {}
        return _interpret(execution, f"{module}.lean", subject).model_copy(
            update={"command": script, "inputs": added, "seconds": execution.seconds}
        )


def _modules(
    module: str, text: str, sources: Mapping[str, str]
) -> tuple[dict[str, str], list[str]]:
    """Lays out a module with the project modules it imports, in the order they must compile."""
    files: dict[str, str] = {}
    order: list[str] = []

    def place(name: str, content: str) -> None:
        path = f"{name.replace('.', '/')}.lean"
        files[path] = content
        for imported in _IMPORT.findall(content):
            suffix = f"{imported.replace('.', '/')}.lean"
            found = next((p for p in sources if f"/{p}".endswith(f"/{suffix}")), None)
            if found is not None and suffix not in files:
                place(imported, sources[found])
        order.append(path)

    place(module, text)
    return files, order


def _interpret(execution: Execution, path: str, subject: str) -> Evidence:
    output = execution.stdout + execution.stderr
    diagnostics = [
        Check(description=match[4], status="unknown", location=_location(match, path))
        for match in _DIAGNOSTIC.finditer(output)
        if match[3] == "error"
    ]
    common = Evidence(
        verdict=Verdict.INCONCLUSIVE,
        reason="Lean did not accept the proof. This does not refute the statement.",
        checks=diagnostics,
        limitations=[
            f"The theorems are about the Lean definitions. That these definitions match `{subject}`"
            " was not verified."
        ]
        if subject
        else [],
        tools={"lean": "4.37.1", "mathlib": "4.37.1"},
        log=output[:8000],
    )
    if execution.timed_out:
        return common.model_copy(update={"reason": "Lean reached the time limit."})
    if execution.status:
        return common
    theorems = _THEOREM.findall(execution.files.get("theorems", ""))
    if not theorems:
        reason = "The file states no theorem."
        return common.model_copy(update={"verdict": Verdict.ERROR, "reason": reason})
    trusted = _STANDARD_AXIOMS | _COMPILER_AXIOMS
    unproved = {name: sorted(_axioms(axioms) - trusted) for name, axioms, _ in theorems}
    checks = [
        Check(
            description=f"{name} : {statement}",
            status="unknown" if unproved[name] else "passed",
        )
        for name, _, statement in theorems
    ]
    common = common.model_copy(
        update={"checks": checks, "assumptions": list(_assumptions(theorems))},
    )
    if names := [name for name, axioms in unproved.items() if axioms]:
        used = sorted({axiom for name in names for axiom in unproved[name]})
        claims = ", ".join("sorry" if axiom == "sorryAx" else axiom for axiom in used)
        reason = f"The proof of {', '.join(names)} relies on something unproved: {claims}."
        return common.model_copy(update={"reason": reason})
    reason = f"Lean accepted the proof of {plural(len(theorems), 'theorem')}."
    return common.model_copy(update={"verdict": Verdict.PROVEN, "reason": reason})


def _axioms(listed: str) -> set[str]:
    return {axiom.strip() for axiom in listed.split(",")} - {""}


def _assumptions(theorems: list[tuple[str, str, str]]) -> Iterator[Assumption]:
    used = {axiom for _, axioms, _ in theorems for axiom in _axioms(axioms)}
    if standard := sorted(used & _STANDARD_AXIOMS):
        condition = f"The standard axioms {', '.join(standard)}"
        yield Assumption(kind="model", condition=condition, reason="Part of Lean's logic")
    if used & _COMPILER_AXIOMS:
        condition = "The Lean compiler evaluates `native_decide` correctly"
        yield Assumption(kind="model", condition=condition, reason="Used by a proof")


def _location(match: re.Match[str], path: str) -> Location:
    name = SPECIFICATION if match[1] == path and path.startswith(_MODULE) else match[1]
    return Location(path=name, line=int(match[2]))
