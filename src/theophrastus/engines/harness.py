"""Audits a proof harness before an engine sees it.

A harness decides what a verdict means, so every restriction it places on inputs must reach the
report. The audit finds them in the syntax tree and does not rely on what the author declared. It
knows the few ways to hand the target an input that holds every value and reports every other way
as a bound, which can weaken a verdict but never inflate one. It rejects what could hide a
restriction from it, such as a macro or a jump.
"""

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from tree_sitter import Node

from theophrastus.analysis import CodeMap, Unit, parse, text_of, walk
from theophrastus.domain import Assumption, Concern, Language
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.signature import signature_of

ENTRY = "harness"
_FUNCTIONS = {"function_definition", "function_item"}
_SCOPES = _FUNCTIONS | {"lambda_expression", "closure_expression"}
_LABELS: dict[str, Literal["precondition", "bound"]] = {
    "REQUIRE": "precondition",
    "BOUND": "bound",
}
_VOCABULARY = {*_LABELS, "CHECK"}
_ASSUME = re.compile(r"assume|any_where", re.IGNORECASE)
_ALLOCATOR = "malloc"
_UNUSABLE = {
    "goto_statement": "goto",
    "throw_statement": "throw",
    "macro_definition": "macro_rules!",
}
_UNUSABLE_NAMES = {"abort", "exit", "_Exit", "_exit", "quick_exit", "longjmp", "terminate"}
_UNUSABLE_NAMES |= {"pthread_exit", "_Pragma", "Arbitrary"}
"""What ends an execution without a trace in the report, or changes what the vocabulary means."""
_ALTERNATIVE_DIRECTIVE = re.compile(r"^\s*(?:%:|\?\?=)", re.MULTILINE)
_HEADER = re.compile(r'\.h\w*"$')
_PLAIN_TEXT = re.compile(r'"[^"\\\n]*"')
_BRANCHES = {"if_statement", "switch_statement", "conditional_expression", "if_expression"}
_BRANCHES |= {"match_expression"}
_SHORT_CIRCUITS = {"&&": "", "and": "", "||": "!", "or": "!"}
"""Operators that only evaluate their second operand after the first, and the sign of that."""
_CONDITIONS = {"parenthesized_expression", "condition_clause"}
_LOOPS = {"for_statement", "while_statement", "do_statement", "for_range_loop"}
_LOOPS |= {"for_expression", "while_expression", "loop_expression"}
_JUMPS = {"return_statement", "break_statement", "continue_statement"}
_JUMPS |= {"return_expression", "break_expression", "continue_expression", "try_expression"}
_NAMES = {"identifier", "field_identifier", "type_identifier"}
_MENTIONS = {"identifier", "shorthand_field_identifier"}
_NUMBERS = {"primitive_type", "sized_type_specifier"}
_PARTS = {"field_expression", "subscript_expression", "index_expression"}
_CONTENT = ("pointer_expression", "*")
_AHEAD = re.compile(r"( \+ \d+)?")
_POINTER = re.compile(r"\*\s*(\w+)")
_READS = {"unary_expression", "sizeof_expression", "subscript_expression", "case_statement"}
_READS |= {"subscript_argument_list", "condition_clause", "expression_statement"}
_READS |= {"if_statement", "switch_statement", "while_statement", "do_statement", "for_statement"}
_WRAPPERS = {"parenthesized_expression", "conditional_expression", "comma_expression"}
_DEFINITIONS = {"init_declarator", "let_declaration", "assignment_expression"}
_DEFINITIONS |= {"compound_assignment_expr", "update_expression"}
_PLACES = ("declarator", "pattern", "left", "argument")
_PATHS = {"scoped_identifier", "scoped_type_identifier", "token_tree"}
_BINDERS = ("_pattern", "closure_parameters", "reference_declarator", "binding_declarator")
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
    if not task.specification:
        root = _parse(unit.text, language)
        reached = task.code.dependencies(unit)
        return [*_labelled(root), *_assumed(reached), *_fixed_sizes(root, "")]
    root = _parse(task.specification, language)
    _reject(root, task)
    entry = _entry(root)
    calls = [call for call in _calls(root) if _callee(call) == _short(unit.name)]
    if not calls:
        raise SpecificationError(
            f"The harness never calls `{unit.name}`. Call it, do not copy its code."
        )
    if task.concern in (Concern.CORRECTNESS, Concern.LOGIC) and not _vocabulary(root, "CHECK"):
        raise SpecificationError("A correctness property needs at least one check.")
    inputs = _Inputs(entry, calls, task)
    return [
        *_labelled(root),
        *_assumed(_reached(root, task)),
        *_fixed_sizes(root, unit.signature),
        *_restricted_calls(root, entry, calls, inputs),
        *_fixed_arguments(calls, inputs, language),
        *_preparation(entry, calls, unit, task.code),
        *_separate_objects(calls, unit),
        *_stubs(root, task.code, language),
    ]


