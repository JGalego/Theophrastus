"""Lean 4 with Mathlib, for mathematics the other engines cannot express."""

import json
import re
import secrets
import shlex
from collections.abc import Iterator, Mapping
from pathlib import PurePosixPath
from typing import Any

from theophrastus.domain import Assumption, Check, Evidence, Language, Location, Verdict
from theophrastus.engines.base import Engine, SpecificationError, Task, plural
from theophrastus.engines.c_family import SPECIFICATION
from theophrastus.sandbox import Execution

_MODULE = "TheophrastusSpecification"
_CHECKER = "TheophrastusChecker.lean"
_STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_IMPORT = re.compile(r"^\s*(?:public\s+)?import\s+(?:all\s+)?([\w.]+)", re.MULTILINE)
# What lets a file run a program while Lean reads it, change what its text means or skip the
# kernel. A command can start anywhere, and where a comment ends depends on the notation in use,
# so the words count wherever they stand, also in a comment.
_COMMAND = re.compile(
    r"(?<![\w.])(?:run_cmd|run_elab|run_meta|run_tac|by_elab|elab|elab_rules|macro|macro_rules|"
    r"syntax|declare_syntax_cat|initialize|builtin_initialize|d?simproc(?:_decl)?|"
    r"debug\.\w+)\b|#eval\b"
)
_ATTRIBUTES = re.compile(r"@\[|\battribute\s*(?:\[|--|/-)")
_UNCERTAIN = re.compile(r"""["']|--|/-""")
_HANDLER = re.compile(
    r"(?<![\w.])(?:implemented_by|extern|csimp|(?:builtin_)?(?:init|tactic|term_elab|"
    r"command_elab|macro|delab|app_delab|app_unexpander|simproc|dsimproc)|norm_num|positivity)\b"
)
_DIAGNOSTIC = re.compile(r"^(.+?):(\d+):\d+: (error|warning)(?:\([\w.]+\))?: (.+)$", re.MULTILINE)
_VERSION = re.compile(r"version ([\w.+-]+)")
_MATHLIB = re.compile(r"mathlib4 ([0-9a-f]{40})")
# The checker is a program that loads the module as data. If it imported the module, an instance
# or a notation from there would change what the checker's own code means. Lean generates
# theorems of its own, such as `T.mk.injEq`. Only one that somebody wrote has a place in the file.
# Every row carries the marker of the run, which the file cannot know.
_CHECK = """import Lean
open Lean Meta in
unsafe def main : IO Unit := do
  enableInitializersExecution
  initSearchPath (← findSysroot)
  let env ← importModules #[{{ module := `{module} }}] {{}} (loadExts := true)
  let some index := env.getModuleIdx? `{module} | throw (IO.userError "The module is missing.")
  let report : MetaM Unit := do
    for name in env.header.moduleData[index]!.constNames do
      if let some (.thmInfo info) := env.find? name then
        if (← findDeclarationRanges? name).isSome then
          let axioms ← collectAxioms name
          let type ← ppExpr info.type
          IO.println (Json.mkObj [("run", "{marker}"),
            ("name", toJson (privateToUserName name).toString),
            ("axioms", toJson (axioms.toList.map toString)), ("type", toJson type.pretty)]).compress
  discard <| report.run'.toIO {{ fileName := "", fileMap := default }} {{ env }}
"""

type Json = dict[str, Any]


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
        files, order = _modules(module, text, task.sources)
        common = Evidence(verdict=Verdict.UNSUPPORTED, reason="")
        if not _NAME.fullmatch(module):
            reason = (
                f"Lean cannot import `{task.target.path}`. Rename the file so that its name is a "
                "word of letters, digits and underscores."
            )
            return common.model_copy(update={"reason": reason})
        for path in order:
            found = _forbidden(files[path])
            if found and task.specification and path == f"{_MODULE}.lean":
                raise SpecificationError(f"A specification must not use `{found}`.")
            if found:
                reason = (
                    f"`{path}` uses `{found}`, which can run a program or skip a check while Lean "
                    "reads the file. No proof is accepted from such a file."
                )
                return common.model_copy(update={"reason": reason})
        modules = [path[:-5].replace("/", ".") for path in order]
        script = "\n".join(
            [
                "export LEAN_PATH=$LEAN_PATH:/tmp/build",
                "lean --version > /tmp/out/version",
                *map(_compile, order),
                # The kernel checks every declaration again, however the file got it accepted.
                f"leanchecker {shlex.join(modules)} || exit 1",
                f"lean --run {_CHECKER} > /tmp/out/theorems",
            ]
        )
        marker = secrets.token_hex(16)
        files[_CHECKER] = _CHECK.format(module=module, marker=marker)
        execution = await self._sandbox.run(self.image, files, script, task.timeout)
        subject = "" if task.unit.language is Language.LEAN else task.unit.name
        added = {f"{_MODULE}.lean": text} if task.specification else {}
        mathlib = _MATHLIB.search((self.directory / "Dockerfile").read_text(encoding="utf-8"))
        tools = {"mathlib": mathlib[1]} if mathlib else {}
        return _interpret(execution, f"{module}.lean", subject, marker).model_copy(
            update={
                "tools": {**_version(execution), **tools},
                "command": script,
                "inputs": added,
                "seconds": execution.seconds,
            }
        )


