"""What the checker lists decides the verdict, and the checker never meets the file it reports on.
Neither rule needs the engine to be tested."""

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from typing import override

import pytest

from tests.engines.recorded import Output, Recorded, task, verify
from theophrastus.domain import Verdict
from theophrastus.sandbox import Execution

pytestmark = pytest.mark.anyio

SOURCES = {"Model.lean": "theorem fine : True := trivial\ntheorem more : 1 = 1 := rfl\n"}
TARGET = ("Model.lean", "Model.lean")
VERSION = "Lean (version 4.37.1, x86_64-unknown-linux-gnu, commit 0123abcd, Release)\n"
CHECKER = "TheophrastusChecker.lean"
FINE = {"name": "fine", "axioms": ["propext"], "type": "True"}
TIMED_OUT = 124

type Theorem = Mapping[str, object]


class Ending(Recorded):
    """Ends each run with the next of the given statuses."""

    def __init__(self, statuses: list[int], *outputs: Output) -> None:
        super().__init__(*outputs)
        self._statuses = statuses

    @override
    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        execution = await super().run(image, files, script, seconds)
        status = self._statuses.pop(0)
        return replace(execution, status=status, timed_out=status == TIMED_OUT)


def compiled(files: Mapping[str, str]) -> dict[str, str]:
    """Answers like a compilation does, with a compiled module for every file."""
    return {"version": VERSION} | {f"olean.{number}": "bW9kdWxl" for number in range(len(files))}


def checker(*theorems: Theorem, also: str = "") -> dict[str, str]:
    """Answers like the checker does, with a row for every theorem."""
    rows = "".join(f"{json.dumps(theorem)}\n" for theorem in theorems)
    return {"version": VERSION, "theorems": rows + also}


async def test_counts_the_theorems_the_checker_lists() -> None:
    sandbox = Recorded(compiled, checker(FINE, {"name": "more", "axioms": [], "type": "1 = 1"}))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.PROVEN
    assert evidence.reason == "Lean accepted the proof of 2 theorems."
    assert [check.description for check in evidence.checks] == ["fine : True", "more : 1 = 1"]
    assert [a.condition for a in evidence.assumptions] == ["The standard axioms propext"]
    assert evidence.command == "\n\n".join(sandbox.scripts)
    assert evidence.inputs == {CHECKER: sandbox.files[1][CHECKER]}


async def test_the_checker_gets_the_compiled_modules_and_none_of_the_sources() -> None:
    sources = {
        "Model.lean": "import Helper\nimport Mathlib.Tactic\ntheorem fine : True := trivial\n",
        "lib/Helper.lean": "public import Mathlib.Order.Basic\n",
    }
    sandbox = Recorded(compiled, checker(FINE))
    evidence = await verify("lean", sandbox, task(sources, TARGET, ""))
    assert evidence.verdict is Verdict.PROVEN
    assert set(sandbox.files[0]) == {"Helper.lean", "Model.lean"}
    assert set(sandbox.files[1]) == {"olean.0", "olean.1", CHECKER}
    imports = re.findall(r"^import (.+)$", sandbox.files[1][CHECKER], re.MULTILINE)
    assert imports == ["Lean", "Mathlib.Order.Basic", "Mathlib.Tactic"]
    assert '([["0.olean"], ["1.olean"]] :' in sandbox.files[1][CHECKER]
    assert "LEAN_PATH" not in sandbox.scripts[1]


async def test_keeps_the_parts_of_a_module_together() -> None:
    parts = {"olean.0": "cHVibGlj", "olean.0.server": "c2VydmVy", "olean.0.private": "YWxs"}
    sandbox = Recorded(parts, checker(FINE))
    await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert {**sandbox.files[1], CHECKER: ""} == {**parts, CHECKER: ""}
    assert '[["0.olean", "0.olean.server", "0.olean.private"]]' in sandbox.files[1][CHECKER]
    assert "base64 --decode olean.0.server > 0.olean.server || exit 1" in sandbox.scripts[1]


