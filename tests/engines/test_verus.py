import pytest

from tests.conftest import Verify
from theophrastus.domain import Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

TARGET = ("max_index.rs", "max_index")
PROOF = """#[verus_spec(best =>
    requires values.len() > 0,
    ensures best < values.len(),
        forall|i: int| 0 <= i < values.len() ==> values[i] <= values[best as int],
)]
pub fn max_index(values: &[u64]) -> usize {
    let mut best = 0;
    let mut index = 1;
    #[verus_spec(
        invariant best < values.len(), 1 <= index <= values.len(),
            forall|i: int| 0 <= i < index ==> values[i] <= values[best as int],
        decreases values.len() - index,
    )]
    while index < values.len() {
        if values[index] > values[best] {
            best = index;
        }
        index += 1;
    }
    best
}"""
TAKE = """verus! {
    impl TokenBucket {
        pub closed spec fn valid(&self) -> bool { self.tokens <= self.capacity }
    }
}
impl TokenBucket {
    #[verus_spec(requires old(self).valid(), ensures final(self).valid())]
    pub fn take(&mut self, amount: u32) -> bool {
        if amount > self.tokens {
            return false;
        }
        self.tokens -= amount;
        true
    }
}"""


async def test_proves_a_contract_for_slices_of_any_length(verify: Verify) -> None:
    evidence = await verify("verus", TARGET, PROOF)
    assert evidence.verdict is Verdict.PROVEN
    assert evidence.assumptions[0].condition == "values.len() > 0"


async def test_proves_a_method_through_a_ghost_function(verify: Verify) -> None:
    target = ("token_bucket.rs", "TokenBucket::take")
    evidence = await verify("verus", target, TAKE)
    assert evidence.verdict is Verdict.PROVEN


async def test_does_not_call_a_failed_proof_a_counterexample(verify: Verify) -> None:
    weak = PROOF.replace("best < values.len(), 1 <=", "1 <=")
    evidence = await verify("verus", TARGET, weak)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.counterexample is None


async def test_withdraws_a_vacuous_proof(verify: Verify) -> None:
    contradiction = PROOF.replace("requires values.len() > 0", "requires values.len() < 0")
    evidence = await verify("verus", TARGET, contradiction)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason


@pytest.mark.parametrize(
    ("original", "replacement", "complaint"),
    [
        ("> values[best]", ">= values[best]", "differs from the source"),
        ("let mut best = 0;", "proof! { admit(); } let mut best = 0;", "must not use admit"),
        ("pub fn max_index", "#[verifier::external_body] pub fn max_index", "external_body"),
        ("ensures", "returns", "`ensures` clause"),
    ],
)
async def test_rejects_specifications_that_prove_nothing(
    verify: Verify, original: str, replacement: str, complaint: str
) -> None:
    evidence = await verify("verus", TARGET, PROOF.replace(original, replacement))
    assert evidence.verdict is Verdict.ERROR
    assert complaint in evidence.reason