def _parse(text: str, language: Language) -> Node:
    for pattern, replacement in _NORMALISATION:
        text = pattern.sub(replacement, text)
    return parse(text, language)


def _reject(root: Node, task: Task) -> None:
    """Refuses what could hide a restriction, or the target itself, from the audit."""
    unit, language = task.unit, task.unit.language
    defined = {_short(other.name) for other in task.code.units if other.language is language}
    clash = {_ALLOCATOR, *defined}.intersection(map(_function_name, _functions(root)))
    if clash:
        raise SpecificationError(f"Do not redefine project code: {', '.join(sorted(clash))}.")
    directive = language is not Language.RUST and _ALTERNATIVE_DIRECTIVE.search(task.specification)
    if directive or any(_is_other_directive(node) for node in walk(root)):
        raise SpecificationError(
            "The only directive a specification may use is `#include` of a header."
        )
    called = {named.id for call in _calls(root) if (named := _named(call)) is not None}
    for node in walk(root):
        text = text_of(node) if node.type in _NAMES else ""
        renamed = text == "kani" and _within(node, _PATHS) is None
        if node.type in _UNUSABLE or text in _UNUSABLE_NAMES or renamed:
            word = _UNUSABLE.get(node.type, text)
            raise SpecificationError(f"Do not use `{word}` in a specification.")
        if node.type != "identifier" or node.id in called:
            continue
        if _ASSUME.search(text):
            raise SpecificationError(f"Call `{text}` where it applies. Do not rename or pass it.")
        if text == _short(unit.name):
            raise SpecificationError(
                f"Call `{unit.name}` in plain code. Do not pass it on, call it inside a macro or "
                "give its name to anything else."
            )
    for call in _vocabulary(root, *_VOCABULARY):
        stated = [text_of(value) for value in _arguments(call)[1:]]
        if len(stated) != 1 or not _PLAIN_TEXT.fullmatch(stated[0]):
            raise SpecificationError(
                "State every reason and claim as text in quotes, on one line and without a "
                "backslash."
            )


def _is_other_directive(node: Node) -> bool:
    path = node.child_by_field_name("path")
    if node.type != "preproc_include" or path is None:
        return node.type.startswith("preproc_")
    return path.type != "system_lib_string" and not _HEADER.search(text_of(path))


def _entry(root: Node) -> Node:
    entries = [node for node in _functions(root) if _function_name(node) == ENTRY]
    if len(entries) != 1:
        raise SpecificationError(f"Define one function named `{ENTRY}`.")
    return entries[0]


def _labelled(root: Node, reason: str = "Unlabelled") -> Iterator[Assumption]:
    for call in _calls(root):
        name, values = _callee(call), _arguments(call)
        if name in _LABELS and values:
            stated = text_of(values[-1]).strip('"') if len(values) > 1 else ""
            yield Assumption(kind=_LABELS[name], condition=_flat(values[0]), reason=stated)
        elif _ASSUME.search(name) and values:
            yield Assumption(kind="bound", condition=_flat(values[0]), reason=reason)