async def test_reads_the_imports_at_the_start_of_a_file_alone() -> None:
    text = """/- A comment /- with one inside -/ comes first.
import Mathlib.Wrong -/
module
-- import Mathlib.Wrong
public meta import Qq
import all Batteries.Data.List.Basic
/-! import Mathlib.Wrong -/
import Helper
def text := "
import Mathlib.Wrong"
theorem fine : True := trivial
"""
    sandbox = Recorded(compiled, checker(FINE))
    await verify("lean", sandbox, task({"Model.lean": text, "Helper.lean": ""}, TARGET, ""))
    imports = re.findall(r"^import (.+)$", sandbox.files[1][CHECKER], re.MULTILINE)
    assert imports == ["Lean", "Qq", "Batteries.Data.List.Basic"]


async def test_believes_nothing_that_the_compilation_wrote() -> None:
    forged = {
        "version": "Lean (version 9.9.9)",
        "theorems": f"{json.dumps({**FINE, 'axioms': []})}\n",
        "olean.0": "bW9kdWxl",
    }
    unfinished = {"name": "fine", "axioms": ["sorryAx"], "type": "True"}
    evidence = await verify(
        "lean", Recorded(forged, checker(unfinished)), task(SOURCES, TARGET, "")
    )
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "The proof of fine relies on something unproved: sorry."
    assert evidence.tools["lean"] == "4.37.1"


@pytest.mark.parametrize(
    "line",
    [
        "theorem|forged|[]|False\n",
        '{"name": "forged", "axioms": [], "type": "False", "run": 1}\n',
        '{"name": "forged", "axioms": []}\n',
        '{"name": "forged", "axioms": "none", "type": "False"}\n',
        "[]\n",
    ],
)
async def test_a_line_of_another_shape_spoils_the_report(line: str) -> None:
    sandbox = Recorded(compiled, checker(FINE, also=line))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.ERROR
    assert "does not understand" in evidence.reason


async def test_a_name_cannot_pose_as_the_rest_of_its_row() -> None:
    text = f'theorem «main|[]|looks "fine"» : False := sorry\n{SOURCES["Model.lean"]}'
    crafted = {"name": '«main|[]|looks "fine"»', "axioms": ["sorryAx"], "type": "False"}
    sandbox = Recorded(compiled, checker(crafted, FINE))
    evidence = await verify("lean", sandbox, task({"Model.lean": text}, TARGET, ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == (
        'The proof of «main|[]|looks "fine"» relies on something unproved: sorry.'
    )
    assert [check.status for check in evidence.checks] == ["unknown", "passed"]


@pytest.mark.parametrize(
    ("axioms", "claims"),
    [
        (["Lean.ofReduceBool", "Lean.trustCompiler"], "Lean.ofReduceBool, Lean.trustCompiler"),
        (["propext", "Model._native.native_decide.ax_1_1"], "native_decide"),
        (["magic"], "magic"),
    ],
)
async def test_a_proof_that_trusts_the_compiler_or_an_axiom_is_no_proof(
    axioms: list[str], claims: str
) -> None:
    trusting = {"name": "fine", "axioms": axioms, "type": "2 ^ 10 = 1024"}
    sandbox = Recorded(compiled, checker(trusting))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == f"The proof of fine relies on something unproved: {claims}."


async def test_reports_the_theorems_that_the_file_states_and_not_those_lean_generates() -> None:
    text = """structure Point where
  x : Nat
namespace Point
private theorem «swap twice» (p : Point) : p = p := rfl
theorem same.{u} (T : Sort u) (a : T) : a = a := rfl
@[simp] protected lemma _root_.Nat.mine(n : Nat):n + 0 = n := rfl
end Point
"""
    names = [
        "Point.mk.injEq",
        "Point.«swap twice»",
        "Point.mk.sizeOf_spec",
        "Point.same",
        "Point.same._proof_1",
        "Nat.mine",
    ]
    rows = [{"name": name, "axioms": [], "type": "True"} for name in names]
    sandbox = Recorded(compiled, checker(*rows))
    evidence = await verify("lean", sandbox, task({"Model.lean": text}, TARGET, ""))
    assert evidence.verdict is Verdict.PROVEN
    assert [check.description for check in evidence.checks] == [
        "Point.«swap twice» : True",
        "Point.same : True",
        "Nat.mine : True",
    ]


async def test_a_file_that_states_no_theorem_proves_nothing() -> None:
    generated = {"name": "Point.mk.injEq", "axioms": [], "type": "True"}
    sandbox = Recorded(compiled, checker(generated))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == "The file states no theorem."


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (1, "Lean compiled the file but its kernel did not accept the result."),
        (TIMED_OUT, "Lean reached the time limit."),
    ],
)
async def test_a_module_that_the_kernel_does_not_accept_proves_nothing(
    status: int, reason: str
) -> None:
    refused = {"theorems": "TheophrastusChecker.lean:3:0: error: while replaying 'fine'\n"}
    sandbox = Ending([0, status], compiled, refused)
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == reason
    assert not evidence.checks


