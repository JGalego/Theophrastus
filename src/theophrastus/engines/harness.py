"""Audits a proof harness before an engine sees it.

A harness decides what a verdict means, so every restriction it places on inputs must reach the
report. The audit finds them in the syntax tree and does not rely on what the author declared. When
in doubt it reports a bound, which can weaken a verdict but never inflate one.
"""

import re
from collections.abc import Iterator
from itertools import combinations
from typing import Literal

from tree_sitter import Node

from theophrastus.analysis import CodeMap, Unit, parse, text_of, walk
from theophrastus.domain import Assumption, Concern, Language
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.signature import signature_of

ENTRY = "harness"
_FUNCTIONS = {"function_definition", "function_item"}
_LABELS: dict[str, Literal["precondition", "bound"]] = {
    "REQUIRE": "precondition",
    "BOUND": "bound",
}
_RAW_ASSUMPTIONS = {
    "__CPROVER_assume",
    "__ESBMC_assume",
    "__VERIFIER_assume",
    "kani::assume",
    "kani::any_where",
}
_BRANCHES = {"if_statement", "switch_statement", "conditional_expression", "if_expression"}
_BRANCHES |= {"match_expression"}
_LOOPS = {"for_statement", "while_statement", "do_statement", "for_range_loop"}
_LOOPS |= {"for_expression", "while_expression", "loop_expression"}
_MUTATIONS = {
    "assignment_expression",
    "compound_assignment_expr",
    "pointer_expression",
    "reference_expression",
    "update_expression",
}
_RETURNS = {"return_statement", "return_expression"}
_NAMES = {"identifier", "field_identifier", "type_identifier"}
_VARIABLE_PARTS = _NAMES | {"call_expression", "macro_invocation"}
_NORMALISATION = (
    (re.compile(r"\brequire!\s*\("), "REQUIRE("),
    (re.compile(r"\bbound!\s*\("), "BOUND("),
    (re.compile(r"\bcheck!\s*\("), "CHECK("),
    (re.compile(r"\bINPUT\(([^(),]+),\s*(\w+)\)"), r"\1 \2"),
    (re.compile(r"\bINPUT_ARRAY\(([^(),]+),\s*(\w+),\s*([^()]+)\)"), r"\1 \2[\3]"),
)
"""Rewrites the vocabulary of every harness language into forms the C and Rust grammars parse."""


def audit(task: Task) -> list[Assumption]:
    """Returns everything the harness assumes, or rejects it."""
    unit, language = task.unit, task.unit.language
    existing = not task.specification
    text = unit.text if existing else task.specification
    for pattern, replacement in _NORMALISATION:
        text = pattern.sub(replacement, text)
    root = parse(text, language)
    if existing:
        return [*_labelled(root), *_fixed_sizes(root, "")]
    _reject_redefinitions(root, task.code, language)
    entry = _entry(root)
    calls = _target_calls(root, unit)
    if task.concern in (Concern.CORRECTNESS, Concern.LOGIC) and "CHECK" not in _call_names(root):
        raise SpecificationError("A correctness property needs at least one check.")
    return [
        *_labelled(root),
        *_fixed_sizes(root, unit.signature),
        *_restricted_calls(entry, calls),
        *_fixed_arguments(entry, calls),
        *_preparation(entry, calls, unit, task.code),
        *_separate_objects(calls, unit),
        *_stubs(root, task.code, language),
    ]


def _entry(root: Node) -> Node:
    entry = next((node for node in _functions(root) if _function_name(node) == ENTRY), None)
    if entry is None:
        raise SpecificationError(f"Define a function named `{ENTRY}`.")
    return entry


def _reject_redefinitions(root: Node, code: CodeMap, language: Language) -> None:
    defined = {unit.name for unit in code.units if unit.language is language}
    clash = defined.intersection(map(_function_name, _functions(root)))
    if clash:
        raise SpecificationError(f"Do not redefine project code: {', '.join(sorted(clash))}.")


def _target_calls(root: Node, unit: Unit) -> list[Node]:
    name = unit.name.rsplit("::", 1)[-1]
    if name.isidentifier() and not any(
        node.type in _NAMES and text_of(node) == name for node in walk(root)
    ):
        raise SpecificationError(
            f"The harness never uses `{unit.name}`. Call it, do not copy its code."
        )
    return [node for node in _calls(root) if _callee(node) == name]


