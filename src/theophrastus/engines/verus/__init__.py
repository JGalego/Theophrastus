"""Verus, a deductive verifier for Rust.

The specification repeats project functions with contracts attached as attributes. The adapter only
accepts it when removing those annotations gives back the original code token for token.
"""

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from tree_sitter import Node

from theophrastus.analysis import parse, qualified_name, text_of, walk
from theophrastus.domain import (
    Assumption,
    Check,
    Concern,
    Evidence,
    Language,
    Location,
    Verdict,
)
from theophrastus.engines.base import Engine, SpecificationError, Task, plural
from theophrastus.sandbox import Execution

_HEADER = "#![feature(proc_macro_hygiene)] "
_IMPORT = "\nuse vstd::prelude::*;\n"
_MARKER = b"#[verus_verify] "
_GHOST_BLOCKS = {"proof", "proof_decl"}
_DECORATIONS = {"attribute_item", "line_comment", "block_comment"}
_UNPROVED_CLAIMS = {"admit", "assume", "axiom"}
_FORBIDDEN = _UNPROVED_CLAIMS | {
    "assume_specification",
    "external",
    "external_body",
    "uninterp",
    "verifier",
}
_CLAUSES = "requires|ensures|returns|invariant|invariant_except_break|decreases|no_unwind"
_REQUIRES = re.compile(rf"\brequires\b(.*?)(?=\b(?:{_CLAUSES})\b|$)", re.DOTALL)
_ERROR = re.compile(r"^error(?:\[\w+\])?: (.+)\n\s*--> (.+?):(\d+):\d+", re.MULTILINE)
_REPORT = re.compile(r"^(?:error|note).*(?:\n(?!error|note|warning).*)*", re.MULTILINE)
_TRUSTED = Assumption(
    kind="model",
    condition="The Verus specifications of the Rust standard library are correct",
    reason="Trusted by the engine",
)

type Json = dict[str, Any]


@dataclass(frozen=True)
class _Function:
    """A function together with the attributes and comments above it."""

    node: Node
    start: int
    attributes: str

    @property
    def end(self) -> int:
        return self.node.end_byte


class Verus(Engine):
    name = "verus"
    title = "Verus"
    languages = frozenset({Language.RUST})
    strengths = (
        "Rust functions over integers and slices. Proves contracts, absence of overflow and "
        "termination for inputs of any size, but needs loop invariants and finds no "
        "counterexamples."
    )
    homepage = "https://github.com/verus-lang/verus"
    licence = "MIT"

    async def _verify(self, task: Task) -> Evidence:
        merged = _merge(task) if task.specification else task.sources[task.unit.path]
        assumptions = [*_preconditions(merged, task), *_trusted_code(merged), _TRUSTED]
        root = _crate_root(task.unit.path, task.sources)
        files = {**task.sources, task.unit.path: merged}
        if task.specification:
            files[task.unit.path] += _IMPORT
            files[root] = _HEADER + files[root]
        edition = _edition(root, task.sources)
        script = (
            f"verus --crate-type=lib --edition={edition} {root}"
            " --output-json --expand-errors --multiple-errors 5"
        )
        execution = await self._sandbox.run(self.image, files, script, task.timeout)
        added = {task.unit.path: files[task.unit.path]} if task.specification else {}
        evidence = _interpret(execution, assumptions, task).model_copy(
            update={"command": script, "inputs": added, "seconds": execution.seconds}
        )
        if evidence.verdict is not Verdict.PROVEN:
            return evidence
        if claims := sorted(_words(merged) & _UNPROVED_CLAIMS):
            reason = f"The proof relies on something unproved: {', '.join(claims)}."
            return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
        # A contradiction in the preconditions would let the engine prove anything, even this.
        canary = {**files, task.unit.path: _with_canary(files[task.unit.path], task)}
        execution = await self._sandbox.run(self.image, canary, script, task.timeout)
        results = _results(execution)
        if results.get("errors"):
            return evidence
        reason = (
            "The proof is vacuous. No input satisfies the preconditions."
            if results.get("success")
            else "The proof may be vacuous. Verus could not examine the preconditions."
        )
        return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})