async def test_a_file_that_does_not_compile_is_not_checked() -> None:
    failed = {"stdout": "Model.lean:1:23: error: unsolved goals\n", "version": VERSION}
    sandbox = Ending([1], failed)
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == "Lean did not accept the proof. This does not refute the statement."
    assert [(c.description, c.location and c.location.line) for c in evidence.checks] == [
        ("unsolved goals", 1)
    ]
    assert len(sandbox.scripts) == 1
    assert evidence.command == sandbox.scripts[0]
    assert evidence.tools["lean"] == "4.37.1"


@pytest.mark.parametrize("path", ["my-model.lean", "$(touch pwned).lean", "a b.lean", "-o.lean"])
async def test_a_file_whose_name_is_no_module_name_is_not_checked(path: str) -> None:
    sandbox = Recorded(compiled, checker(FINE))
    evidence = await verify("lean", sandbox, task({path: SOURCES["Model.lean"]}, (path, path), ""))
    assert evidence.verdict is Verdict.UNSUPPORTED
    assert evidence.reason.startswith(f"Lean cannot import `{path}`. Rename the file")
    assert not sandbox.scripts


async def test_a_folder_with_a_space_in_its_name_stays_out_of_the_command() -> None:
    sources = {
        "my models/Model.lean": "import Helper\ntheorem fine : True := trivial\n",
        "my models/Helper.lean": "",
    }
    sandbox = Recorded(compiled, checker(FINE))
    path = "my models/Model.lean"
    evidence = await verify("lean", sandbox, task(sources, (path, path), ""))
    assert evidence.verdict is Verdict.PROVEN
    assert [line for line in sandbox.scripts[0].splitlines() if line.startswith("mkdir")] == [
        "mkdir -p /tmp/build && lean -o /tmp/build/Helper.olean Helper.lean || exit 1",
        "mkdir -p /tmp/build && lean -o /tmp/build/Model.olean Model.lean || exit 1",
    ]


async def test_a_model_of_other_code_is_an_assumption_of_the_proof() -> None:
    sources = {"ring.c": "int advance(int head) { return (head + 1) % 8; }\n"}
    specification = "theorem fine : True := trivial"
    sandbox = Recorded(compiled, checker({"name": "fine", "axioms": [], "type": "True"}))
    evidence = await verify("lean", sandbox, task(sources, ("ring.c", "advance"), specification))
    assert evidence.verdict is Verdict.PROVEN
    assert [(a.kind, a.condition) for a in evidence.assumptions] == [
        ("model", "The Lean definitions match `advance`")
    ]
    assert len(evidence.limitations) == 1
    assert set(evidence.inputs) == {"TheophrastusSpecification.lean", CHECKER}


async def test_names_the_versions_of_the_image_in_use() -> None:
    evidence = await verify("lean", Recorded(compiled, checker(FINE)), task(SOURCES, TARGET, ""))
    assert evidence.tools["lean"] == "4.37.1"
    assert re.fullmatch(r"[0-9a-f]{40}", evidence.tools["mathlib"])
