"""Verus, a deductive verifier for Rust.

The specification repeats project functions with contracts attached as attributes. The adapter only
accepts it when removing those annotations gives back the original code token for token.
"""

import json
import re
import shlex
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import pairwise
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
_COMMENTS = {"line_comment", "block_comment"}
_DECORATIONS = _COMMENTS | {"attribute_item"}
_UNPROVED_CLAIMS = {"admit", "assume", "assume_", "axiom"}
_FORBIDDEN = _UNPROVED_CLAIMS | {
    "assume_specification",
    "external",
    "external_body",
    "uninterp",
    "verifier",
}
_AFTER_ENSURES = {"returns", "decreases", "opens_invariants", "no_unwind"}
_CLAUSES = _AFTER_ENSURES | {"requires", "recommends", "ensures"}
_CHEATING = " not allowed with `--no-cheating`"
_EXTERNAL = "`external_body`"
_UNREACHED = "postcondition not satisfied"
_FINISHED = "error: aborting due to"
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
    above: list[Node]

    @property
    def start(self) -> int:
        return self.above[0].start_byte if self.above else self.node.start_byte

    @property
    def end(self) -> int:
        return self.node.end_byte

    @property
    def contract(self) -> Node | None:
        return next((node for node in self.above if _is_annotation(node)), None)

    @property
    def clauses(self) -> list[Node]:
        """The words that start a clause of the contract. After a dot, such a word is a name."""
        words = self.contract.named_children[0].children[-1].children if self.contract else []
        return [
            word
            for before, word in pairwise(words)
            if word.type == "identifier"
            and text_of(word) in _CLAUSES
            and before.type not in (".", "::")
        ]

    @property
    def tokens(self) -> list[str]:
        return [token for node in [*self.above, self.node] for token in _tokens(node)]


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
        assumptions = [*_preconditions(merged, task), _TRUSTED]
        root = _crate_root(task.unit.path, task.sources)
        files = {**task.sources, task.unit.path: merged}
        if task.specification:
            files[task.unit.path] += _IMPORT
            files[root] = _HEADER + files[root]
        edition = _edition(root, task.sources)
        script = (
            f"verus --crate-type=lib --edition={edition} {_quoted(root)}"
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
        text, line = _with_canary(files[task.unit.path], task)
        canary = {**files, task.unit.path: text}
        strict = f"{script} --no-cheating"
        execution = await self._sandbox.run(self.image, canary, strict, task.timeout)
        return _confirm(evidence, execution, Location(path=task.unit.path, line=line))


def _merge(task: Task) -> str:
    """Replaces functions of the target file by their annotated versions."""
    original = task.sources[task.unit.path].encode()
    source = _functions(original.decode())
    specified = _functions(task.specification)
    if task.unit.name not in specified:
        raise SpecificationError(f"Repeat `{task.unit.name}` with a `#[verus_spec]` attribute.")
    target = specified[task.unit.name]
    if target.contract is None:
        raise SpecificationError(f"`{task.unit.name}` has no `#[verus_spec]` attribute.")
    promised = any(text_of(word) == "ensures" for word in target.clauses)
    if task.concern in (Concern.CORRECTNESS, Concern.LOGIC) and not promised:
        raise SpecificationError("A correctness property needs an `ensures` clause.")
    ghosts = list(_ghosts(task.specification))
    if used := sorted(_words(task.specification) & _FORBIDDEN):
        raise SpecificationError(f"A specification must not use {', '.join(used)}.")
    text = task.specification.encode()
    replacements = [(at, at, _MARKER) for at in _unmarked(original.decode(), specified)]
    for name, function in specified.items():
        if name not in source:
            raise SpecificationError(f"{task.unit.path} does not define `{name}`.")
        if function.tokens != source[name].tokens:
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
        above: list[Node] = []
        sibling = node.prev_named_sibling
        while sibling is not None and sibling.type in _DECORATIONS:
            above.insert(0, sibling)
            sibling = sibling.prev_named_sibling
        name = qualified_name(node, text_of(node.child_by_field_name("name")))
        found[name] = _Function(node, above)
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
    """Yields the tokens of executable code, skipping comments and the annotations of Verus.

    Any other attribute is code, because one such as `#[cfg(any())]` removes what follows it.
    """
    if node.type in _COMMENTS or _is_annotation(node) or _is_ghost(node):
        return
    if node.child_count == 0:
        yield text_of(node)
    for child in node.children:
        yield from _tokens(child)


def _is_annotation(node: Node) -> bool:
    attribute = node.named_child(0) if node.type == "attribute_item" else None
    return attribute is not None and text_of(attribute.named_child(0)) == "verus_spec"


def _is_ghost(node: Node) -> bool:
    if node.type == "expression_statement" and node.named_child(0) is not None:
        node = node.named_children[0]
    if node.type != "macro_invocation":
        return False
    return text_of(node.child_by_field_name("macro")) in _GHOST_BLOCKS


def _words(text: str) -> set[str]:
    """Returns the names in use. `r#admit` is another spelling of `admit`."""
    nodes = walk(parse(text, Language.RUST))
    return {text_of(node).removeprefix("r#") for node in nodes if node.type == "identifier"}


def _preconditions(text: str, task: Task) -> Iterator[Assumption]:
    function = _functions(text).get(task.unit.name)
    clauses = function.clauses if function else []
    data = text.encode()
    for number, word in enumerate(clauses):
        if text_of(word) != "requires" or word.parent is None:
            continue
        following = clauses[number + 1 :]
        end = following[0].start_byte if following else word.parent.end_byte - 1
        for condition in _split(data[word.end_byte : end].decode()):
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


def _with_canary(text: str, task: Task) -> tuple[str, int]:
    """Makes the target promise `false`, which Verus can only prove if no call ever returns.

    That is the case when the preconditions contradict each other, and also when something in the
    body does, which a canary at the start of the body would not notice. Returns the text and the
    line of the promise.
    """
    function = _functions(text)[task.unit.name]
    if function.contract is None:
        raise SpecificationError(f"`{task.unit.name}` has no `#[verus_spec]` attribute.")
    attribute = function.contract.named_children[0]
    clauses = function.clauses
    promised = next((word for word in clauses if text_of(word) == "ensures"), None)
    later = next((word for word in clauses if text_of(word) in _AFTER_ENSURES), None)
    if promised is not None:
        position, canary = promised.end_byte, b" false,"
    elif attribute.named_child_count == 1:
        position, canary = attribute.end_byte, b"(ensures false)"
    else:
        position = later.start_byte if later is not None else attribute.end_byte - 1
        canary = b" ensures false "
    data = text.encode()
    return (data[:position] + canary + data[position:]).decode(), data.count(b"\n", 0, position) + 1


def _confirm(evidence: Evidence, execution: Execution, canary: Location) -> Evidence:
    """Decides whether a proof stands, from a run with the canary in which Verus refuses whatever
    is taken on trust. Names cannot tell, because `assume` can be imported under another one."""
    problems = [(match[1], _location(match)) for match in _ERROR.finditer(execution.stderr)]
    trusted = [
        (text.removesuffix(_CHEATING), place) for text, place in problems if _CHEATING in text
    ]
    if unproved := [(text, place) for text, place in trusted if not text.startswith(_EXTERNAL)]:
        text, place = unproved[0]
        reason = f"The proof relies on something unproved: {text} at {place.path}:{place.line}."
        return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})
    if (_UNREACHED, canary) in problems:
        condition = "Functions marked as external in the sources meet their contracts"
        stub = Assumption(kind="stub", condition=condition, reason="Not proved by the engine")
        assumptions = [*evidence.assumptions, *([stub] if trusted else [])]
        return evidence.model_copy(update={"assumptions": assumptions})
    # Verus checks every function even after it has named what is taken on trust.
    complete = _FINISHED in execution.stderr and len(trusted) == len(problems)
    reason = (
        "The proof is vacuous. No call satisfies the preconditions and returns."
        if complete or _results(execution).get("success")
        else "The proof may be vacuous. Verus could not examine the preconditions."
    )
    return evidence.model_copy(update={"verdict": Verdict.INCONCLUSIVE, "reason": reason})


def _quoted(path: str) -> str:
    """Quotes a path for the shell. A leading dash would otherwise read as an option."""
    return shlex.quote(f"./{path}" if path.startswith("-") else path)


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
    return Location(path=str(PurePosixPath(match[2])), line=int(match[3]))