def _labelled(root: Node) -> Iterator[Assumption]:
    for call in _calls(root):
        name = text_of(call.child_by_field_name("function"))
        values = _arguments(call)
        if name in _LABELS and values:
            reason = text_of(values[-1]).strip('"') if len(values) > 1 else ""
            yield Assumption(kind=_LABELS[name], condition=_flat(values[0]), reason=reason)
        elif name.split("::<")[0] in _RAW_ASSUMPTIONS and values:
            yield Assumption(kind="bound", condition=_flat(values[0]), reason="Unlabelled")


def _fixed_sizes(root: Node, signature: str) -> Iterator[Assumption]:
    """Reports arrays whose size the harness chose. A size the target itself declares is exempt."""
    reported = set()
    for node in walk(root):
        size = node.child_by_field_name("size" if node.type == "array_declarator" else "length")
        if size is None:
            continue
        condition = f"{_flat(node)} has a fixed size"
        if f"{text_of(size)}]" not in signature and condition not in reported:
            reported.add(condition)
            yield Assumption(kind="bound", condition=condition, reason="Chosen by the harness")


def _restricted_calls(entry: Node, calls: list[Node]) -> Iterator[Assumption]:
    """Reports control flow in the harness that decides whether or how often the target runs."""
    free = _free_inputs(entry)
    restrictions = [_restrictions(call, free) for call in calls]
    if restrictions and all(restrictions):
        for condition in restrictions[0]:
            yield Assumption(kind="bound", condition=condition, reason="Harness control flow")
    first = min((call.start_byte for call in calls), default=0)
    if any(node.type in _RETURNS and node.start_byte < first for node in walk(entry)):
        condition = "The harness may return before it reaches the target"
        yield Assumption(kind="bound", condition=condition, reason="Harness control flow")


def _restrictions(call: Node, free: set[str]) -> list[str]:
    found = []
    child, parent = call, call.parent
    while parent is not None and child.type not in _FUNCTIONS:
        condition = parent.child_by_field_name("condition")
        header = _flat(condition) if condition is not None else "the harness selects this path"
        if parent.type in _LOOPS and not _is_unlimited(condition, free):
            found.append(f"The target runs once per iteration of a harness loop: {header}")
        elif parent.type in _BRANCHES and child != condition and header.strip("()") not in free:
            found.append(f"The target only runs when: {header}")
        child, parent = parent, parent.parent
    return found


def _is_unlimited(condition: Node | None, free: set[str]) -> bool:
    """Recognises `counter < limit` where the limit is an input, so every length is covered."""
    if condition is None or condition.type != "binary_expression":
        return False
    limit = text_of(condition.child_by_field_name("right"))
    return text_of(condition.child_by_field_name("operator")) == "<" and limit in free


def _free_inputs(entry: Node) -> set[str]:
    """Returns the variables that hold an arbitrary value throughout the harness."""
    inputs, changed = set(), set()
    for node in walk(entry):
        if node.type == "declaration":
            place = node.child_by_field_name("declarator")
            if place is not None and place.type == "identifier":
                inputs.add(text_of(place))
        elif node.type == "let_declaration":
            if text_of(node.child_by_field_name("value")).startswith("kani::any()"):
                inputs.add(text_of(node.child_by_field_name("pattern")))
        elif node.type in _MUTATIONS:
            changed |= {text_of(part) for part in node.children if part.type == "identifier"}
    return inputs - changed


def _fixed_arguments(entry: Node, calls: list[Node]) -> Iterator[Assumption]:
    """Reports constants passed to the target, directly or through a variable."""
    constants = dict(_constant_variables(entry))
    reported = set()
    for call in calls:
        for argument in _arguments(call):
            names = {text_of(node) for node in walk(argument) if node.type in _NAMES}
            fixed = [f"{name} = {constants[name]}" for name in sorted(names & constants.keys())]
            if not any(node.type in _VARIABLE_PARTS for node in walk(argument)):
                fixed.append(f"{_callee(call)} receives {_flat(argument)}")
            for condition in fixed:
                if condition not in reported:
                    reported.add(condition)
                    yield Assumption(kind="bound", condition=condition, reason="Fixed input")


