"""What the checker lists decides the verdict, and what a file may contain is decided before Lean
reads it, so neither needs the engine to be tested."""

import json
import re
from collections.abc import Callable, Mapping

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Verdict

pytestmark = pytest.mark.anyio

SOURCES = {"Model.lean": "theorem fine : True := trivial\n"}
TARGET = ("Model.lean", "Model.lean")
VERSION = "Lean (version 4.37.1, x86_64-unknown-linux-gnu, commit 0123abcd, Release)\n"
FINE = {"name": "fine", "axioms": ["propext"], "type": "True"}

type Theorem = Mapping[str, object]


def checker(*theorems: Theorem, also: str = "") -> Callable[[Mapping[str, str]], dict[str, str]]:
    """Answers like the checker does, with the marker of the run on every row."""

    def run(files: Mapping[str, str]) -> dict[str, str]:
        marker = re.search(r'\("run", "(\w+)"\)', files["TheophrastusChecker.lean"])
        assert marker is not None
        rows = [json.dumps({"run": marker[1], **theorem}) for theorem in theorems]
        return {"version": VERSION, "theorems": "".join(f"{row}\n" for row in rows) + also}

    return run


async def test_counts_the_theorems_the_checker_lists() -> None:
    sandbox = Recorded(checker(FINE, {"name": "more", "axioms": [], "type": "1 = 1"}))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.PROVEN
    assert evidence.reason == "Lean accepted the proof of 2 theorems."
    assert [check.description for check in evidence.checks] == ["fine : True", "more : 1 = 1"]
    assert [a.condition for a in evidence.assumptions] == ["The standard axioms propext"]


@pytest.mark.parametrize(
    "forged",
    [
        "theorem|forged|[]|False\n",
        '{"run": "guessed", "name": "forged", "axioms": [], "type": "False"}\n',
        '{"name": "forged", "axioms": [], "type": "False"}\n',
        "[]\n",
    ],
)
async def test_a_line_without_the_marker_of_the_run_spoils_the_report(forged: str) -> None:
    sandbox = Recorded(checker(FINE, also=forged))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.ERROR
    assert "does not understand" in evidence.reason


async def test_a_name_cannot_pose_as_the_rest_of_its_row() -> None:
    crafted = {"name": '«main|[]|looks "fine"»', "axioms": ["sorryAx"], "type": "False"}
    evidence = await verify("lean", Recorded(checker(crafted, FINE)), task(SOURCES, TARGET, ""))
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
    trusting = {"name": "big", "axioms": axioms, "type": "2 ^ 10 = 1024"}
    evidence = await verify("lean", Recorded(checker(trusting)), task(SOURCES, TARGET, ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == f"The proof of big relies on something unproved: {claims}."


@pytest.mark.parametrize(
    ("specification", "found"),
    [
        ('theorem fine : True := trivial run_cmd IO.println "x"', "run_cmd"),
        ("open Lean Elab Command in\n  run_elab pure ()", "run_elab"),
        ("theorem fine : True := by run_tac pure ()", "run_tac"),
        ("theorem fine : True := by_elab pure (Lean.mkConst ``True.intro)", "by_elab"),
        ('/- a comment -/ local macro "yes" : term => `(True.intro)', "macro"),
        ("  initialize counter : IO.Ref Nat ← IO.mkRef 0", "initialize"),
        ("def one := 1 #eval one", "#eval"),
        ('def text := "/-"\nrun_cmd pure ()\n-- -/', "run_cmd"),
        ("def one : Nat := 1-- /-\nrun_cmd pure ()\n-- -/", "run_cmd"),
        ("def two : Nat := one/- -- -/ run_cmd pure ()", "run_cmd"),
        ("-- A macro is only mentioned here.\ntheorem fine : True := trivial", "macro"),
        ('infix:50 " <-- " => Nat.lt\ndef x := 1 <-- 2 run_cmd pure ()', "run_cmd"),
        ("set_option debug.skipKernelTC true in\ntheorem t : 1 = 2 := sorry", "debug.skipKernelTC"),
        (
            "theorem t : True := by set_option/- -/debug.byAsSorry true in trivial",
            "debug.byAsSorry",
        ),
        ("set_option «debug».skipKernelTC true", "debug.skipKernelTC"),
        ("@[simp, implemented_by slow] def fast (n : Nat) := n", "@[implemented_by]"),
        ("attribute [local simp, init] start", "@[init]"),
        ("attribute /- [simp] -/ [init] start", "@[init]"),
        ("@[ /- ] -/ init] def start : IO Unit := pure ()", "@[init]"),
        ("@[simps (config := f ']'), init] def start : IO Unit := pure ()", "@[init]"),
        ('@[deprecated "use ]", extern "c_add"] def add (n : Nat) := n', "@[extern]"),
        ("@[«builtin_init»] def start : IO Unit := pure ()", "@[builtin_init]"),
        ("@[aesop safe tactic] def close : Lean.Elab.Tactic.TacticM Unit := pure ()", "@[tactic]"),
    ],
)
async def test_rejects_what_runs_a_program_or_skips_the_kernel_wherever_it_stands(
    specification: str, found: str
) -> None:
    sandbox = Recorded(checker(FINE))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, specification))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == f"Specification rejected. A specification must not use `{found}`."
    assert not sandbox.scripts


