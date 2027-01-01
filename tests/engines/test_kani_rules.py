"""What Kani reports decides the verdict, so recorded reports are enough to test the rules."""

import json
import shlex
from typing import Any

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Evidence, Verdict

pytestmark = pytest.mark.anyio

SOURCES = {
    "lib.rs": """pub fn clamp(value: u32, limit: u32) -> u32 {
    if value > limit { limit } else { value }
}

#[cfg(kani)]
mod proofs {
    use super::*;

    /// Assumes what no value satisfies.
    #[kani::proof]
    #[kani::unwind(3)]
    fn vacuous() {
        let value: u32 = kani::any();
        kani::assume(value > 3 && value < 2);
        assert!(clamp(value, 1) == 7);
    }
}
"""
}
HARNESS = """fn harness() {
    let value: u32 = kani::any();
    let limit: u32 = kani::any();
    check!(clamp(value, limit) <= limit, "the result stays below the limit");
}"""
ENTERED = ("clamp.cover.1", "SATISFIED", "the target runs", "lib.rs:1:47")
CLAIM = ("theophrastus::harness.panic.1", "SUCCESS", '"the result stays below the limit"')
PLAYBACK = """Concrete playback unit test for `theophrastus::theophrastus_entry`:
```
/// Test generated for harness `theophrastus::theophrastus_entry`
///
/// Check for `panic`: ""the result stays below the limit""

#[test]
fn kani_concrete_playback_theophrastus_entry_4441182322529585210() {
    let concrete_vals: Vec<Vec<u8>> = vec![
    ];
    kani::concrete_playback_run(concrete_vals, theophrastus_entry);
}
```
"""


def output(
    *results: tuple[str, ...], failed: tuple[dict[str, str], ...] = (), playback: str = ""
) -> dict[str, str]:
    """Writes what Kani prints and exports for the given checks, the way version 0.69 does."""
    shown = [(*result, "theophrastus_specification.rs:4:5")[:4] for result in results]
    printed = "".join(
        f'Check 1: {name}\n\t - Status: {status}\n\t - Description: "{text}"\n'
        f"\t - Location: {place} in function {name.split('.')[0]}\n\n"
        for name, status, text, place in shown
    )
    covers = [result for result in shown if ".cover." in result[0]]
    harness: dict[str, Any] = {
        "outcome": {"kind": "COMPLETED", "verdict": "FAILURE" if failed else "SUCCESS"},
        "failed_properties": list(failed),
        "checks": {"total": len(shown) - len(covers)},
        "covers": {
            "total": len(covers),
            "satisfied": [name for name, status, *_ in covers if status == "SATISFIED"],
        },
    }
    report = {"tools": {"kani": "0.69.0"}, "harnesses": [harness]}
    return {"stdout": f"RESULTS:\n{printed}{playback}", "report.json": json.dumps(report)}


def failure(
    description: str, kind: str = "panic", file: str = "theophrastus_specification.rs"
) -> dict[str, str]:
    return {"description": description, "class": kind, "file": file, "line": "4"}


async def judge(recorded: dict[str, str], specification: str = HARNESS) -> Evidence:
    return await verify(
        "kani", Recorded(recorded), task(SOURCES, ("lib.rs", "clamp"), specification)
    )


async def test_a_specification_that_overflows_by_itself_is_faulty() -> None:
    overflow = failure("attempt to add with overflow")
    evidence = await judge(output(ENTERED, CLAIM, failed=(overflow,)))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason == (
        "The specification itself is faulty: attempt to add with overflow at specification:4."
    )


@pytest.mark.parametrize(
    "violated",
    [
        failure('"the result stays below the limit"'),
        failure("assertion failed: clamp(value, limit) <= limit"),
        failure("stated through kani::assert", kind="assertion"),
        failure("attempt to add with overflow", file="lib.rs"),
    ],
)
async def test_a_failed_claim_or_a_failure_in_the_code_is_a_counterexample(
    violated: dict[str, str],
) -> None:
    evidence = await judge(output(ENTERED, CLAIM, failed=(violated,)))
    assert evidence.verdict is Verdict.COUNTEREXAMPLE


