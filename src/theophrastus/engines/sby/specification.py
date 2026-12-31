"""Puts a specification into a Verilog design and rejects one that would change the design."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from tree_sitter import Node

from theophrastus.analysis import Unit, language_of, parse, text_of, walk
from theophrastus.domain import Assumption, Language, Location
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.c_family import SPECIFICATION

_CLOCK = re.compile(r"@\s*\(\s*((?:pos|neg)edge\s+\w+)")
_RESET = re.compile(r"(?:\w*_)?a?(n)?(?:rst|reset)(_?n)?(?:_?i|_in)?", re.IGNORECASE)
_WRAPPER = "module theophrastus_specification;\n"
_DECLARATIONS = {"net_decl_assignment", "variable_decl_assignment", "param_assignment"}
_LVALUES = {"net_lvalue", "variable_lvalue"}
_FORBIDDEN = {
    "bind_directive": "bind other modules",
    "module_instantiation": "instantiate modules",
    "parameter_override": "override parameters",
}
_FUNCTIONS = {
    "$allconst",
    "$allseq",
    "$anyconst",
    "$anyseq",
    "$bits",
    "$changed",
    "$clog2",
    "$countones",
    "$fell",
    "$initstate",
    "$onehot",
    "$onehot0",
    "$past",
    "$rose",
    "$signed",
    "$stable",
    "$unsigned",
}
_COMMENT = re.compile(r"//\s*(.+?)\s*$")
_PLACE = re.compile(r"^(.+?):(\d+)\.")


@dataclass(frozen=True)
class Design:
    """The sources with the specification inserted at the end of the target module."""

    files: dict[str, str]
    path: str
    first: int
    """The line of the merged file on which the specification starts."""
    length: int

    def location(self, place: str) -> Location | None:
        """Maps a position in the merged design back to the file the user knows."""
        match = _PLACE.match(place)
        if match is None:
            return None
        path, line = match[1].removeprefix("src/"), int(match[2])
        if path != self.path or line < self.first or not self.length:
            return Location(path=path, line=line)
        if line < self.first + self.length:
            return Location(path=SPECIFICATION, line=line - self.first + 1)
        return Location(path=path, line=line - self.length)

    def merged_line(self, location: Location | None) -> int:
        """The inverse of `location`."""
        if location is None:
            return 0
        if location.path == SPECIFICATION:
            return location.line + self.first - 1
        return location.line

    def statement(self, location: Location | None) -> str:
        """Returns the source line of a check, which says more than its generated name."""
        if location is None:
            return ""
        path = self.path if location.path == SPECIFICATION else location.path
        lines = self.files.get(path, "").splitlines()
        line = self.merged_line(location)
        return lines[line - 1].strip().removesuffix(";") if 0 < line <= len(lines) else ""

    def assert_lines(self) -> list[int]:
        """Returns the lines of the specification that hold an assertion."""
        if not self.length:
            return []
        lines = self.files[self.path].splitlines()[self.first - 1 :][: self.length - 1]
        root = parse(_WRAPPER + "\n".join(lines) + "\nendmodule", Language.VERILOG)
        return sorted({node.start_point.row for node in walk(root) if node.type == "assert"})


def insert(task: Task) -> Design:
    unit = task.unit
    text = task.sources[unit.path]
    if not task.specification:
        return Design(dict(task.sources), unit.path, 0, 0)
    _audit(task.specification, unit)
    lines = text.splitlines()
    end = unit.end_line - 1
    before, _, after = lines[end].rpartition("endmodule")
    added = task.specification.splitlines()
    merged = [*lines[:end], before, *added, f"endmodule{after}", *lines[end + 1 :]]
    files = {**task.sources, unit.path: "\n".join(merged) + "\n"}
    return Design(files, unit.path, end + 2, len(added) + 1)


def outline(unit: Unit) -> str:
    """Tracks the first cycle and assumes a reset there if the names of the ports reveal one."""
    clock = _CLOCK.search(unit.text)
    if clock is None:
        return "always @* assert (/* the property */);"
    resets = sorted(filter(None, map(_RESET.fullmatch, _inputs(unit))), key=lambda m: m[0])
    lines = ["started <= 1;"]
    if resets:
        inactive = "!" if any(resets[0].groups()) else ""
        lines.append(f"if (!started) assume ({inactive}{resets[0][0]}); // starts in reset")
    lines.append("if (started) assert (/* the property */);")
    body = "".join(f"    {line}\n" for line in lines)
    return f"reg started = 0;\nalways @({clock[1]}) begin\n{body}end"


def _audit(specification: str, unit: Unit) -> None:
    """Rejects anything that could change the design instead of observing it."""
    root = parse(f"{_WRAPPER}{specification}\nendmodule", Language.VERILOG)
    declared = _declared(root)
    known = _identifiers(parse(unit.text, Language.VERILOG))
    if clash := sorted(declared & known):
        raise SpecificationError(
            f"The module already has {', '.join(clash)}. Read signals of the module directly, do "
            "not repeat its code, and choose other names for signals of your own."
        )
    for node in walk(root):
        if node.type in _FORBIDDEN:
            raise SpecificationError(f"A specification must not {_FORBIDDEN[node.type]}.")
        if node.type in _LVALUES and not any(child.type in _LVALUES for child in node.children):
            name = next((text_of(n) for n in walk(node) if n.type == "simple_identifier"), "")
            if name not in declared:
                raise SpecificationError(f"A specification must not drive `{name}`.")
        if node.type == "system_tf_identifier" and text_of(node) not in _FUNCTIONS:
            raise SpecificationError(f"`{text_of(node)}` is not allowed in a specification.")
    if not any(node.type == "assert" for node in walk(root)):
        raise SpecificationError("A specification needs at least one `assert`.")
    inputs = _inputs(unit) | _symbolic(root)
    for assume in _assumes(root):
        if not inputs & _identifiers(assume):
            condition = " ".join(text_of(assume).split())
            raise SpecificationError(f"An assumption must constrain an input: {condition}")


def assumptions_of(task: Task) -> Iterator[Assumption]:
    texts = [(unit.text, "In the sources") for unit in [task.unit, *_modules(task)]]
    if task.specification:
        wrapped = f"{_WRAPPER}{task.specification}\nendmodule"
        texts.append((wrapped, "Stated by the specification"))
    for text, origin in texts:
        lines = text.splitlines()
        for assume in _assumes(parse(text, Language.VERILOG)):
            comment = _COMMENT.search(lines[assume.end_point.row])
            yield Assumption(
                kind="precondition",
                condition=_guarded(assume),
                reason=comment[1] if comment else origin,
            )
    parameters = [
        text_of(node)
        for node in walk(parse(task.unit.text, Language.VERILOG))
        if node.type == "param_assignment"
        and node.parent is not None
        and node.parent.parent is not None
        and node.parent.parent.type == "parameter_declaration"
    ]
    if parameters:
        condition = f"Parameters keep their default values: {', '.join(parameters)}"
        yield Assumption(kind="bound", condition=condition, reason="Other values not examined")


def _assumes(root: Node) -> Iterator[Node]:
    kinds = {"simple_immediate_assume_statement", "assume_property_statement"}
    return (node for node in walk(root) if node.type in kinds)


def _guarded(assume: Node) -> str:
    """Writes an assumption together with the conditions under which it applies."""
    text = " ".join(text_of(assume).split())
    condition = _bare(re.sub(r"^assume\s*(?:property\s*)?|;$", "", text))
    guards = []
    child, parent = assume, assume.parent
    while parent is not None:
        if parent.type == "conditional_statement":
            predicate = next((n for n in parent.children if n.type == "cond_predicate"), None)
            branches = [n for n in parent.children if n.type == "statement_or_null"]
            negated = child in branches[1:]
            guard = _bare(text_of(predicate))
            guards.append(f"not ({guard})" if negated else guard)
        child, parent = parent, parent.parent
    return f"{condition} when {' and '.join(reversed(guards))}" if guards else condition


def _bare(expression: str) -> str:
    """Removes parentheses around a whole expression that has no others."""
    match = re.fullmatch(r"\(([^()]*)\)", expression)
    return match[1] if match else expression


def _declared(root: Node) -> set[str]:
    nodes = (node for node in walk(root) if node.type in _DECLARATIONS)
    return {text_of(name) for node in nodes for name in node.children[:1]}


def _symbolic(root: Node) -> set[str]:
    """Returns the specification's own variables that a solver may choose freely."""
    return {
        name
        for node in walk(root)
        if node.type in ("data_declaration", "package_or_generate_item_declaration")
        and re.search(r"\(\*\s*any(?:const|seq)\s*\*\)", _with_attributes(node))
        for name in _declared(node)
    }


