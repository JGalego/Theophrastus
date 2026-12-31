"""Expands the directives in the library of CBMC, for which it would start GCC whenever it runs.

The library says what functions such as `malloc` do. CBMC reports those that are left out here as
undefined.
"""

import re
import subprocess
from pathlib import Path

KEPT = {"ansi-c/library/errno.c", "ansi-c/library/stdlib.c", "ansi-c/library/string.c"}
KEPT |= {"cpp/library/new.c"}
# The values are the defaults of CBMC, where `malloc` may fail.
PROLOGUE = """
#define __CPROVER_malloc_failure_mode 1
#define __CPROVER_malloc_failure_mode_return_null 1
#define __CPROVER_malloc_failure_mode_assert_then_assume 2
#define __CPROVER_malloc_may_fail 1
#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
"""


def main() -> None:
    for path in Path().glob("*/library/*.c"):
        text = path.read_text(encoding="utf-8") if str(path) in KEPT else ""
        _, *parts = re.split(r"^(/\* FUNCTION: (\S+) \*/\n)", text, flags=re.MULTILINE)
        functions = zip(parts[::3], parts[1::3], parts[2::3], strict=True)
        expanded = [heading + expand(name, body) for heading, name, body in functions]
        path.write_text("".join(expanded), encoding="utf-8")


def expand(name: str, body: str) -> str:
    place = f'1 "<builtin-library-{name}>"\n'
    source = f"{PROLOGUE}#line {place}{body}"
    command = ["gcc", "-E", "-D__CPROVER__", "-std=gnu17", "-"]
    output = subprocess.check_output(command, input=source, text=True)
    return output.partition(f"# {place}")[2]


if __name__ == "__main__":
    main()
