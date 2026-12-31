from theophrastus.domain import Attempt, Concern, Evidence, Property, Target, Verdict


def test_an_error_does_not_hide_an_undecided_result() -> None:
    attempts = [
        Attempt(engine=engine, specification="", evidence=Evidence(verdict=verdict, reason=""))
        for engine, verdict in (("cbmc", Verdict.INCONCLUSIVE), ("esbmc", Verdict.ERROR))
    ]
    item = Property(
        title="In between",
        statement="The average lies between both values.",
        concern=Concern.CORRECTNESS,
        engine="cbmc",
        target=Target(path="a.c", symbol="average"),
        origin="added",
        attempts=attempts,
    )
    assert item.verdict is Verdict.INCONCLUSIVE
    assert item.decisive == attempts[0]
