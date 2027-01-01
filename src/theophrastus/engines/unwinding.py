"""Raises the bound of a bounded model checker until it stops mattering or time runs out."""

from collections.abc import Awaitable, Callable, Iterable

from theophrastus.domain import Assumption, Evidence, Verdict
from theophrastus.engines.base import SpecificationError

DEFAULT = 8
_MAXIMUM = 256
_FAILED = {Verdict.INCONCLUSIVE, Verdict.ERROR}
_REASON = "Executions beyond this were not examined"


def loop_bound(place: str, unwind: int) -> Assumption:
    condition = f"The loop at {place} is unwound at most {unwind} times"
    return Assumption(kind="bound", condition=condition, reason=_REASON)


def recursion_bound(place: str, unwind: int) -> Assumption:
    condition = f"The recursion at {place} goes at most {unwind} calls deep"
    return Assumption(kind="bound", condition=condition, reason=_REASON)


def context_bound(contexts: int) -> Assumption:
    condition = f"Execution switches between threads at most {contexts} times"
    return Assumption(kind="bound", condition=condition, reason=_REASON)


def doublings(unwind: int) -> list[int]:
    """Returns the loop bounds to try, starting with `unwind`."""
    if unwind < 1:
        raise SpecificationError(f"`// unwind: {unwind}` is not a bound of at least 1.")
    bounds = [unwind]
    while bounds[-1] * 2 <= _MAXIMUM:
        bounds.append(bounds[-1] * 2)
    return bounds


def is_limited(evidence: Evidence) -> bool:
    return any(assumption.reason == _REASON for assumption in evidence.assumptions)


async def deepen[T](
    attempt: Callable[[int, int], Awaitable[tuple[Evidence, T]]],
    bounds: Iterable[int],
    seconds: int,
) -> tuple[Evidence, T]:
    """Calls `attempt(bound, seconds)` with growing bounds while the bound limits the result.

    A violation within a bound is a violation, and an attempt that fails says nothing against
    what a smaller bound found.
    """
    remaining = float(seconds)
    best: tuple[Evidence, T] | None = None
    for bound in bounds:
        evidence, output = await attempt(bound, max(int(remaining), 1))
        remaining -= evidence.seconds
        if best is None or evidence.verdict not in _FAILED or best[0].verdict in _FAILED:
            best = evidence, output
        found = evidence.verdict is Verdict.COUNTEREXAMPLE
        if found or not is_limited(evidence) or remaining <= 1:
            return best
    if best is None:
        raise ValueError("At least one bound is required.")
    return best