async def test_accepts_words_that_only_look_like_a_command() -> None:
    specification = """/-- No attribute [of this file] registers anything. -/
def init (n : Nat) : Nat := n
@[simp, elab_as_elim] theorem init_eq (n : Nat) : init n = n := rfl
theorem initialize_ok (s : State) : s.init.macro = Ring.syntax := State.elab s
theorem small : 1 + 1 = 2 := by norm_num
"""
    sandbox = Recorded(checker(FINE))
    evidence = await verify("lean", sandbox, task(SOURCES, TARGET, specification))
    assert evidence.verdict is Verdict.PROVEN
    assert len(sandbox.scripts) == 1


@pytest.mark.parametrize(
    ("sources", "specification", "path", "found"),
    [
        ({"Model.lean": "def one := 1\n#eval one\n"}, "", "Model.lean", "#eval"),
        (
            {"Model.lean": "import Helper\n", "lib/Helper.lean": "run_cmd pure ()\n"},
            "",
            "Helper.lean",
            "run_cmd",
        ),
        (
            {"Model.lean": "", "Helper.lean": "@[init] def start : IO Unit := pure ()\n"},
            "import Helper\ntheorem fine : True := trivial",
            "Helper.lean",
            "@[init]",
        ),
    ],
)
async def test_a_project_file_that_could_run_a_program_is_not_checked(
    sources: dict[str, str], specification: str, path: str, found: str
) -> None:
    sandbox = Recorded(checker(FINE))
    evidence = await verify("lean", sandbox, task(sources, TARGET, specification))
    assert evidence.verdict is Verdict.UNSUPPORTED
    assert evidence.reason.startswith(f"`{path}` uses `{found}`")
    assert not sandbox.scripts


@pytest.mark.parametrize("path", ["my-model.lean", "$(touch pwned).lean", "a b.lean", "-o.lean"])
async def test_a_file_whose_name_is_no_module_name_is_not_checked(path: str) -> None:
    sandbox = Recorded(checker(FINE))
    evidence = await verify("lean", sandbox, task({path: SOURCES["Model.lean"]}, (path, path), ""))
    assert evidence.verdict is Verdict.UNSUPPORTED
    assert evidence.reason.startswith(f"Lean cannot import `{path}`. Rename the file")
    assert not sandbox.scripts


async def test_a_folder_with_a_space_in_its_name_stays_out_of_the_command() -> None:
    sources = {"my models/Model.lean": "import Helper\n", "my models/Helper.lean": ""}
    sandbox = Recorded(checker(FINE))
    path = "my models/Model.lean"
    evidence = await verify("lean", sandbox, task(sources, (path, path), ""))
    assert evidence.verdict is Verdict.PROVEN
    assert sandbox.scripts[0].splitlines()[2:5] == [
        "mkdir -p /tmp/build && lean -o /tmp/build/Helper.olean Helper.lean || exit 1",
        "mkdir -p /tmp/build && lean -o /tmp/build/Model.olean Model.lean || exit 1",
        "leanchecker Helper Model || exit 1",
    ]


async def test_a_model_of_other_code_is_an_assumption_of_the_proof() -> None:
    sources = {"ring.c": "int advance(int head) { return (head + 1) % 8; }\n"}
    specification = "theorem fine : True := trivial"
    sandbox = Recorded(checker({"name": "fine", "axioms": [], "type": "True"}))
    evidence = await verify("lean", sandbox, task(sources, ("ring.c", "advance"), specification))
    assert evidence.verdict is Verdict.PROVEN
    assert [(a.kind, a.condition) for a in evidence.assumptions] == [
        ("model", "The Lean definitions match `advance`")
    ]
    assert len(evidence.limitations) == 1


async def test_names_the_versions_of_the_image_in_use() -> None:
    evidence = await verify("lean", Recorded(checker(FINE)), task(SOURCES, TARGET, ""))
    assert evidence.tools["lean"] == "4.37.1"
    assert re.fullmatch(r"[0-9a-f]{40}", evidence.tools["mathlib"])
