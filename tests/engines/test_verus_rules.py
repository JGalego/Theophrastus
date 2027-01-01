"""What Verus prints decides whether a proof stands, so recorded output is enough to test it."""

import json
import shlex

import pytest

from tests.engines.recorded import Recorded, task, verify
from theophrastus.domain import Concern, Verdict

pytestmark = pytest.mark.anyio

SOURCES = {
    "lib.rs": """#[inline]
pub fn capped(value: u64) -> u64 {
    if value > 9 { 9 } else { value }
}
"""
}
CONTRACT = "#[verus_spec(result => requires value < 100, ensures result <= 9)]"
BODY = """#[inline]
pub fn capped(value: u64) -> u64 {
    if value > 9 { 9 } else { value }
}"""
VERSION = {"version": "0.2026.12.27.fb52791", "toolchain": "1.100.1-x86_64-unknown-linux-gnu"}
RESULTS = {"encountered-error": False, "encountered-vir-error": False, "success": True}
PROVED = {
    "stdout": json.dumps(
        {
            "func-details": {"lib::capped": {}},
            "verification-results": {**RESULTS, "verified": 1, "errors": 0},
            "verus": VERSION,
        }
    )
}
REFUSED = {"encountered-error": True, "encountered-vir-error": True, "success": False}
UNREACHED = """error: postcondition not satisfied
  --> lib.rs:1:54
   |
 1 | #[verus_spec(result => requires value < 100, ensures false, result <= 9)]
   |                                                      ^^^^^ failed this postcondition

"""
EXTERNAL = """error: `external_body`/`assume_specification` not allowed with `--no-cheating`
 --> trusted.rs:4:1
  |
4 | pub fn limit() -> u64 {
  | ^^^^^^^^^^^^^^^^^^^^^

"""
ASSUMED = """error: `assume`/`admit` not allowed with `--no-cheating`
 --> lemmas.rs:8:5
  |
8 |     assume(false);
  |     ^^^^^^

"""
ELSEWHERE = UNREACHED.replace("lib.rs:1:54", "lib.rs:7:54")
FINISHED = "error: aborting due to 1 previous error\n"


def strict(*problems: str) -> dict[str, str]:
    """Writes what the run with the canary prints when Verus refuses or fails something."""
    stdout = json.dumps({"verification-results": REFUSED, "verus": VERSION})
    return {"stdout": stdout, "stderr": "".join(problems) + FINISHED}


@pytest.mark.parametrize(
    ("second", "verdict", "reason"),
    [
        (strict(UNREACHED), Verdict.PROVEN, "Verus proved 1 obligation."),
        (strict(UNREACHED, EXTERNAL), Verdict.PROVEN, "Verus proved 1 obligation."),
        (
            strict(UNREACHED, EXTERNAL, ASSUMED),
            Verdict.INCONCLUSIVE,
            "The proof relies on something unproved: `assume`/`admit` at lemmas.rs:8.",
        ),
        (
            strict(EXTERNAL),
            Verdict.INCONCLUSIVE,
            "The proof is vacuous. No call satisfies the preconditions and returns.",
        ),
        (
            strict(ELSEWHERE),
            Verdict.INCONCLUSIVE,
            "The proof may be vacuous. Verus could not examine the preconditions.",
        ),
        (
            PROVED,
            Verdict.INCONCLUSIVE,
            "The proof is vacuous. No call satisfies the preconditions and returns.",
        ),
        (
            {"stderr": EXTERNAL},
            Verdict.INCONCLUSIVE,
            "The proof may be vacuous. Verus could not examine the preconditions.",
        ),
    ],
)
async def test_a_proof_stands_only_if_a_call_can_return_and_nothing_is_assumed(
    second: dict[str, str], verdict: Verdict, reason: str
) -> None:
    sandbox = Recorded(PROVED, second)
    evidence = await verify(
        "verus", sandbox, task(SOURCES, ("lib.rs", "capped"), f"{CONTRACT}\n{BODY}")
    )
    assert (evidence.verdict, evidence.reason) == (verdict, reason)
    assert sandbox.scripts[1] == f"{sandbox.scripts[0]} --no-cheating"


