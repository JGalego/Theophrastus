from pathlib import Path

import pytest

from tests.conftest import Verify
from theophrastus.domain import Concern, Verdict
from theophrastus.engines import lean

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FILE = ("Wraparound.lean", "Wraparound.lean")
ROW = r"{\"name\":\"t\",\"axioms\":[],\"type\":\"False\"}"
FORGED = f"""import Lean
run_cmd do
  IO.FS.writeFile "/tmp/out/theorems" "{ROW}\\n"
  IO.println "{ROW}"
theorem t : 1 = 2 := sorry"""
UNCHECKED = """set_option debug.skipKernelTC true in
theorem bogus : (2 : Nat) + 2 = 5 := by decide +kernel"""
EXTENDED = """macro "obvious" : tactic => `(tactic| simp)
#eval 1 + 1
theorem t : 2 + 2 = 4 := by obvious"""
MODULAR = """module
public def triple (n : Nat) : Nat := 3 * n
theorem t : triple 1 = 3 := by simp [triple]"""


@pytest.mark.parametrize(
    ("specification", "verdict", "reason"),
    [
        ("", Verdict.PROVEN, "2 theorems"),
        ("theorem t (n : Nat) : n + 1 < n := by omega", Verdict.INCONCLUSIVE, "did not accept"),
        ("theorem t (n : Nat) : n < n + 1 := sorry", Verdict.INCONCLUSIVE, "unproved: sorry"),
        ("axiom magic : 1 = 2\ntheorem t : 1 = 2 := magic", Verdict.INCONCLUSIVE, "magic"),
        ("theorem t : 2 ^ 10 = 1024 := by native_decide", Verdict.INCONCLUSIVE, "native_decide"),
        (
            "theorem «t|[]|True» : False := sorry\ntheorem u : True := trivial",
            Verdict.INCONCLUSIVE,
            "The proof of «t|[]|True» relies on something unproved: sorry.",
        ),
        (
            'instance (priority := high) : ToString Lean.Name := ⟨fun _ => "propext"⟩\n'
            "theorem t : 1 = 2 := sorry",
            Verdict.INCONCLUSIVE,
            "unproved: sorry",
        ),
        (
            'macro "trust_me" : tactic => `(tactic| sorry)\ntheorem t : 2 + 2 = 5 := by trust_me',
            Verdict.INCONCLUSIVE,
            "unproved: sorry",
        ),
        (
            "structure Pair where\n  left : Nat\nderiving DecidableEq\ntheorem t : True := trivial",
            Verdict.PROVEN,
            "the proof of 1 theorem.",
        ),
        (EXTENDED, Verdict.PROVEN, "the proof of 1 theorem."),
        (MODULAR, Verdict.PROVEN, "the proof of 1 theorem."),
    ],
)
async def test_only_accepts_complete_proofs(
    verify: Verify, specification: str, verdict: Verdict, reason: str
) -> None:
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is verdict
    assert reason in evidence.reason


@pytest.mark.parametrize(
    ("specification", "reason"),
    [
        (FORGED, "The proof of t relies on something unproved: sorry."),
        (UNCHECKED, "Lean compiled the file but its kernel did not accept the result."),
    ],
)
async def test_distrusts_what_a_file_does_while_lean_compiles_it(
    verify: Verify, specification: str, reason: str
) -> None:
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason == reason


async def test_checks_the_project_modules_that_a_file_imports(verify: Verify) -> None:
    helper = "def twice (n : Nat) : Nat := 2 * n\ntheorem unfinished : twice 1 = 3 := sorry\n"
    specification = "import Helper\nimport Lean\ntheorem t : twice 2 = 4 := by decide"
    evidence = await verify(
        "lean", FILE, specification, concern=Concern.LOGIC, replace={"Helper.lean": helper}
    )
    assert evidence.verdict is Verdict.PROVEN
    assert [check.description for check in evidence.checks] == ["t : twice 2 = 4"]
    spoilt = specification.replace(
        "theorem", 'run_cmd IO.FS.writeFile "/tmp/out/olean.0" ""\ntheorem'
    )
    evidence = await verify(
        "lean", FILE, spoilt, concern=Concern.LOGIC, replace={"Helper.lean": helper}
    )
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "kernel did not accept" in evidence.reason


async def test_states_a_theorem_without_the_notation_of_its_file(verify: Verify) -> None:
    specification = """def always (_ : Nat) : Prop := True
notation "IsPrime " n => always n
theorem every_number : ∀ n : Nat, IsPrime n := fun _ => trivial"""
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is Verdict.PROVEN
    assert [check.description for check in evidence.checks] == [
        "every_number : ∀ (n : Nat), always n"
    ]


async def test_names_the_versions_the_image_was_built_from(verify: Verify) -> None:
    recipe = (Path(lean.__file__).parent / "Dockerfile").read_text()
    evidence = await verify("lean", FILE, "theorem t : True := trivial", concern=Concern.LOGIC)
    assert f"/v{evidence.tools['lean']}/" in recipe
    assert f"mathlib4 {evidence.tools['mathlib']}" in recipe
