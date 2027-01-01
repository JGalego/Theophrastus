"""What the C and C++ engines share: the vocabulary, the workspace and counterexample replay."""

import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from theophrastus.analysis import Unit, language_of, parse, text_of, walk
from theophrastus.domain import Assumption, Counterexample, Evidence, Language
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.harness import ENTRY
from theophrastus.engines.signature import signature_of
from theophrastus.sandbox import Sandbox

HEADER = "theophrastus.h"
SPECIFICATION = "specification"
"""The name under which diagnostics refer to lines of the specification."""

_HARNESS = "theophrastus_harness"
_REPRODUCER = "reproducer"
_PRECONDITION_UNMET = 3
_VIOLATION = re.compile(
    r"^violated: |runtime error: |ERROR: \w+Sanitizer: |Assertion .+ failed", re.M
)
# The address sanitizer does not start on an emulated processor.
_SANITIZERS = ("address,undefined", "undefined")
_DIRECTIVE = re.compile(r"^\s*//\s*([a-z-]+)\s*:\s*([\w ,-]+?)\s*$", re.MULTILINE)
_INPUT = re.compile(r"\bINPUT(?:_ARRAY)?\([^(),]+,\s*(\w+)")
_UNINITIALISED = """#define INPUT(type, name) type name
#define INPUT_ARRAY(type, name, size) type name[size]"""
"""Declares inputs for an engine that lets a variable without a value hold every value."""
_VOCABULARY = """#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
{inputs}
#define REQUIRE(condition, reason) {assume}(condition)
#define BOUND(condition, reason) {assume}(condition)
#define CHECK(condition, claim) {check}
"""
_REPLAY_VOCABULARY = f"""#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define INPUT(type, name) type name = INPUT_##name
#define INPUT_ARRAY(type, name, size) type name[size] = INPUT_##name
#define REQUIRE(condition, reason) \\
    do {{ if (!(condition)) {{ puts("unmet: " reason); exit({_PRECONDITION_UNMET}); }} }} while (0)
#define BOUND(condition, reason) REQUIRE(condition, reason)
#define CHECK(condition, claim) \\
    do {{ if (!(condition)) {{ puts("violated: " claim); exit(1); }} }} while (0)
"""

_ARRAY_SIZE = 4

PLATFORM = Assumption(
    kind="model",
    condition="64-bit little-endian Linux with a 32-bit int and a 64-bit long",
    reason="Engine default",
)


@dataclass(frozen=True)
class Workspace:
    files: dict[str, str]
    added: dict[str, str]
    units: list[str]
    includes: list[str]
    entry: str

    @property
    def arguments(self) -> str:
        """The translation units, include paths and entry point, quoted for a shell."""
        units = map(_operand, self.units)
        return shlex.join([*units, *self.includes, "--function", self.entry])


def vocabulary(assume: str, check: str, inputs: str = _UNINITIALISED) -> str:
    return _VOCABULARY.format(assume=assume, check=check, inputs=inputs)


def directives(specification: str) -> dict[str, str]:
    """Reads options such as `// unwind: 9` from the specification."""
    return dict(_DIRECTIVE.findall(specification))


def outline(unit: Unit) -> str:
    """Declares the inputs of a function and calls it, or gives up on an unusual signature."""
    signature = signature_of(unit)
    if "::" in unit.name or any(p.form == "other" for p in signature.parameters):
        return ""
    lines, arguments, array = [], [], ""
    for parameter in signature.parameters:
        kind, name = parameter.kind, parameter.name
        if parameter.form == "pointer" and (parameter.is_number or kind == "void"):
            element = "unsigned char" if kind == "void" else kind
            lines.append(f"INPUT_ARRAY({element}, {name}, {_ARRAY_SIZE});")
            arguments.append(name)
            array = name
            continue
        lines.append(f"INPUT({kind}, {name});")
        if parameter.form != "value" and not parameter.constant:
            lines.append(f"{kind} old_{name} = {name};")
        if array and parameter.is_number:
            limit = f"0 <= {name} && {name} <= {_ARRAY_SIZE}"
            lines.append(f'BOUND({limit}, "{array} has {_ARRAY_SIZE} elements");')
        arguments.append(f"&{name}" if parameter.form == "pointer" else name)
        array = ""
    call = f"{unit.name}({', '.join(arguments)});"
    returned = signature.returned
    lines.append(call if returned == "void" else f"{returned} result = {call}")
    lines.append('CHECK(/* the property */, "the property in words");')
    body = "".join(f"    {line}\n" for line in lines)
    return f"void harness(void) {{\n{body}}}"


