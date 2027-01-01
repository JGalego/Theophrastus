"""Runs CBMC where there is no C compiler, which it needs only to read the source files."""

import io
import json
import re
import shlex
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any, override

from pcpp import Preprocessor  # type: ignore[import-untyped]

from theophrastus.browser.webassembly import WebAssembly
from theophrastus.domain import Language
from theophrastus.engines.c_family import SPECIFICATION
from theophrastus.engines.cbmc import Cbmc
from theophrastus.sandbox import Execution

_HEADERS = Path(__file__).parent / "headers"
_COMMAND = re.compile(r"^cbmc (.+) > /tmp/out/(\S+)$", re.MULTILINE)
_PLATFORM = ["--arch", "x86_64", "--os", "linux"]
# What a compiler defines there. None says that it is GCC, whose extensions CBMC does not all read.
_MACROS = (
    "__x86_64__ 1",
    "__x86_64 1",
    "__amd64__ 1",
    "__amd64 1",
    "__linux__ 1",
    "__linux 1",
    "__unix__ 1",
    "__unix 1",
    "__LP64__ 1",
    "_LP64 1",
    "__CHAR_BIT__ 8",
    "__SIZEOF_INT__ 4",
    "__SIZEOF_LONG__ 8",
    "__SIZEOF_POINTER__ 8",
    "__ORDER_LITTLE_ENDIAN__ 1234",
    "__ORDER_BIG_ENDIAN__ 4321",
    "__BYTE_ORDER__ __ORDER_LITTLE_ENDIAN__",
    "__STDC__ 1",
)
_PREPROCESSED = {".c": ".i", ".cc": ".ii", ".cpp": ".ii", ".cxx": ".ii"}
_SPECIFICATION_LINE = f'#line 1 "{SPECIFICATION}"\n'


class BrowserCbmc(Cbmc):
    languages = frozenset({Language.C, Language.CPP})
    strengths = (
        "C functions and simple C++. Memory safety, undefined behaviour and functional "
        "properties. Covers every input of loop-free code and of loops with a fixed limit. "
        "Otherwise bounded."
    )
    image = "cbmc.wasm"
    directory = _HEADERS.parent.parent / "engines/cbmc"


class CbmcModule(WebAssembly):
    program = "cbmc"

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        commands = _COMMAND.findall(script)
        if not commands:
            # The script would compile a counterexample and run it.
            return Execution(0, {"stdout": "", "stderr": ""}, 0, timed_out=False)
        calls = {}
        sources = {}
        try:
            for command, output in commands:
                calls[output] = [*_PLATFORM]
                for argument in shlex.split(command):
                    path = PurePosixPath(argument)
                    if path.suffix in _PREPROCESSED:
                        path = path.with_suffix(_PREPROCESSED[path.suffix])
                        sources[str(path)] = preprocess(files, argument)
                    if not argument.startswith("-I"):
                        calls[output].append(str(path))
        except PreprocessorError as error:
            return Execution(1, {"stdout": "", "stderr": str(error)}, 0, timed_out=False)
        return await super().run(image, sources, json.dumps(calls), seconds)


class PreprocessorError(Exception):
    pass


def preprocess(files: Mapping[str, str], path: str) -> str:
    """Resolves the directives of a source file, including those of the files it includes."""
    source, _, specification = files[path].partition(_SPECIFICATION_LINE)
    if specification:
        # As a file of its own, the specification keeps its line numbers.
        files = {**files, SPECIFICATION: specification}
        source += f'#include "{SPECIFICATION}"\n'
    preprocessor = _Preprocessor(files)
    is_c = PurePosixPath(path).suffix == ".c"
    for macro in (*_MACROS, "__STDC_VERSION__ 201112L" if is_c else "__cplusplus 201703L"):
        preprocessor.define(macro)
    output = io.StringIO()
    preprocessor.parse(source, path)
    preprocessor.write(output)
    return output.getvalue()


class _Preprocessor(Preprocessor):  # type: ignore[misc]
    def __init__(self, files: Mapping[str, str]) -> None:
        super().__init__()
        self._files = files
        folders = {str(PurePosixPath(file).parent) for file in files}
        for folder in sorted(folders):
            self.add_path(folder)

    @override
    def on_file_open(self, is_system_include: bool, includepath: str) -> io.StringIO:
        path = Path(includepath).relative_to(Path.cwd())
        if path.as_posix() in self._files:
            return io.StringIO(self._files[path.as_posix()])
        # The headers of C have a second name in C++, such as `cstring`.
        second = _HEADERS / f"{path.name.removeprefix('c')}.h"
        header = _HEADERS / path.name
        return io.StringIO((header if header.exists() else second).read_text(encoding="utf-8"))

    @override
    def on_include_not_found(
        self, is_malformed: bool, is_system_include: bool, curdir: str, includepath: str
    ) -> None:
        raise PreprocessorError(f"The playground has no header {includepath}.")

    @override
    def on_error(self, file: str, line: int, msg: str) -> None:
        raise PreprocessorError(f"{file}:{line}: {msg}")

    @override
    def on_directive_unknown(self, directive: Any, *arguments: Any) -> Any:
        if directive.value == "error":
            message = "".join(token.value for token in arguments[0])
            self.on_error(directive.source, directive.lineno, message)
        return super().on_directive_unknown(directive, *arguments)