def _constant_variables(entry: Node) -> Iterator[tuple[str, str]]:
    for node in walk(entry):
        if node.type not in ("init_declarator", "let_declaration", "assignment_expression"):
            continue
        if node.parent is not None and node.parent.parent is not None:
            header = node.parent.parent.child_by_field_name("initializer")
            if header is not None and header == node.parent:
                continue  # A loop counter. The loop itself is reported if it is limited.
        value = node.child_by_field_name("value") or node.child_by_field_name("right")
        place = next(
            (
                found
                for field in ("declarator", "pattern", "left")
                if (found := node.child_by_field_name(field)) is not None
            ),
            None,
        )
        if value is None or place is None:
            continue
        if not any(part.type in _VARIABLE_PARTS for part in walk(value)):
            name = next((text_of(part) for part in walk(place) if part.type == "identifier"), "")
            yield name, _flat(value)


def _preparation(entry: Node, calls: list[Node], unit: Unit, code: CodeMap) -> Iterator[Assumption]:
    """Reports project functions that build the state in which the target runs."""
    known = {
        other.name.rsplit("::", 1)[-1]
        for other in code.units
        if other.language is unit.language and not _only_reads(other)
    }
    first = min((call.start_byte for call in calls), default=entry.end_byte)
    names = [_callee(node) for node in _calls(entry) if node.start_byte < first]
    for name in dict.fromkeys(names):
        if name in known and name != unit.name.rsplit("::", 1)[-1]:
            condition = f"The target runs in a state prepared by {name}"
            yield Assumption(kind="precondition", condition=condition, reason="Harness setup")
    if unit.language is Language.CPP:
        for receiver in dict.fromkeys(filter(None, map(_receiver, calls))):
            condition = f"{receiver} starts as constructed by the harness"
            yield Assumption(kind="precondition", condition=condition, reason="Harness setup")


def _separate_objects(calls: list[Node], unit: Unit) -> Iterator[Assumption]:
    """Reports parameters that could refer to one object, but never do in this harness."""
    if unit.language not in (Language.C, Language.CPP):
        return
    shared = [
        (index, parameter)
        for index, parameter in enumerate(signature_of(unit).parameters)
        if parameter.form in ("pointer", "reference")
    ]
    for (first, one), (second, other) in combinations(shared, 2):
        if one.kind != other.kind or (one.constant and other.constant):
            continue
        pairs = [
            (_object(arguments[first]), _object(arguments[second]))
            for arguments in map(_arguments, calls)
            if len(arguments) > second
        ]
        if pairs and all(left != right for left, right in pairs):
            condition = f"{one.name} and {other.name} are different objects"
            yield Assumption(kind="precondition", condition=condition, reason="Harness setup")


def _object(argument: Node) -> str:
    """Returns the variable that an argument refers to."""
    return next((text_of(node) for node in walk(argument) if node.type == "identifier"), "")


def _only_reads(unit: Unit) -> bool:
    return "(&self" in unit.signature or unit.signature.endswith("const")


def _stubs(root: Node, code: CodeMap, language: Language) -> Iterator[Assumption]:
    """Reports functions the harness supplies on behalf of code the engine did not see."""
    called = {name for unit in code.units if unit.language is language for name in unit.calls}
    for node in _functions(root):
        name = _function_name(node)
        if name in called:
            condition = f"{name} behaves as the harness defines it"
            yield Assumption(kind="stub", condition=condition, reason="Missing from the sources")


def _functions(root: Node) -> Iterator[Node]:
    return (node for node in walk(root) if node.type in _FUNCTIONS)


def _function_name(node: Node) -> str:
    named = node.child_by_field_name("name")
    if named is None:
        named = node.child_by_field_name("declarator")
        while named is not None and named.type.endswith("_declarator"):
            named = named.child_by_field_name("declarator")
    return text_of(named)


def _calls(root: Node) -> Iterator[Node]:
    return (node for node in walk(root) if node.type == "call_expression")


def _call_names(root: Node) -> set[str]:
    return {text_of(call.child_by_field_name("function")) for call in _calls(root)}


def _callee(call: Node) -> str:
    function = call.child_by_field_name("function")
    if function is not None and function.type == "field_expression":
        function = function.child_by_field_name("field")
    return text_of(function).split("<")[0].rsplit("::", 1)[-1]


def _receiver(call: Node) -> str:
    function = call.child_by_field_name("function")
    if function is None or function.type != "field_expression":
        return ""
    return text_of(function.child_by_field_name("argument"))


def _arguments(call: Node) -> list[Node]:
    arguments = call.child_by_field_name("arguments")
    return [] if arguments is None else [n for n in arguments.named_children if not n.is_extra]


def _flat(node: Node) -> str:
    return " ".join(text_of(node).split())
