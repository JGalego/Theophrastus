"""Deterministic static analysis: which units exist, what they call and what could go wrong."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from importlib import import_module
from pathlib import PurePosixPath

from tree_sitter import Language as Grammar
from tree_sitter import Node, Parser

from theophrastus.domain import Language, Target

_EXTENSIONS = {
    Language.C: (".c", ".h"),
    Language.CPP: (".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx"),
    Language.RUST: (".rs",),
    Language.VERILOG: (".v", ".vh", ".sv", ".svh"),
    Language.LEAN: (".lean",),
}
# Imported on first use, because the browser has no grammar for Rust.
_GRAMMARS = {
    Language.C: "tree_sitter_c",
    Language.CPP: "tree_sitter_cpp",
    Language.RUST: "tree_sitter_rust",
    Language.VERILOG: "tree_sitter_systemverilog",
}
_TRAITS = {
    "for_statement": "loops",
    "while_statement": "loops",
    "do_statement": "loops",
    "for_range_loop": "loops",
    "for_expression": "loops",
    "while_expression": "loops",
    "loop_expression": "loops",
    "subscript_expression": "indexing",
    "index_expression": "indexing",
    "pointer_expression": "pointers",
    "pointer_declarator": "pointers",
    "update_expression": "arithmetic",
    "new_expression": "allocation",
    "delete_expression": "allocation",
    "type_cast_expression": "casts",
    "unsafe_block": "unsafe",
    "template_declaration": "generic",
    "type_parameters": "generic",
    "always_construct": "registers",
    "case_statement": "state machine",
    "unpacked_dimension": "memories",
}
_OPERATORS = {
    **dict.fromkeys(("+", "-", "*", "+=", "-=", "*="), "arithmetic"),
    **dict.fromkeys(("/", "%", "/=", "%="), "division"),
    **dict.fromkeys(("<<", ">>", "<<=", ">>="), "shifts"),
}
_NAMES = {
    **dict.fromkeys(("malloc", "calloc", "realloc", "free"), "allocation"),
    **dict.fromkeys(("panic", "unwrap", "expect", "unreachable", "todo"), "panics"),
    **dict.fromkeys(("spawn", "lock", "Mutex", "RwLock"), "concurrency"),
}
_CONCURRENCY_PREFIXES = ("pthread_", "atomic_", "mtx_", "thrd_", "Atomic", "std::thread")
_COMMENTS = {"comment", "line_comment", "block_comment", "one_line_comment"}
_KEYWORDS = {"if", "for", "while", "switch"}
"""What the grammar takes for a function when a directive such as `#if` splits a statement."""
_SCOPES = {
    "namespace_definition": "name",
    "class_specifier": "name",
    "struct_specifier": "name",
    "mod_item": "name",
    "trait_item": "name",
    "impl_item": "type",
}


@dataclass(frozen=True)
class Unit:
    """A function, method, hardware module or Lean file."""

    name: str
    path: str
    language: Language
    line: int
    end_line: int
    signature: str
    comment: str
    text: str
    calls: frozenset[str]
    traits: frozenset[str]
    engine: str = ""
    """The engine whose specification this unit already carries, if any."""

    @property
    def target(self) -> Target:
        return Target(path=self.path, symbol=self.name)


class CodeMap:
    """Every unit of a source tree and the calls between them."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.units = [unit for path, text in files.items() for unit in _units(path, text)]
        self._named: dict[str, list[Unit]] = {}
        for unit in self.units:
            self._named.setdefault(_last(unit.name), []).append(unit)

    @property
    def languages(self) -> set[Language]:
        return {unit.language for unit in self.units}

    def find(self, target: Target) -> Unit | None:
        """Resolves a target, tolerating an unqualified name or a missing path."""
        matches = [
            unit
            for unit in self._named.get(_last(target.symbol), [])
            if target.path in ("", unit.path)
        ]
        exact = [unit for unit in matches if unit.name == target.symbol]
        # Overloads and alternatives under `#if` share a file. Two files are two different units.
        if len({unit.path for unit in exact}) == 1:
            return exact[0]
        return matches[0] if len(matches) == 1 else None

    def dependencies(self, unit: Unit) -> list[Unit]:
        """Returns the units reachable from `unit` through calls or instantiations."""
        found: dict[tuple[str, int], Unit] = {}
        pending = [unit]
        while pending:
            caller = pending.pop()
            for name in sorted(caller.calls):
                for callee in _meant(self._named.get(_last(name), []), caller, unit):
                    key = (callee.path, callee.line)
                    if key not in found:
                        found[key] = callee
                        pending.append(callee)
        return list(found.values())


