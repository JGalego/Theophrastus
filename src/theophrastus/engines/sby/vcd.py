"""Reads the waveforms SymbiYosys writes."""

import re

from theophrastus.domain import Step

_VARIABLE = re.compile(r"\$var\s+\w+\s+(\d+)\s+(\S+)\s+([a-zA-Z]\S*).*\$end")
_PERIOD = 10
"""The time units SymbiYosys puts between two clock cycles."""


def read_cycles(text: str, module: str) -> list[Step]:
    """Returns the value of every signal of `module` in each clock cycle."""
    names: dict[str, tuple[str, int]] = {}
    scopes: list[str] = []
    header, _, body = text.partition("$enddefinitions $end")
    for line in header.splitlines():
        if line.startswith("$scope"):
            scopes.append(line.split()[2])
        elif line.startswith("$upscope"):
            scopes.pop()
        elif scopes == [module] and (match := _VARIABLE.match(line)):
            names[match[2]] = match[3], int(match[1])
    values: dict[str, str] = {}
    steps: list[Step] = []
    for line in body.splitlines():
        if line.startswith("#"):
            time = int(line[1:])
            if time % _PERIOD == 0:
                steps.append(Step(label=f"Cycle {time // _PERIOD}", values={}))
            continue
        value, _, code = (
            line[1:].partition(" ") if line.startswith("b") else (line[:1], "", line[1:])
        )
        if code in names:
            name, width = names[code]
            values[name] = _render(value, width)
            if steps:
                steps[-1].values.update(dict(sorted(values.items())))
    # The last time stamp only marks the end of the trace.
    return [step for step in steps if step.values]


def _render(bits: str, width: int) -> str:
    if not set(bits) <= {"0", "1"}:
        return "x"
    return bits if width == 1 else str(int(bits, 2))
