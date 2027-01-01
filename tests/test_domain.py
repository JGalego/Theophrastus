from theophrastus.domain import (
    Assumption,
    Attempt,
    Concern,
    Evidence,
    Property,
    Target,
    Verdict,
)


def settled(*attempts: tuple[Verdict, list[str]]) -> Property:
    """A property with one attempt for every verdict and the conditions it assumed."""
    return Property(
        title="In between",
        statement="The average lies between both values.",
        concern=Concern.CORRECTNESS,
        engine="cbmc",
        target=Target(path="a.c", symbol="average"),
        origin="added",
        status="done",
        attempts=[
            Attempt(
                engine="cbmc",
                specification=f"specification {number}",
                evidence=Evidence(
                    verdict=verdict,
                    reason=f"Result {number}.",
                    assumptions=[Assumption(kind="precondition", condition=c) for c in conditions],
                ),
            )
            for number, (verdict, conditions) in enumerate(attempts, 1)
        ],
    )


def test_an_error_does_not_hide_an_undecided_result() -> None:
    item = settled((Verdict.INCONCLUSIVE, []), (Verdict.ERROR, []))
    assert item.verdict is Verdict.INCONCLUSIVE
    assert item.decisive == item.attempts[0]


def test_a_property_has_no_verdict_until_it_is_settled() -> None:
    item = settled((Verdict.PROVEN, []))
    item.status = "running"
    assert item.verdict is None
    assert item.decisive == item.attempts[0]


def test_a_pass_never_hides_the_counterexamples_before_it() -> None:
    item = settled(
        (Verdict.COUNTEREXAMPLE, []),
        (Verdict.COUNTEREXAMPLE, ["a >= 0"]),
        (Verdict.PROVEN, ["a >= 0", "b >= 0"]),
    )
    assert item.verdict is Verdict.PROVEN
    assert item.earlier_violation == "Result 2."
    assert [a.condition for a in item.added_restrictions] == ["a >= 0", "b >= 0"]


def test_a_pass_that_assumes_nothing_new_still_names_the_counterexample() -> None:
    item = settled((Verdict.COUNTEREXAMPLE, ["a >= 0"]), (Verdict.BOUNDED_PASS, ["a >= 0"]))
    assert item.earlier_violation == "Result 1."
    assert item.added_restrictions == []


def test_a_counterexample_is_no_earlier_violation_of_itself() -> None:
    item = settled((Verdict.PROVEN, []), (Verdict.COUNTEREXAMPLE, []))
    assert item.verdict is Verdict.COUNTEREXAMPLE
    assert item.earlier_violation == ""
    assert item.added_restrictions == []