def _reached(root: Node, task: Task) -> list[Unit]:
    """Returns the project code that the harness runs."""
    called = set(map(_callee, _calls(root)))
    found = {}
    for unit in task.code.units:
        if unit.language is task.unit.language and _short(unit.name) in called:
            for reached in (unit, *task.code.dependencies(unit)):
                found[reached.path, reached.line] = reached
    return list(found.values())


def _assumed(units: Iterable[Unit]) -> Iterator[Assumption]:
    """Reports what the project code assumes on its own, which limits a verdict all the same."""
    for unit in units:
        yield from _labelled(_parse(unit.text, unit.language), f"Assumed in {unit.name}")


def _fixed_sizes(root: Node, signature: str) -> Iterator[Assumption]:
    """Reports arrays whose size the harness chose. A size the target itself declares is exempt."""
    reported = set()
    for node in walk(root):
        size = node.child_by_field_name("size" if node.type == "array_declarator" else "length")
        if size is None:
            continue
        condition = f"{_flat(node)} has a fixed size"
        declared = re.search(rf"[\[;]\s*{re.escape(text_of(size))}\s*\]", signature)
        if not declared and condition not in reported:
            reported.add(condition)
            yield Assumption(kind="bound", condition=condition, reason="Chosen by the harness")


@dataclass(frozen=True)
class _Input:
    """A variable of the harness that starts out holding every value of its type."""

    declaration: Node
    is_number: bool = False
    """Whether it has no parts. A part of a structure may be an array, whose name is an address."""
    is_address: bool = False
    """Whether its name stands for the address of what it holds, as the name of an array does."""
    size: str = ""
    """The input that gives a buffer its length."""
    is_constant: bool = False
    """Whether the language lets nothing change it, as Rust does without `mut`."""