async def test_a_recursion_limit_bounds_the_pass() -> None:
    limit = failure("recursion unwinding assertion", kind="recursion", file="lib.rs")
    sandbox = Recorded(output(ENTERED, CLAIM, failed=(limit,)))
    evidence = await verify("kani", sandbox, task(SOURCES, ("lib.rs", "clamp"), HARNESS))
    assert evidence.verdict is Verdict.BOUNDED_PASS
    assert [assumption.condition for assumption in evidence.assumptions] == [
        "The recursion at lib.rs:4 goes at most 256 calls deep"
    ]
    assert "--default-unwind 256" in sandbox.scripts[-1]


@pytest.mark.parametrize(
    "marker",
    [
        ("clamp.cover.1", "UNSATISFIABLE", "the target runs", "lib.rs:1:47"),
        ("theophrastus::harness.cover.1", "SATISFIED", "the target runs"),
        ("other.cover.1", "SATISFIED", "the target runs", "lib.rs:9:1"),
    ],
)
async def test_a_harness_that_never_enters_the_target_shows_nothing(
    marker: tuple[str, ...],
) -> None:
    violated = failure('"the result stays below the limit"')
    for failed in [(), (violated,)]:
        evidence = await judge(output(marker, CLAIM, failed=failed))
        assert evidence.verdict is Verdict.INCONCLUSIVE
        assert evidence.reason.startswith("The harness never runs the target.")


async def test_the_target_counts_as_entered_in_a_file_kani_names_from_the_package() -> None:
    sources = {
        "limits/Cargo.toml": '[package]\nname = "limits"\nversion = "0.1.0"\n',
        "limits/src/lib.rs": SOURCES["lib.rs"],
    }
    entered = ("clamp.cover.1", "SATISFIED", "the target runs", "src/lib.rs:1:47")
    sandbox = Recorded(output(entered, CLAIM))
    evidence = await verify("kani", sandbox, task(sources, ("limits/src/lib.rs", "clamp"), HARNESS))
    assert evidence.verdict is Verdict.PROVEN


async def test_a_proof_from_the_sources_has_to_reach_its_end() -> None:
    end = ("proofs::theophrastus_entry.cover.1", "UNREACHABLE", "the end of the harness")
    sandbox = Recorded(output(end))
    evidence = await verify("kani", sandbox, task(SOURCES, ("lib.rs", "proofs::vacuous"), ""))
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason
    sent = sandbox.files[0]["lib.rs"]
    assert (
        "} #[kani::proof] #[kani::unwind(3)] fn theophrastus_entry() "
        '{ vacuous(); kani::cover!(true, "the end of the harness"); }\n'
    ) in sent
    assert sent.count("\n") == SOURCES["lib.rs"].count("\n")
    assert "--harness theophrastus_entry" in sandbox.scripts[0]


@pytest.mark.parametrize(
    ("path", "argument"),
    [
        ("my dir/lib.rs", "my dir/lib.rs"),
        ("-o.rs", "./-o.rs"),
        ("$(touch pwned); it's.rs", "$(touch pwned); it's.rs"),
    ],
)
async def test_a_path_reaches_kani_as_one_argument(path: str, argument: str) -> None:
    sandbox = Recorded(output(ENTERED, CLAIM))
    await verify("kani", sandbox, task({path: SOURCES["lib.rs"]}, (path, "clamp"), HARNESS))
    assert shlex.split(sandbox.scripts[0])[:3] == ["kani", argument, "--harness"]


async def test_the_manifest_of_a_package_reaches_cargo_as_one_argument() -> None:
    sources = {"my dir/Cargo.toml": "[package]", "my dir/src/lib.rs": SOURCES["lib.rs"]}
    sandbox = Recorded(output(ENTERED, CLAIM))
    await verify("kani", sandbox, task(sources, ("my dir/src/lib.rs", "clamp"), HARNESS))
    assert shlex.split(sandbox.scripts[0])[3:5] == ["--manifest-path", "my dir/Cargo.toml"]


async def test_claims_no_replay_when_the_counterexample_has_no_values() -> None:
    violated = failure('"the result stays below the limit"')
    claim = (CLAIM[0], "FAILURE", CLAIM[2])
    sandbox = Recorded(output(ENTERED, claim, failed=(violated,), playback=PLAYBACK))
    evidence = await verify("kani", sandbox, task(SOURCES, ("lib.rs", "clamp"), HARNESS))
    assert evidence.counterexample is not None
    assert not evidence.counterexample.replayed
    assert not evidence.counterexample.steps
    assert len(sandbox.scripts) == 1