def check_lines(task: Task) -> list[int]:
    """Returns the lines of the specification that check something."""
    return [
        node.start_point.row + 1
        for node in walk(parse(task.specification, task.unit.language))
        if node.type == "call_expression"
        and text_of(node.child_by_field_name("function")) == "CHECK"
    ]


def prepare(task: Task, header: str) -> Workspace:
    """Places the specification next to the unmodified sources and links only what it needs."""
    unit = task.unit
    if not task.specification:
        units = [unit.path, *_linked(task)]
        return Workspace(dict(task.sources), {}, units, _includes(task.sources), unit.name)
    harness = _HARNESS + PurePosixPath(unit.path).suffix.replace("h", "c")
    added = {
        HEADER: header,
        harness: f'#include "{unit.path}"\n#include "{HEADER}"\n'
        f'#line 1 "{SPECIFICATION}"\n{task.specification}\n',
    }
    units = [harness, *_linked(task)]
    return Workspace({**task.sources, **added}, added, units, _includes(task.sources), ENTRY)


async def replay(
    task: Task, evidence: Evidence, values: Mapping[str, str], sandbox: Sandbox, image: str
) -> Evidence:
    """Compiles the sources with the counterexample as input and attaches a confirmed reproducer."""
    if evidence.counterexample is None or not task.specification:
        return evidence
    task.report("Running the compiled code with the counterexample")
    unit = task.unit
    cpp = unit.language is Language.CPP
    path = f"{_REPRODUCER}.{'cpp' if cpp else 'c'}"
    # The trace omits inputs that do not matter to the violation, so any value will do for them.
    inputs = dict.fromkeys(_INPUT.findall(task.specification), "{0}") | dict(values)
    defines = "".join(f"#define INPUT_{name} {value}\n" for name, value in inputs.items())
    sources = shlex.join([path, *map(_operand, _linked(task)), *_includes(task.sources)])
    for sanitizers in _SANITIZERS:
        compiler = "g++" if cpp else "gcc"
        build = f"{compiler} -g -fsanitize={sanitizers} {sources} -o {_REPRODUCER}"
        program = (
            f"// Reproduces: {evidence.counterexample.violated}\n"
            f"// Build next to the sources: {build}\n"
            f'#include "{unit.path}"\n{_REPLAY_VOCABULARY}{defines}'
            f'#line 1 "{SPECIFICATION}"\n{task.specification}\n'
            f"int main(void) {{\n    {ENTRY}();\n    return 0;\n}}\n"
        )
        script = f"{build} -fno-sanitize-recover=all -w || exit 0\n./{_REPRODUCER}"
        execution = await sandbox.run(image, {**task.sources, path: program}, script, task.timeout)
        if execution.status in (0, _PRECONDITION_UNMET) or execution.timed_out:
            return evidence
        log = f"{execution.stdout}{execution.stderr}"
        if _VIOLATION.search(log):
            break
    else:
        return evidence
    return evidence.model_copy(
        update={
            "artifacts": {**evidence.artifacts, path: program, f"{_REPRODUCER}.log": log},
            "counterexample": Counterexample(
                **evidence.counterexample.model_dump(exclude={"replayed"}), replayed=True
            ),
        }
    )


def _linked(task: Task) -> list[str]:
    """Returns the other source files that define functions the target reaches."""
    own = {unit.name for unit in task.code.units if unit.path == task.unit.path}
    reached = [
        unit
        for unit in task.code.dependencies(task.unit)
        if unit.name not in own and not _is_header(unit.path)
    ]
    for unit in reached:
        places = sorted({other.path for other in reached if other.name == unit.name})
        if len(places) > 1:
            raise SpecificationError(
                f"{unit.name} is defined in {' and '.join(places)}, and nothing tells which of "
                f"them {task.unit.name} calls."
            )
    return list(dict.fromkeys(unit.path for unit in reached))


def _operand(path: str) -> str:
    """Keeps a command from reading a path that starts with a dash as an option."""
    return f"./{path}" if path.startswith("-") else path


def _includes(sources: Mapping[str, str]) -> list[str]:
    folders = {str(PurePosixPath(path).parent) for path in sources if _is_header(path)}
    return [f"-I{folder}" for folder in sorted({".", *folders})]


def _is_header(path: str) -> bool:
    is_c = language_of(path) in (Language.C, Language.CPP)
    return is_c and PurePosixPath(path).suffix.startswith(".h")