class _Inputs:
    """Knows the inputs of a harness and where each of them stops holding every value."""

    def __init__(self, entry: Node, calls: list[Node], task: Task) -> None:
        language = task.unit.language
        units = [unit for unit in task.code.units if unit.language is language]
        changing = {_short(unit.name) for unit in units if not _only_reads(unit)}
        self._reads = {_short(unit.name) for unit in units} - changing
        self._targets = {call.id for call in calls}
        self._copies_arguments = language is Language.C
        self._follow = self._follow_rust if language is Language.RUST else self._follow_c
        mentions: dict[str, list[Node]] = {}
        for node in walk(entry):
            if node.type in _MENTIONS:
                mentions.setdefault(text_of(node), []).append(node)
        self._mentions = mentions
        declared = dict(_declared(entry))
        self._inputs = {
            name: found
            for name, found in declared.items()
            if sum(map(_declares, mentions[name])) == 1
        }
        self._changes = {
            name: [
                change
                for mention in mentions[name]
                if not _declares(mention) and (change := self._follow(mention, found)) is not None
            ]
            for name, found in self._inputs.items()
        }
        self._stored = self._allow_stores()
        self.definitions: dict[str, list[str]] = {}
        for node in walk(entry):
            place = next(filter(None, map(node.child_by_field_name, _PLACES)), None)
            if node.type not in _DEFINITIONS or place is None:
                continue
            name, value = _object(place), _flat(node.child_by_field_name("value"))
            if name not in declared or not _spans(declared[name].declaration, node):
                defined = f"{_flat(place)} = {value}" if node.type == "let_declaration" else ""
                self.definitions.setdefault(name, []).append(defined or _flat(node).lstrip("*& "))

    def is_free(self, name: str, use: Node) -> bool:
        """Whether a variable still holds every value of its type where it is used."""
        found = self._inputs.get(name)
        if found is None or name in self._stored:
            return False
        if found.size and not self.is_free(found.size, found.declaration):
            return False
        return not any(
            change.start_byte < use.end_byte or _comes_around(change, use, found.declaration)
            for change in self._changes[name]
        )

    def chooses(self, name: str, use: Node) -> bool:
        """Whether a variable is an input that does nothing but select a path or limit a loop.

        Every value of the other inputs then takes each path. An input that the target receives
        as well, or that an assumption ties to another, decides which values get there.
        """
        mentions = self._mentions.get(name, [])
        return self.is_free(name, use) and all(
            _declares(mention) or _selects(mention) for mention in mentions
        )

    def ends(self, loop: Node) -> bool:
        """Recognises a loop over a range and `for (...; counter < limit; counter++)`, if it
        leaves the counter and the limit alone otherwise. The counter may be a few steps ahead,
        as in `counter + 1 < limit`."""
        if loop.type in ("for_expression", "for_range_loop"):
            return True
        condition, update, body = map(loop.child_by_field_name, ("condition", "update", "body"))
        if loop.type != "for_statement" or condition is None or update is None or body is None:
            return False
        counter = text_of(update.child_by_field_name("argument"))
        ahead = _flat(condition.child_by_field_name("left")).removeprefix(counter)
        names = {text_of(node) for node in walk(condition) if node.type == "identifier"}
        return (
            counter.isidentifier()
            and _flat(update) in (f"{counter}++", f"++{counter}")
            and text_of(condition.child_by_field_name("operator")) == "<"
            and _AHEAD.fullmatch(ahead) is not None
            and not any(
                node.type == "identifier"
                and text_of(node) in names
                and self._follow_c(node, _Input(loop, is_number=True)) is not None
                for node in (*walk(condition), *walk(body))
            )
        )

    def _follow_c(self, mention: Node, found: _Input) -> Node | None:
        """Follows a value outwards from where it is mentioned, until it is read or kept.

        Returns what may change the input or hand out its address instead, if anything may.
        """
        node, is_address = mention, found.is_address
        while (parent := node.parent) is not None:
            kind, held = parent.type, parent.child_by_field_name
            operator = text_of(held("operator"))
            moves = kind == "binary_expression" and is_address and operator in ("+", "-")
            if (kind in _PARTS and held("argument") == node) or (kind, operator) == _CONTENT:
                is_address = not found.is_number
            elif kind not in _WRAPPERS and not moves and (kind != "cast_expression" or is_address):
                return None if self._keeps(parent, node, is_address) else parent
            node = parent
        return None

    def _keeps(self, context: Node, value: Node, is_address: bool) -> bool:
        """Whether an input stays as it is when a value of it ends up in this context."""
        kind, held = context.type, context.child_by_field_name
        if kind == "pointer_expression":
            return self._receives(context)
        if kind == "argument_list":
            call = context.parent or context
            known = call.id in self._targets or _callee(call) in (*_VOCABULARY, _ALLOCATOR)
            return known or (self._copies_arguments and not is_address)
        if kind == "call_expression":
            return held("function") == value and self._leaves_alone(context)
        if kind == "init_declarator":
            kept = context.parent.child_by_field_name("type") if context.parent else None
            copied = not is_address or (kept is not None and kept.type in _NUMBERS)
            return copied and text_of(held("declarator")).isidentifier()
        if kind in ("assignment_expression", "initializer_list", "initializer_pair"):
            return not is_address and held("left") != value
        return kind in _READS or kind == "binary_expression"

    def _follow_rust(self, mention: Node, found: _Input) -> Node | None:
        """Returns what may change an input of a Rust harness where it is mentioned."""
        node = mention
        while (parent := node.parent) is not None and parent.named_children[0] == node:
            if parent.type not in (*_PARTS, "parenthesized_expression"):
                break
            node = parent
        if found.is_constant or parent is None:
            return None
        if parent.type in ("assignment_expression", "compound_assignment_expr"):
            return parent if parent.child_by_field_name("left") == node else None
        if parent.type == "reference_expression" and parent.named_children[0] != node:
            return None if self._receives(parent) else parent
        if parent.type == "call_expression" and node.type == "field_expression":
            return None if self._leaves_alone(parent) else parent
        return _within(mention, {"token_tree"})

    def _receives(self, argument: Node) -> bool:
        """Whether the target receives this expression as an argument."""
        listed = argument.parent
        return (
            listed is not None
            and listed.type in ("argument_list", "arguments")
            and listed.parent is not None
            and listed.parent.id in self._targets
        )

    def _leaves_alone(self, call: Node) -> bool:
        """Whether a method that is called on an input is the target or only reads."""
        return call.id in self._targets or _callee(call) in self._reads

    def _allow_stores(self) -> set[str]:
        """Returns the inputs that the harness writes into a part of another, once and unchanged.

        Such a part holds every value as before, so the write is no change. The input it came from
        says something about the other from then on, and is no longer free itself.
        """
        stores = [
            (name, change, text_of(change.child_by_field_name("right")))
            for name, changes in self._changes.items()
            for change in changes
            if _stores(change, name)
        ]
        written = Counter(value for *_, value in stores)
        allowed = set()
        for name, change, value in stores:
            found = self._inputs.get(value)
            if (
                found is not None
                and not found.is_address
                and not self._changes[value]
                and written[value] == 1
                and not _comes_around(change, change, found.declaration)
            ):
                self._changes[name].remove(change)
                allowed.add(value)
        return allowed


