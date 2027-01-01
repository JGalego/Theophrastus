"""The search for a bound that suffices keeps what it found on the way."""

import pytest

from theophrastus.domain import Evidence, Verdict
from theophrastus.engines.base import SpecificationError
from theophrastus.engines.unwinding import deepen, doublings, loop_bound

pytestmark = pytest.mark.anyio

LIMIT = loop_bound("a.c:3", 8)


def found(verdict: Verdict, *, limited: bool = False, seconds: float = 1) -> Evidence:
    assumptions = [LIMIT] if limited else []
    return Evidence(verdict=verdict, reason="", assumptions=assumptions, seconds=seconds)


async def search(*attempts: Evidence) -> tuple[Verdict, list[int]]:
    """Answers one attempt after the other and tells which bounds were tried."""
    tried: list[int] = []

    async def attempt(bound: int, _: int) -> tuple[Evidence, int]:
        tried.append(bound)
        return attempts[len(tried) - 1], bound

    evidence, _ = await deepen(attempt, doublings(8), 90)
    return evidence.verdict, tried


def test_doubles_the_bound_up_to_a_maximum() -> None:
    assert doublings(8) == [8, 16, 32, 64, 128, 256]
    assert doublings(100) == [100, 200]
    assert doublings(300) == [300]


@pytest.mark.parametrize("unwind", [0, -3])
def test_rejects_a_bound_that_allows_no_iteration(unwind: int) -> None:
    with pytest.raises(SpecificationError, match="not a bound of at least 1"):
        doublings(unwind)


async def test_deepens_the_search_while_the_bound_limits_it() -> None:
    passes = found(Verdict.BOUNDED_PASS, limited=True)
    assert await search(passes, passes, found(Verdict.PROVEN)) == (Verdict.PROVEN, [8, 16, 32])


async def test_a_violation_within_a_bound_ends_the_search() -> None:
    violation = found(Verdict.COUNTEREXAMPLE, limited=True)
    assert await search(violation, found(Verdict.INCONCLUSIVE)) == (Verdict.COUNTEREXAMPLE, [8])


@pytest.mark.parametrize("failure", [Verdict.INCONCLUSIVE, Verdict.ERROR])
async def test_a_deeper_search_that_fails_takes_nothing_back(failure: Verdict) -> None:
    passes = found(Verdict.BOUNDED_PASS, limited=True)
    assert await search(passes, found(failure)) == (Verdict.BOUNDED_PASS, [8, 16])
    limited = found(failure, limited=True)
    assert await search(passes, limited, limited, found(failure)) == (
        Verdict.BOUNDED_PASS,
        [8, 16, 32, 64],
    )


async def test_a_pass_replaces_an_earlier_failure() -> None:
    vacuous = found(Verdict.INCONCLUSIVE, limited=True)
    assert await search(vacuous, found(Verdict.PROVEN)) == (Verdict.PROVEN, [8, 16])


async def test_stops_when_the_time_is_used_up() -> None:
    slow = found(Verdict.BOUNDED_PASS, limited=True, seconds=89.5)
    assert await search(slow, found(Verdict.PROVEN)) == (Verdict.BOUNDED_PASS, [8])
