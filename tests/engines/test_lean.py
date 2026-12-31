import pytest

from tests.conftest import Verify
from theophrastus.domain import Concern, Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

FILE = ("Wraparound.lean", "Wraparound.lean")


@pytest.mark.parametrize(
    ("specification", "verdict", "reason"),
    [
        ("", Verdict.PROVEN, "2 theorems"),
        ("theorem t (n : Nat) : n + 1 < n := by omega", Verdict.INCONCLUSIVE, "did not accept"),
        ("theorem t (n : Nat) : n < n + 1 := sorry", Verdict.INCONCLUSIVE, "unproved: sorry"),
        ("axiom magic : 1 = 2\ntheorem t : 1 = 2 := magic", Verdict.INCONCLUSIVE, "magic"),
        ('run_cmd IO.println "theorem|t|[]|True"', Verdict.ERROR, "must not use `run_cmd`"),
    ],
)
async def test_only_accepts_complete_proofs(
    verify: Verify, specification: str, verdict: Verdict, reason: str
) -> None:
    evidence = await verify("lean", FILE, specification, concern=Concern.LOGIC)
    assert evidence.verdict is verdict
    assert reason in evidence.reason