def _declared(entry: Node) -> Iterator[tuple[str, _Input]]:
    """Yields the variables that a harness declares in a way that lets them hold every value."""
    for node in walk(entry):
        kinds = [child.type for child in node.children]
        if node.type == "declaration" and "storage_class_specifier" not in kinds:
            kind = node.child_by_field_name("type")
            is_number = kind is not None and kind.type in _NUMBERS
            for place in node.children_by_field_name("declarator"):
                held = text_of(place.child_by_field_name("declarator"))
                size = _allocated(place.child_by_field_name("value"))
                pointer = _POINTER.fullmatch(held)
                if place.type == "identifier":
                    yield text_of(place), _Input(node, is_number)
                elif place.type == "array_declarator" and held.isidentifier():
                    yield held, _Input(node, is_number, is_address=True)
                elif size and pointer:
                    yield pointer[1], _Input(node, is_number, is_address=True, size=size)
        elif node.type == "let_declaration":
            pattern, value = node.child_by_field_name("pattern"), node.child_by_field_name("value")
            if pattern is not None and pattern.type == "identifier" and _is_arbitrary(value):
                yield text_of(pattern), _Input(node, is_constant="mutable_specifier" not in kinds)


def _allocated(value: Node | None) -> str:
    """Returns the input that sizes a buffer from `malloc`, whose content holds every value."""
    if value is not None and value.type == "cast_expression":
        value = value.child_by_field_name("value")
    if value is None or value.type != "call_expression":
        return ""
    sizes = _arguments(value)
    if len(sizes) != 1 or text_of(value.child_by_field_name("function")) != _ALLOCATOR:
        return ""
    size = sizes[0]
    if size.type == "binary_expression" and text_of(size.child_by_field_name("operator")) == "*":
        counts = [side for side in size.named_children if side.type != "sizeof_expression"]
        size = counts[0] if len(counts) == 1 else size
    return text_of(size) if size.type == "identifier" else ""


def _is_arbitrary(value: Node | None) -> bool:
    """Recognises `kani::any()` and a structure that is built from nothing else."""
    if value is None:
        return False
    if value.type == "struct_expression":
        fields = value.named_children[-1].named_children
        return all(
            field.type == "field_initializer" and _is_arbitrary(field.child_by_field_name("value"))
            for field in fields
        )
    called = text_of(value.child_by_field_name("function")).split("::<")[0]
    return value.type == "call_expression" and called == "kani::any" and not _arguments(value)