def _meant(named: list[Unit], caller: Unit, target: Unit) -> Iterator[Unit]:
    """Yields the definitions that a call in `caller` can mean, on the way from `target`.

    Of several with one name, the file of the caller wins, then the file of the target, then its
    folder. Those that are equally near are all meant, because nothing tells them apart.
    """
    folder = PurePosixPath(target.path).parent
    candidates = [unit for unit in named if unit.language is target.language and unit != target]
    for name in dict.fromkeys(unit.name for unit in candidates):
        same = [unit for unit in candidates if unit.name == name]
        preferences = (
            [unit for unit in same if unit.path == caller.path],
            [unit for unit in same if unit.path == target.path],
            [unit for unit in same if PurePosixPath(unit.path).parent == folder],
        )
        yield from next(filter(None, preferences), same)


def language_of(path: str) -> Language | None:
    return next((name for name, ends in _EXTENSIONS.items() if path.endswith(ends)), None)


def parse(text: str, language: Language) -> Node:
    """Returns the root of the syntax tree."""
    return _parser(language).parse(text.encode(errors="surrogateescape")).root_node


def walk(node: Node) -> Iterator[Node]:
    """Yields `node` and its descendants in source order."""
    pending = [node]
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed(current.children))


def text_of(node: Node | None) -> str:
    return node.text.decode(errors="replace") if node is not None and node.text else ""


@cache
def _parser(language: Language) -> Parser:
    return Parser(Grammar(import_module(_GRAMMARS[language]).language()))


def _units(path: str, text: str) -> Iterable[Unit]:
    language = language_of(path)
    if language is None:
        return ()
    if language is Language.LEAN:
        lines = text.count("\n") + 1
        nothing: frozenset[str] = frozenset()
        return [Unit(path, path, language, 1, lines, path, "", text, nothing, nothing, "lean")]
    describe = _DESCRIBERS[language]
    nodes = walk(parse(text, language))
    return [unit for node in nodes if (unit := describe(node, path, language)) is not None]


def _describe_c(node: Node, path: str, language: Language) -> Unit | None:
    if node.type != "function_definition":
        return None
    name = _declared_name(node)
    if not name or name in _KEYWORDS:
        return None
    calls = frozenset(_calls(node))
    engine = ""
    if any(call.startswith("__CPROVER_ass") for call in calls):
        engine = "cbmc"
    elif any(call.startswith("__ESBMC_ass") for call in calls):
        engine = "esbmc"
    return _unit(node, qualified_name(node, name), (path, language), calls, engine)


def _describe_rust(node: Node, path: str, language: Language) -> Unit | None:
    if node.type != "function_item":
        return None
    name = text_of(node.child_by_field_name("name"))
    attributes = " ".join(text_of(attribute) for attribute in _leading(node, {"attribute_item"}))
    engine = ""
    if "kani::proof" in attributes:
        engine = "kani"
    elif "verus_spec" in attributes:
        engine = "verus"
    return _unit(
        node, qualified_name(node, name), (path, language), frozenset(_calls(node)), engine
    )


def _describe_verilog(node: Node, path: str, language: Language) -> Unit | None:
    if node.type != "module_declaration":
        return None
    name = _first(node.named_child(0), "simple_identifier")
    calls = {
        text_of(_child(child, "simple_identifier"))
        for child in walk(node)
        if child.type == "module_instantiation"
    }
    asserts = any(child.type == "assert" for child in walk(node))
    return _unit(node, name, (path, language), frozenset(calls), "sby" if asserts else "")


