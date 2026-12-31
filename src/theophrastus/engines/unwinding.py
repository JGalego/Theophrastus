"""Raises the bound of a bounded model checker until it stops mattering or time runs out."""

from collections.abc import Awaitable, Callable, Iterable

from theophrastus.domain import Assumption, Evidence, Verdict

DEFAULT = 8
_MAXIMUM = 256
_FAILED = {Verdict.INCONCLUSIVE, Verdict.ERROR}
_REASON = "Executions beyond this were not examined"


def loop_bound(place: str, unwind: int) -> Assumption:
    condition = f"The loop at {place} is unwound at most {unwind} times"
    return Assumption(kind="bound", condition=condition, reason=_REASON)


def context_bound(contexts: int) -> Assumption:
    condition = f"Execution switches between threads at most {contexts} times"
    return Assumption(kind="bound", condition=condition, reason=_REASON)


def doublings(unwind: int) -> list[int]:
    """Returns the loop bounds to try, starting with `unwind`."""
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
    """Calls `attempt(bound, seconds)` with growing bounds while the bound limits the result."""
    remaining = float(seconds)
    best: tuple[Evidence, T] | None = None
    for bound in bounds:
        evidence, output = await attempt(bound, max(int(remaining), 1))
        remaining -= evidence.seconds
        limited = is_limited(evidence)
        if best is not None and not limited and evidence.verdict in _FAILED:
            return best
        best = evidence, output
        if not limited or remaining <= 1:
            return best
    if best is None:
        raise ValueError("At least one bound is required.")
    return best
