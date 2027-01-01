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
    "restrict_property_statement": "use `restrict`, which assumes without saying so",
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
_ASSUMES = {
    "simple_immediate_assume_statement",
    "deferred_immediate_assume_statement",
    "assume_property_statement",
}
_ASSUMED = {"$assume", "$fair"}
_COMMENT = re.compile(r"//\s*(.+?)\s*$")
_PLACE = re.compile(r"^(.+?):(\d+)\.(\d+)(?:-(\d+)\.\d+)?")
_RANGE = re.compile(r"^(.+?):(\d+)\.(\d+)-(\d+)\.(\d+)$")
_BLANK = re.compile(rb"(?:\s+|//[^\n]*|/\*.*?\*/)*", re.DOTALL)
_PATH = re.compile(r"[\w.][\w./+-]*")


@dataclass(frozen=True)
class Design:
    """The sources with the specification inserted at the end of the target module."""

    files: dict[str, str]
    path: str
    first: int
    """The line of the merged file on which the specification starts."""
    length: int

    def location(self, place: str) -> Location | None:
        """Maps a position in the merged design back to the file the user knows.

        Yosys lets a statement of the module begin where the one before it ends, so the position
        first moves on to what is written there.
        """
        match = _PLACE.match(place)
        if match is None:
            return None
        path, line = match[1], self._written(match[1], int(match[2]), int(match[3]))
        # Nothing begins after its end, whatever a macro did to the columns.
        line = min(line, int(match[4] or line))
        if path != self.path or line < self.first or not self.length:
            return Location(path=path, line=line)
        if line < self.first + self.length:
            return Location(path=SPECIFICATION, line=line - self.first + 1)
        return Location(path=path, line=line - self.length)

    def _written(self, path: str, line: int, column: int) -> int:
        """Returns the line of the first token at or after a position.

        Yosys counts bytes, and counts them after it has expanded the macros of a line, which can
        put a column beyond the end of the line in the file.
        """
        text = self.files.get(path, "").encode()
        rows = text.split(b"\n")
        if line > len(rows):
            return line
        within = min(column - 1, len(rows[line - 1]))
        offset = sum(len(row) + 1 for row in rows[: line - 1]) + within
        blank = _BLANK.match(text, offset)
        return line + text.count(b"\n", offset, blank.end() if blank else offset)

    def holds(self, place: str, location: Location, column: int) -> bool:
        """Tells whether a range that Yosys names holds a position in a file the user knows.

        What the statement before it contains comes before the range, even on the same line.
        """
        path = self.path if location.path == SPECIFICATION else location.path
        position = (self.merged_line(location), column)
        ranges = filter(None, map(_RANGE.match, place.split("|")))
        return any(
            match[1] == path
            and (int(match[2]), int(match[3])) <= position <= (int(match[4]), int(match[5]))
            for match in ranges
        )

    def merged_line(self, location: Location | None) -> int:
        """The inverse of `location`."""
        if location is None:
            return 0
        if location.path == SPECIFICATION:
            return location.line + self.first - 1
        moved = location.path == self.path and location.line >= self.first
        return location.line + self.length if moved else location.line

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
        return sorted({line for line, _ in self.asserts()})

    def asserts(self) -> list[tuple[int, int]]:
        """Returns the line and the column at which each assertion of the specification begins."""
        if not self.length:
            return []
        lines = self.files[self.path].splitlines()[self.first - 1 :][: self.length - 1]
        root = parse(_WRAPPER + "\n".join(lines) + "\nendmodule", Language.VERILOG)
        return sorted(
            (node.start_point.row, node.start_point.column + 1)
            for node in walk(root)
            if node.type == "assert"
        )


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
    """Rejects anything that could change the design instead of observing it, and anything that
    keeps the rules below from seeing what the specification says."""
    root = parse(f"{_WRAPPER}{specification}\nendmodule", Language.VERILOG)
    if broken := next((n for n in walk(root) if n.type == "ERROR" or n.is_missing), None):
        line = max(broken.start_point.row, 1)
        raise SpecificationError(f"Line {line} of the specification is not valid Verilog.")
    if len(root.named_children) != 1:
        raise SpecificationError("A specification must not end the module or begin another.")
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
        if node.child_count == 0 and text_of(node).startswith("`"):
            # A macro can spell `assume` in a way that only the engine reads.
            raise SpecificationError("A specification must not use macros or directives.")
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


def unaudited(task: Task, design: Design, netlist: dict[str, Any]) -> Iterator[Assumption]:
    """Yields the assumptions of the synthesised design that reading its text does not find.

    A macro or a header can state one where no rule above looks. One that comes from the
    specification after all cannot have been audited, so it is an error.
    """
    stated = list(_stated(task))
    cells = [
        (cell["attributes"].get("src") or name, cell)
        for module in netlist["modules"].values()
        for name, cell in module["cells"].items()
    ]
    places = dict.fromkeys(
        place
        for place, cell in cells
        if cell["type"] in _ASSUMED or cell["parameters"].get("FLAVOR") in ("assume", "fair")
    )
    for place in places:
        if any(design.holds(place, location, column) for location, column in stated):
            continue
        location = design.location(place)
        if location is not None and location.path == SPECIFICATION:
            raise SpecificationError(
                f"Line {location.line} of the specification assumes something in a way that "
                "cannot be audited."
            )
        where = f"{location.path}:{location.line}" if location else place
        yield Assumption(
            kind="precondition",
            condition=design.statement(location) or where,
            reason=f"In the sources at {where}",
        )


def _stated(task: Task) -> Iterator[tuple[Location, int]]:
    """Yields where the text of the design and of the specification begins an assumption."""
    units = [task.unit, *_modules(task)]
    for path in dict.fromkeys(unit.path for unit in units):
        for node in _assumes(parse(task.sources[path], Language.VERILOG)):
            line = node.start_point.row + 1
            if any(u.path == path and u.line <= line <= u.end_line for u in units):
                yield Location(path=path, line=line), node.start_point.column + 1
    if task.specification:
        wrapped = f"{_WRAPPER}{task.specification}\nendmodule"
        for node in _assumes(parse(wrapped, Language.VERILOG)):
            place = Location(path=SPECIFICATION, line=node.start_point.row)
            yield place, node.start_point.column + 1


def _assumes(root: Node) -> Iterator[Node]:
    return (node for node in walk(root) if node.type in _ASSUMES)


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


def unreadable(paths: Iterable[str]) -> str | None:
    """Returns a path that a script of Yosys or a list of files of SymbiYosys cannot name.

    Neither has a way to quote a space, and both give a meaning to other characters.
    """
    return next((path for path in paths if not _PATH.fullmatch(path)), None)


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
