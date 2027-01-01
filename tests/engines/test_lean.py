from pathlib import Path

import pytest

from tests.conftest import Verify
from theophrastus.domain import Concern, Verdict
from theophrastus.engines import lean

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FILE = ("Wraparound.lean", "Wraparound.lean")
UNCHECKED = """set_option debug.skipKernelTC true in
theorem bogus : (2 : Nat) + 2 = 5 := by decide +kernel"""
FORGED = """initialize IO.println "theorem|forged|[]|False"
theorem fine : True := trivial"""


@pytest.mark.parametrize(
    ("specification", "verdict", "reason"),
    [
        ("", Verdict.PROVEN, "2 theorems"),
        ("theorem t (n : Nat) : n + 1 < n := by omega", Verdict.INCONCLUSIVE, "did not accept"),
        ("theorem t (n : Nat) : n < n + 1 := sorry", Verdict.INCONCLUSIVE, "unproved: sorry"),
        ("axiom magic : 1 = 2\ntheorem t : 1 = 2 := magic", Verdict.INCONCLUSIVE, "magic"),
        ('run_cmd IO.println "theorem|t|[]|True"', Verdict.ERROR, "must not use `run_cmd`"),
        ('theorem t : True := trivial run_cmd IO.println "x"', Verdict.ERROR, "`run_cmd`"),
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
            "theorem t : 1 = 2 := sorry-- /-\nrun_cmd pure ()\n-- -/",
            Verdict.ERROR,
            "must not use `run_cmd`",
        ),
        (
            "structure Pair where\n  left : Nat\nderiving DecidableEq\ntheorem t : True := trivial",
            Verdict.PROVEN,
            "the proof of 1 theorem.",
        ),
    ],
)
async def test_only_accepts_complete_proofs(
    verify: Verify, specification: str, verdict: Verdict, reason: str
) -> None:
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is verdict
    assert reason in evidence.reason


@pytest.mark.parametrize(
    ("specification", "verdict", "reason"),
    [
        (UNCHECKED, Verdict.INCONCLUSIVE, "did not accept"),
        (FORGED, Verdict.ERROR, "does not understand"),
    ],
)
async def test_distrusts_a_file_that_got_past_the_screening(
    verify: Verify,
    monkeypatch: pytest.MonkeyPatch,
    specification: str,
    verdict: Verdict,
    reason: str,
) -> None:
    monkeypatch.setattr(lean, "_forbidden", lambda _: None)
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is verdict
    assert reason in evidence.reason


async def test_names_the_versions_the_image_was_built_from(verify: Verify) -> None:
    recipe = (Path(lean.__file__).parent / "Dockerfile").read_text()
    evidence = await verify("lean", FILE, "theorem t : True := trivial", concern=Concern.LOGIC)
    assert f"/v{evidence.tools['lean']}/" in recipe
    assert f"mathlib4 {evidence.tools['mathlib']}" in recipe