def _declares(mention: Node) -> bool:
    """Whether a name is introduced where it is mentioned, which hides an earlier one."""
    parent = mention.parent
    if parent is None:
        return False
    held = parent.child_by_field_name("declarator") or parent.child_by_field_name("pattern")
    return held == mention or parent.type.endswith(_BINDERS)


def _selects(mention: Node) -> bool:
    """Whether a name is the whole condition of a branch, the first operand of an operator that
    may skip its second, or the limit of a loop."""
    node = mention
    while node.parent is not None and node.parent.type in _CONDITIONS:
        node = node.parent
    parent = node.parent
    if parent is None or parent.type in _BRANCHES:
        return parent is not None and parent.child_by_field_name("condition") == node
    if _skips(parent):
        return parent.child_by_field_name("left") == node
    loop = parent.parent
    return (
        parent.type == "binary_expression"
        and parent.child_by_field_name("right") == node
        and loop is not None
        and loop.type in _LOOPS
        and loop.child_by_field_name("condition") == parent
    )


def _skips(node: Node) -> bool:
    """Whether an expression only evaluates its second operand after the first, as `&&` does."""
    operator = text_of(node.child_by_field_name("operator"))
    return node.type == "binary_expression" and operator in _SHORT_CIRCUITS


def _stores(change: Node, name: str) -> bool:
    """Whether an assignment copies a variable into a part of `name` and does nothing else."""
    left, right = change.child_by_field_name("left"), change.child_by_field_name("right")
    return (
        change.type == "assignment_expression"
        and text_of(change.child_by_field_name("operator")) == "="
        and left is not None
        and left.type != "identifier"
        and _object(left) == name
        and right is not None
        and right.type == "identifier"
    )


def _comes_around(change: Node, use: Node, declaration: Node) -> bool:
    """Whether a loop takes a change back to a use before it, without declaring the input anew."""
    loop = _within(change, _LOOPS)
    while loop is not None:
        if _spans(loop, use) and not _spans(loop, declaration):
            return True
        loop = _within(loop, _LOOPS)
    return False


def _spans(outer: Node, inner: Node) -> bool:
    return outer.start_byte <= inner.start_byte and inner.end_byte <= outer.end_byte


def _within(node: Node, kinds: set[str]) -> Node | None:
    """Returns the nearest node of one of the given kinds that contains `node`."""
    parent = node.parent
    while parent is not None and parent.type not in kinds:
        parent = parent.parent
    return parent


def _restricted_calls(
    root: Node, entry: Node, calls: list[Node], inputs: _Inputs
) -> Iterator[Assumption]:
    """Reports control flow in the harness that decides whether or how often the target runs."""
    restrictions = [_restrictions(call, entry, inputs) for call in calls]
    found = restrictions[0] if all(restrictions) else []
    first = min(call.start_byte for call in calls)
    if any(
        node.type in _JUMPS and node.start_byte < first and _within(node, _SCOPES) == entry
        for node in walk(entry)
    ):
        found.append("The harness may stop before it reaches the target")
    for loop in walk(root):
        if loop.type in _LOOPS and not inputs.ends(loop):
            found.append(f"The loop at line {loop.start_point.row + 1} may not end")
    for condition in dict.fromkeys(found):
        yield Assumption(kind="bound", condition=condition, reason="Harness control flow")


def _restrictions(call: Node, entry: Node, inputs: _Inputs) -> list[str]:
    found = []
    child, parent = call, call.parent
    while parent is not None and child.type not in _SCOPES:
        condition = parent.child_by_field_name("condition")
        header = _flat(condition) if condition is not None else "the harness selects this path"
        chosen = inputs.chooses(header.strip("()"), parent if condition is None else condition)
        first = parent.child_by_field_name("left")
        if parent.type in _LOOPS and not _is_unlimited(parent, inputs):
            found.append(f"The target runs once per iteration of a harness loop: {header}")
        elif parent.type in _BRANCHES and child != condition and not chosen:
            found.append(f"The target only runs when: {header}")
        elif _skips(parent) and first is not None and child != first:
            sign = _SHORT_CIRCUITS[text_of(parent.child_by_field_name("operator"))]
            decided = _flat(first)
            if not inputs.chooses(decided.strip("()"), first):
                found.append(f"The target only runs when: {sign}({decided.strip('()')})")
        child, parent = parent, parent.parent
    if child != entry:
        found.append("The target runs in a helper of the harness")
    return found


