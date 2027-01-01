import json
import runpy
from pathlib import Path

import pytest

from tests.conftest import Verify, example
from theophrastus.domain import Concern, Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

TAKE = """fn harness() {
    let mut bucket = TokenBucket { capacity: kani::any(), tokens: kani::any() };
    require!(bucket.tokens <= bucket.capacity, "a bucket never exceeds its capacity");
    let before = bucket.available();
    let amount: u32 = kani::any();
    let taken = bucket.take(amount);
    check!(taken == (amount <= before), "take succeeds exactly when enough tokens remain");
}"""
CHECKSUM = """// unwind: 2
fn harness() {
    let bytes: [u8; 3] = kani::any();
    checksum(&bytes);
}"""


async def test_proves_a_method_with_private_fields(verify: Verify) -> None:
    evidence = await verify("kani", ("token_bucket.rs", "TokenBucket::take"), TAKE)
    assert evidence.verdict is Verdict.PROVEN
    assert [a.kind for a in evidence.assumptions] == ["precondition"]


async def test_replays_an_overflow(verify: Verify) -> None:
    target = ("checksum.rs", "checksum")
    evidence = await verify("kani", target, CHECKSUM, concern=Concern.SAFETY)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    assert evidence.counterexample.location is not None
    assert evidence.counterexample.location.path == "checksum.rs"
    assert evidence.counterexample.steps[0].values.keys() == {"bytes[0]", "bytes[1]", "bytes[2]"}


async def test_raises_the_loop_bound_until_it_suffices(verify: Verify) -> None:
    fixed = example("rust/checksum.rs").replace("sum += byte", "sum = sum.wrapping_add(*byte)")
    evidence = await verify(
        "kani",
        ("checksum.rs", "checksum"),
        CHECKSUM,
        concern=Concern.SAFETY,
        replace={"checksum.rs": fixed},
    )
    assert evidence.verdict is Verdict.BOUNDED_PASS
    assert "--default-unwind 4" in evidence.command
    assert [a.condition for a in evidence.assumptions] == ["[u8; 3] has a fixed size"]


async def test_withdraws_a_vacuous_pass(verify: Verify) -> None:
    contradiction = TAKE.replace("tokens <= bucket.capacity", "tokens > 1 && bucket.tokens < 1")
    evidence = await verify("kani", ("token_bucket.rs", "TokenBucket::take"), contradiction)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "never runs the target" in evidence.reason


async def test_blames_the_specification_for_an_overflow_of_its_own(verify: Verify) -> None:
    careless = TAKE.replace("bucket.available();", "bucket.available() + bucket.capacity;")
    evidence = await verify("kani", ("token_bucket.rs", "TokenBucket::take"), careless)
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == (
        "The specification itself is faulty: attempt to add with overflow at specification:4."
    )
    assert evidence.counterexample is None


@pytest.mark.parametrize(
    ("assumed", "verdict"),
    [
        ("bucket.tokens <= bucket.capacity", Verdict.BOUNDED_PASS),
        ("bucket.tokens > 1 && bucket.tokens < 1", Verdict.INCONCLUSIVE),
    ],
)
async def test_a_proof_from_the_sources_counts_only_if_it_reaches_its_end(
    verify: Verify, assumed: str, verdict: Verdict
) -> None:
    proof = f"""
#[cfg(kani)]
#[kani::proof]
fn never_overdraws() {{
    let mut bucket = TokenBucket {{ capacity: kani::any(), tokens: kani::any() }};
    kani::assume({assumed});
    bucket.take(kani::any());
    assert!(bucket.tokens <= bucket.capacity);
}}
"""
    sources = {"token_bucket.rs": example("rust/token_bucket.rs") + proof}
    evidence = await verify("kani", ("token_bucket.rs", "never_overdraws"), "", replace=sources)
    assert evidence.verdict is verdict


async def test_verifies_a_file_in_a_folder_with_a_space_in_its_name(verify: Verify) -> None:
    sources = {"my folder/token_bucket.rs": example("rust/token_bucket.rs")}
    target = ("my folder/token_bucket.rs", "TokenBucket::take")
    evidence = await verify("kani", target, TAKE, replace=sources)
    assert evidence.verdict is Verdict.PROVEN


async def test_verifies_a_cargo_package_offline(verify: Verify) -> None:
    package = {
        "Cargo.toml": '[package]\nname = "limits"\nversion = "0.1.0"\nedition = "2024"\n',
        "src/lib.rs": "pub mod bucket;\n",
        "src/bucket.rs": example("rust/token_bucket.rs"),
    }
    target = ("src/bucket.rs", "TokenBucket::take")
    evidence = await verify("kani", target, TAKE, replace=package)
    assert evidence.verdict is Verdict.PROVEN


async def test_the_playground_shows_a_current_recording() -> None:
    script = runpy.run_path(str(Path(__file__).parents[2] / "web/site/record.py"))
    recorded, current = json.loads(script["RECORDING"].read_text()), await script["record"]()
    assert recorded["correction"] == list(current["correction"])
    for name, verdict in [("violated", Verdict.COUNTEREXAMPLE), ("proven", Verdict.PROVEN)]:
        assert recorded[name]["verdict"] == verdict
        for part in ("verdict", "reason", "checks", "counterexample", "assumptions", "inputs"):
            assert recorded[name][part] == current[name][part]
        assert recorded[name]["tools"] == current[name]["tools"]