def _merge(task: Task) -> str:
    """Replaces functions of the target file by their annotated versions."""
    original = task.sources[task.unit.path].encode()
    source = _functions(original.decode())
    specified = _functions(task.specification)
    if task.unit.name not in specified:
        raise SpecificationError(f"Repeat `{task.unit.name}` with a `#[verus_spec]` attribute.")
    attributes = specified[task.unit.name].attributes
    if "verus_spec" not in attributes:
        raise SpecificationError(f"`{task.unit.name}` has no `#[verus_spec]` attribute.")
    if task.concern in (Concern.CORRECTNESS, Concern.LOGIC) and "ensures" not in attributes:
        raise SpecificationError("A correctness property needs an `ensures` clause.")
    ghosts = list(_ghosts(task.specification))
    if used := sorted(_words(task.specification) & _FORBIDDEN):
        raise SpecificationError(f"A specification must not use {', '.join(used)}.")
    text = task.specification.encode()
    replacements = [(at, at, _MARKER) for at in _unmarked(original.decode(), specified)]
    for name, function in specified.items():
        if name not in source:
            raise SpecificationError(f"{task.unit.path} does not define `{name}`.")
        if list(_tokens(function.node)) != list(_tokens(source[name].node)):
            raise SpecificationError(f"The code of `{name}` differs from the source.")
        place = source[name]
        replacements.append((place.start, place.end, text[function.start : function.end]))
    for start, end, replacement in sorted(replacements, reverse=True):
        original = original[:start] + replacement + original[end:]
    return "\n".join([original.decode(), *ghosts])


def _unmarked(text: str, specified: Mapping[str, _Function]) -> Iterator[int]:
    """Returns where the types and `impl` blocks begin that the annotated functions rely on."""
    owners = {name.split("::")[-2] for name in specified if "::" in name}
    used = {
        text_of(node)
        for function in specified.values()
        for node in walk(function.node)
        if node.type == "type_identifier"
    }
    for node in walk(parse(text, Language.RUST)):
        name = text_of(node.child_by_field_name("name"))
        if node.type in ("struct_item", "enum_item") and name in owners | used:
            yield node.start_byte
        elif node.type == "impl_item":
            subject = text_of(node.child_by_field_name("type")).split("<")[0]
            if subject in owners and node.child_by_field_name("trait") is None:
                yield node.start_byte


def _functions(text: str) -> dict[str, _Function]:
    found = {}
    for node in walk(parse(text, Language.RUST)):
        if node.type != "function_item":
            continue
        attributes, start, sibling = "", node.start_byte, node.prev_named_sibling
        while sibling is not None and sibling.type in _DECORATIONS:
            attributes, start = text_of(sibling) + attributes, sibling.start_byte
            sibling = sibling.prev_named_sibling
        name = qualified_name(node, text_of(node.child_by_field_name("name")))
        found[name] = _Function(node, start, attributes)
    return found


def _ghosts(specification: str) -> Iterator[str]:
    """Returns the `verus!` blocks, which may only define specification and proof functions."""
    for node in parse(specification, Language.RUST).named_children:
        item = node.named_child(0) if node.type == "expression_statement" else node
        if item is None or item.type in _DECORATIONS | {"function_item", "impl_item"}:
            continue
        body = re.fullmatch(r"verus!\s*[{(](.*)[})];?", text_of(item), re.DOTALL)
        if body is None:
            raise SpecificationError(f"Unexpected item: {text_of(item)[:80]}")
        kinds = re.findall(r"(\w+(?:\([^)]*\))?)\s+fn\s+\w+", body[1])
        count = len(re.findall(r"\bfn\s+\w+", body[1]))
        if count != len(kinds) or any(
            kind.split("(")[0] not in ("spec", "proof") for kind in kinds
        ):
            raise SpecificationError("`verus!` may only define `spec` and `proof` functions.")
        yield text_of(item)


def _tokens(node: Node) -> Iterator[str]:
    """Yields the tokens of executable code, skipping comments and annotations."""
    if node.type in _DECORATIONS or _is_ghost(node):
        return
    if node.child_count == 0:
        yield text_of(node)
    for child in node.children:
        yield from _tokens(child)


def _is_ghost(node: Node) -> bool:
    if node.type == "expression_statement" and node.named_child(0) is not None:
        node = node.named_children[0]
    if node.type != "macro_invocation":
        return False
    return text_of(node.child_by_field_name("macro")) in _GHOST_BLOCKS