def _compile(path: str) -> str:
    """Writes the command for one module. Its path comes from its name and starts with no dash."""
    built = PurePosixPath("build", path).with_suffix(".olean")
    folder, library, source = (shlex.quote(str(p)) for p in (built.parent, built, path))
    return f"mkdir -p /tmp/{folder} && lean -o /tmp/{library} {source} || exit 1"


def _version(execution: Execution) -> dict[str, str]:
    version = _VERSION.search(execution.files.get("version", ""))
    return {"lean": version[1]} if version else {}


def _forbidden(text: str) -> str | None:
    """Names what a file uses that it must not, or nothing. `«init»` is another way to write
    `init`."""
    text = text.replace("«", "").replace("»", "")
    if command := _COMMAND.search(text):
        return command[0]
    handlers = (_HANDLER.search(attributes) for attributes in _attributes(text))
    return next((f"@[{handler[0]}]" for handler in handlers if handler), None)


def _attributes(text: str) -> Iterator[str]:
    """Yields the lists of attributes. A comment or a literal in one can hide where it ends, so
    such a list is taken to reach the end of the file."""
    for match in _ATTRIBUTES.finditer(text):
        depth, position = 1, match.end()
        while depth and position < len(text):
            depth += (text[position] == "[") - (text[position] == "]")
            position += 1
        listed = text[match.end() : position]
        certain = match[0].endswith("[") and not depth and not _UNCERTAIN.search(listed)
        yield listed if certain else text[match.end() :]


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


def _interpret(execution: Execution, path: str, subject: str, marker: str) -> Evidence:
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
        log=output[:8000],
    )
    if execution.timed_out:
        return common.model_copy(update={"reason": "Lean reached the time limit."})
    if execution.status:
        return common
    theorems = [_theorem(row, marker) for row in execution.files.get("theorems", "").splitlines()]
    if not theorems:
        reason = "The file states no theorem."
        return common.model_copy(update={"verdict": Verdict.ERROR, "reason": reason})
    unproved = [
        {_claim(axiom) for axiom in set(theorem["axioms"]) - _STANDARD_AXIOMS}
        for theorem in theorems
    ]
    checks = [
        Check(
            description=f"{theorem['name']} : {' '.join(theorem['type'].split())}",
            status="unknown" if claims else "passed",
        )
        for theorem, claims in zip(theorems, unproved, strict=True)
    ]
    common = common.model_copy(
        update={"checks": checks, "assumptions": list(_assumptions(theorems, subject))},
    )
    names = [theorem["name"] for theorem, claims in zip(theorems, unproved, strict=True) if claims]
    if names:
        used = ", ".join(sorted(set().union(*unproved)))
        reason = f"The proof of {', '.join(names)} relies on something unproved: {used}."
        return common.model_copy(update={"reason": reason})
    reason = f"Lean accepted the proof of {plural(len(theorems), 'theorem')}."
    return common.model_copy(update={"verdict": Verdict.PROVEN, "reason": reason})


def _theorem(row: str, marker: str) -> Json:
    """Reads one line of the checker. Any other line means that something else wrote to its
    output, and then none of it can be believed."""
    theorem = json.loads(row)
    if not isinstance(theorem, dict) or theorem.get("run") != marker:
        raise ValueError("A line of the report does not come from the checker.")
    return theorem


def _claim(axiom: str) -> str:
    """Names an axiom the way its user wrote it. `native_decide` adds one for every use."""
    if axiom == "sorryAx":
        return "sorry"
    return "native_decide" if "._native.native_decide." in f".{axiom}" else axiom


def _assumptions(theorems: list[Json], subject: str) -> Iterator[Assumption]:
    if subject:
        condition = f"The Lean definitions match `{subject}`"
        yield Assumption(kind="model", condition=condition, reason="Not verified")
    used = {axiom for theorem in theorems for axiom in theorem["axioms"]}
    if standard := sorted(used & _STANDARD_AXIOMS):
        condition = f"The standard axioms {', '.join(standard)}"
        yield Assumption(kind="model", condition=condition, reason="Part of Lean's logic")


def _location(match: re.Match[str], path: str) -> Location:
    name = SPECIFICATION if match[1] == path and path.startswith(_MODULE) else match[1]
    return Location(path=name, line=int(match[2]))