def _is_unlimited(loop: Node, inputs: _Inputs) -> bool:
    """Recognises a loop that counts up to an input, so every number of iterations is covered."""
    condition = loop.child_by_field_name("condition")
    limit = condition.child_by_field_name("right") if condition is not None else None
    return inputs.ends(loop) and inputs.chooses(text_of(limit), loop)


def _fixed_arguments(
    calls: list[Node], inputs: _Inputs, language: Language
) -> Iterator[Assumption]:
    """Reports what the target receives other than an input that holds every value."""
    found, handed = [], []
    for call in calls:
        function, values = call.child_by_field_name("function"), _arguments(call)
        if language is Language.RUST and function is not None and function.type in _PARTS:
            values = [function.named_children[0], *values]
        names = [name if inputs.is_free(name, call) else "" for name in map(_handed, values)]
        handed.append(names)
        for value, name in zip(values, names, strict=True):
            known = inputs.definitions.get(_handed(value), [])
            described = f"{_callee(call)} receives {_flat(value)}"
            if not name:
                found.append(known[0] if len(known) == 1 else described)
    for first, second in combinations(range(max(map(len, handed))), 2):
        pairs = [(names[first], names[second]) for names in handed if len(names) > second]
        if all(one and one == other for one, other in pairs):
            found.append(f"{_callee(calls[0])} receives {pairs[0][0]} twice")
    for condition in dict.fromkeys(found):
        yield Assumption(kind="bound", condition=condition, reason="Chosen by the harness")


def _handed(argument: Node) -> str:
    """Returns the variable that an argument hands over whole, by value or by address."""
    if argument.type in ("pointer_expression", "reference_expression"):
        argument = argument.named_children[-1] if text_of(argument)[0] == "&" else argument
    return text_of(argument) if argument.type == "identifier" else ""


def _preparation(entry: Node, calls: list[Node], unit: Unit, code: CodeMap) -> Iterator[Assumption]:
    """Reports project functions that build the state in which the target runs."""
    known = {
        _short(other.name)
        for other in code.units
        if other.language is unit.language and not _only_reads(other)
    }
    first = min(call.start_byte for call in calls)
    names = [_callee(node) for node in _calls(entry) if node.start_byte < first]
    for name in dict.fromkeys(names):
        if name in known and name != _short(unit.name):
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
    return _short(text_of(named))


def _calls(root: Node) -> Iterator[Node]:
    return (node for node in walk(root) if node.type == "call_expression")


def _vocabulary(root: Node, *names: str) -> list[Node]:
    return [call for call in _calls(root) if _callee(call) in names]


def _named(call: Node) -> Node | None:
    """Returns the node that names what a call runs, without the path or the object before it."""
    node = call.child_by_field_name("function")
    while node is not None:
        inner = node.child_by_field_name("name") or node.child_by_field_name("field")
        if inner is None and node.type == "generic_function":
            inner = node.child_by_field_name("function")
        if inner is None:
            break
        node = inner
    return node


def _callee(call: Node) -> str:
    return text_of(_named(call))


def _receiver(call: Node) -> str:
    function = call.child_by_field_name("function")
    if function is None or function.type != "field_expression":
        return ""
    return text_of(function.child_by_field_name("argument"))


def _arguments(call: Node) -> list[Node]:
    arguments = call.child_by_field_name("arguments")
    return [] if arguments is None else [n for n in arguments.named_children if not n.is_extra]


def _short(name: str) -> str:
    return name.rsplit("::", 1)[-1]


def _flat(node: Node | None) -> str:
    return " ".join(text_of(node).split())