def _with_attributes(node: Node) -> str:
    before = node.prev_named_sibling
    return (text_of(before) if before and before.type == "attribute_instance" else "") + text_of(
        node
    )


def _inputs(unit: Unit) -> set[str]:
    names, direction = set(), ""
    for node in walk(parse(unit.text, Language.VERILOG)):
        if node.type == "ansi_port_declaration":
            stated = next((text_of(n) for n in walk(node) if n.type == "port_direction"), "")
            direction = stated or direction
            name = node.child_by_field_name("port_name")
            if direction != "output" and name is not None:
                names.add(text_of(name))
        elif node.type == "input_declaration":
            names |= _identifiers(node)
    return names


def _identifiers(root: Node) -> set[str]:
    return {text_of(node) for node in walk(root) if node.type == "simple_identifier"}


def _modules(task: Task) -> list[Unit]:
    return task.code.dependencies(task.unit)


def files_of(task: Task) -> list[str]:
    """Returns the files that define the modules in use, and every header."""
    headers = [
        path
        for path in task.sources
        if language_of(path) is Language.VERILOG and path.endswith(("vh", "svh"))
    ]
    return [*headers, *dict.fromkeys(u.path for u in [task.unit, *_modules(task)])]


def folders_of(paths: Iterable[str]) -> list[str]:
    return sorted({str(PurePosixPath(path).parent) for path in paths})


def clock_edges(netlist: dict[str, Any]) -> set[tuple[object, ...]]:
    """Returns the clocks in a flattened netlist, each with the edge that registers react to.

    An engine that treats several of them as one would prove properties that do not hold.
    """
    return {
        (*cell["connections"]["CLK"], int(cell["parameters"]["CLK_POLARITY"], 2) != 0)
        for module in netlist["modules"].values()
        for cell in module["cells"].values()
        if "CLK" in cell["connections"]
    }