def _words(text: str) -> set[str]:
    nodes = walk(parse(text, Language.RUST))
    return {text_of(node) for node in nodes if node.type == "identifier"}


def _preconditions(text: str, task: Task) -> Iterator[Assumption]:
    function = _functions(text).get(task.unit.name)
    clauses = _REQUIRES.findall(function.attributes.rstrip(")]")) if function else []
    for clause in clauses:
        for condition in _split(clause):
            yield Assumption(kind="precondition", condition=condition, reason="requires clause")


def _split(clause: str) -> Iterator[str]:
    """Splits a clause at its top-level commas, which excludes those in quantifier bindings."""
    depth, binding, current = 0, False, ""
    for character in clause:
        if character == "|" and not current.endswith("|"):
            binding = not binding and bool(re.search(r"\b(?:forall|exists|choose)\s*$", current))
        depth += (character in "([{") - (character in ")]}")
        if character == "," and depth == 0 and not binding:
            yield " ".join(current.split())
            current = ""
        else:
            current += character
    if current.strip():
        yield " ".join(current.split())


def _trusted_code(text: str) -> Iterator[Assumption]:
    if _words(text) & {"assume_specification", "external_body"}:
        condition = "Functions marked as external in the sources meet their contracts"
        yield Assumption(kind="stub", condition=condition, reason="Not proved by the engine")


def _with_canary(text: str, task: Task) -> str:
    body = _functions(text)[task.unit.name].node.child_by_field_name("body")
    if body is None:
        raise SpecificationError(f"`{task.unit.name}` has no body.")
    data = text.encode()
    position = body.start_byte + 1
    return (data[:position] + b" proof! { assert(false); } " + data[position:]).decode()


def _crate_root(path: str, sources: Mapping[str, str]) -> str:
    for folder in PurePosixPath(path).parents:
        for name in ("lib.rs", "main.rs"):
            if str(folder / name) in sources:
                return str(folder / name)
    return path


def _edition(root: str, sources: Mapping[str, str]) -> str:
    for folder in PurePosixPath(root).parents:
        manifest = sources.get(str(folder / "Cargo.toml"), "")
        if match := re.search(r'^edition\s*=\s*"(\d+)"', manifest, re.MULTILINE):
            return match[1]
    return "2021"


def _results(execution: Execution) -> Json:
    try:
        results: Json = json.loads(execution.stdout).get("verification-results", {})
    except json.JSONDecodeError:
        return {}  # The tool stopped before it wrote its report.
    return results


def _interpret(execution: Execution, assumptions: list[Assumption], task: Task) -> Evidence:
    results = _results(execution)
    errors = [
        Check(description=match[1], status="unknown", location=_location(match))
        for match in _ERROR.finditer(execution.stderr)
    ]
    common = Evidence(
        verdict=Verdict.ERROR,
        reason="Verus could not analyse the program.",
        checks=errors,
        assumptions=assumptions,
        log="\n".join(_REPORT.findall(execution.stderr))[:8000],
    )
    if execution.timed_out:
        reason = "Verus reached the time limit."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if not results or results.get("encountered-vir-error"):
        return common
    report: Json = json.loads(execution.stdout)
    tools = {"verus": report["verus"]["version"], "rustc": report["verus"]["toolchain"].split()[0]}
    common = common.model_copy(update={"tools": tools})
    known = {unit.name for unit in task.code.units if unit.language is Language.RUST}
    details = {name.partition("::")[2] for name in report.get("func-details", {})}
    if results.get("errors"):
        failure = errors[0] if errors else None
        detail = f" {failure.description.capitalize()}." if failure else ""
        reason = f"Verus could not complete the proof.{detail} This does not refute the property."
        return common.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    verified = sorted(
        name for name in details if any(f"::{name}".endswith(f"::{k}") for k in known)
    )
    if not results["success"] or not any(
        f"::{n}".endswith(f"::{task.unit.name}") for n in verified
    ):
        return common
    checks = [
        Check(
            description=f"{name} meets its specification without overflow, panics or endless loops",
            status="passed",
        )
        for name in verified
    ]
    reason = f"Verus proved {plural(results['verified'], 'obligation')}."
    return common.model_copy(update={"verdict": Verdict.PROVEN, "reason": reason, "checks": checks})


def _location(match: re.Match[str]) -> Location:
    return Location(path=match[2], line=int(match[3]))