_DESCRIBERS: dict[Language, Callable[[Node, str, Language], Unit | None]] = {
    Language.C: _describe_c,
    Language.CPP: _describe_c,
    Language.RUST: _describe_rust,
    Language.VERILOG: _describe_verilog,
}


def _unit(
    node: Node, name: str, origin: tuple[str, Language], calls: frozenset[str], engine: str
) -> Unit:
    path, language = origin
    body = node.child_by_field_name("body")
    signature = text_of(node.named_child(0))
    if body is not None:
        head = (node.text or b"")[: body.start_byte - node.start_byte]
        signature = head.decode(errors="replace")
    comments = _leading(node, _COMMENTS)
    return Unit(
        name=name,
        path=path,
        language=language,
        line=node.start_point.row + 1,
        end_line=node.end_point.row + 1,
        signature=" ".join(signature.split()),
        comment="\n".join(text_of(comment).strip() for comment in comments),
        text=text_of(node),
        calls=calls,
        traits=frozenset(_traits(node, name, calls)),
        engine=engine,
    )


def _traits(node: Node, name: str, calls: Iterable[str]) -> Iterator[str]:
    for child in walk(node):
        if child.type in _TRAITS:
            yield _TRAITS[child.type]
        operator = child.child_by_field_name("operator") if child.is_named else None
        if operator is not None:
            if operator.type in _OPERATORS and child.type != "pointer_expression":
                yield _OPERATORS[operator.type]
            elif operator.type == "->":
                yield "pointers"
    if node.parent is not None and node.parent.type in _TRAITS:
        yield _TRAITS[node.parent.type]
    if "unsafe" in text_of(_child(node, "function_modifiers")):
        yield "unsafe"
    for call in calls:
        if _last(call) in _NAMES:
            yield _NAMES[_last(call)]
        if call.startswith(_CONCURRENCY_PREFIXES):
            yield "concurrency"
        if _last(call) == _last(name):
            yield "recursion"


def _calls(node: Node) -> Iterator[str]:
    for child in walk(node):
        if child.type == "macro_invocation":
            yield text_of(child.child_by_field_name("macro"))
        elif child.type == "call_expression":
            function = child.child_by_field_name("function")
            if function is not None and function.type == "field_expression":
                function = function.child_by_field_name("field")
            yield text_of(function)


def _declared_name(node: Node) -> str:
    """Follows nested C declarators down to the function name."""
    declarator = node.child_by_field_name("declarator")
    while declarator is not None and declarator.type.endswith("_declarator"):
        inner = declarator.child_by_field_name("declarator")
        declarator = inner or next(reversed(declarator.named_children), None)
    return text_of(declarator)


def qualified_name(node: Node, name: str) -> str:
    """Prefixes the name of a definition with the scopes that enclose it."""
    parts = [name]
    parent = node.parent
    while parent is not None:
        if parent.type in _SCOPES:
            scope = parent.child_by_field_name(_SCOPES[parent.type])
            if scope is not None:
                parts.append(text_of(scope).split("<")[0])
        parent = parent.parent
    return "::".join(reversed(parts))


def _leading(node: Node, types: set[str]) -> list[Node]:
    """Returns the nodes of the given types directly above `node`, skipping other decorations."""
    if node.parent is not None and node.parent.type == "template_declaration":
        node = node.parent
    found = []
    sibling = node.prev_named_sibling
    while sibling is not None and sibling.type in _COMMENTS | {"attribute_item"}:
        if sibling.type in types:
            found.append(sibling)
        sibling = sibling.prev_named_sibling
    return found[::-1]


def _child(node: Node, kind: str) -> Node | None:
    return next((child for child in node.children if child.type == kind), None)


def _first(node: Node | None, kind: str) -> str:
    nodes = walk(node) if node is not None else iter(())
    return next((text_of(child) for child in nodes if child.type == kind), "")


def _last(name: str) -> str:
    return name.rsplit("::", 1)[-1]