async def test_the_sources_are_trusted_only_where_verus_says_so() -> None:
    specification = f"{CONTRACT}\n{BODY}"
    for problems, trusted in [((UNREACHED,), False), ((UNREACHED, EXTERNAL), True)]:
        sandbox = Recorded(PROVED, strict(*problems))
        evidence = await verify(
            "verus", sandbox, task(SOURCES, ("lib.rs", "capped"), specification)
        )
        assert ("stub" in [assumption.kind for assumption in evidence.assumptions]) is trusted


@pytest.mark.parametrize(
    ("contract", "canary"),
    [
        (CONTRACT, "#[verus_spec(result => requires value < 100, ensures false, result <= 9)]"),
        (
            "#[verus_spec(requires value < 100,)]",
            "#[verus_spec(requires value < 100, ensures false )]",
        ),
        (
            "#[verus_spec(result => requires value < 100, returns value)]",
            "#[verus_spec(result => requires value < 100,  ensures false returns value)]",
        ),
        ("#[verus_spec]", "#[verus_spec(ensures false)]"),
        ("#[verus_spec()]", "#[verus_spec( ensures false )]"),
    ],
)
async def test_the_canary_makes_the_target_promise_what_no_return_can_keep(
    contract: str, canary: str
) -> None:
    sandbox = Recorded(PROVED, strict(UNREACHED))
    await verify(
        "verus", sandbox, task(SOURCES, ("lib.rs", "capped"), f"{contract}\n{BODY}", Concern.SAFETY)
    )
    plain, checked = (files["lib.rs"] for files in sandbox.files)
    assert contract in plain
    assert checked == plain.replace(contract, canary)


async def test_a_clause_ends_at_the_next_clause_and_not_at_a_name_that_looks_like_one() -> None:
    contract = (
        "#[verus_spec(result => requires value < 100, check.requires((value,)), "
        "spec::ensures(value), ensures result <= 9)]"
    )
    sandbox = Recorded(PROVED, strict(UNREACHED))
    evidence = await verify(
        "verus", sandbox, task(SOURCES, ("lib.rs", "capped"), f"{contract}\n{BODY}")
    )
    assert [a.condition for a in evidence.assumptions if a.kind == "precondition"] == [
        "value < 100",
        "check.requires((value,))",
        "spec::ensures(value)",
    ]
    assert "spec::ensures(value), ensures false, result <= 9" in sandbox.files[1]["lib.rs"]


@pytest.mark.parametrize(
    ("specification", "complaint"),
    [
        (f"{CONTRACT}\n{BODY}".replace("    if", "    #[cfg(any())]\n    if"), "differs from"),
        (f"{CONTRACT}\n{BODY}".replace("#[inline]\n", ""), "differs from"),
        (f"#[cfg(any())]\n{CONTRACT}\n{BODY}", "differs from"),
        (f"{CONTRACT}\n{BODY}".replace("    if", "    proof! { r#admit(); }\n    if"), "admit"),
        (
            "verus! { use vstd::prelude::assume_ as helper; }\n"
            + f"{CONTRACT}\n{BODY}".replace("    if", "    proof! { helper(false); }\n    if"),
            "assume_",
        ),
        (
            f"{CONTRACT}\n{BODY}".replace("ensures result <= 9", "old.ensures(9)"),
            "`ensures` clause",
        ),
    ],
)
async def test_rejects_a_specification_that_changes_the_code_or_takes_it_on_trust(
    specification: str, complaint: str
) -> None:
    sandbox = Recorded(PROVED, strict(UNREACHED))
    evidence = await verify("verus", sandbox, task(SOURCES, ("lib.rs", "capped"), specification))
    assert evidence.verdict is Verdict.ERROR
    assert evidence.reason.startswith("Specification rejected.")
    assert complaint in evidence.reason
    assert not sandbox.scripts


@pytest.mark.parametrize(
    ("path", "argument"),
    [
        ("my dir/lib.rs", "my dir/lib.rs"),
        ("-o.rs", "./-o.rs"),
        ("$(touch pwned); it's.rs", "$(touch pwned); it's.rs"),
    ],
)
async def test_a_path_reaches_verus_as_one_argument(path: str, argument: str) -> None:
    sandbox = Recorded(PROVED, strict(UNREACHED))
    sources = {path: SOURCES["lib.rs"]}
    await verify("verus", sandbox, task(sources, (path, "capped"), f"{CONTRACT}\n{BODY}"))
    for script in sandbox.scripts:
        assert shlex.split(script)[:4] == ["verus", "--crate-type=lib", "--edition=2021", argument]
