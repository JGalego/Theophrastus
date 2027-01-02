"""The answer of a run, ahead of everything that led to it.

A report and a page both read this, so that they say the same. Nothing here is a judgement of its
own. Verdicts, values and conditions are the engines'. Explanations are the model's.
"""

from pydantic import BaseModel

from theophrastus.domain import PASSES, Property, Run, Step, Verdict

# What a reader has to act on comes first.
_RANK = {
    Verdict.COUNTEREXAMPLE: 0,
    Verdict.ERROR: 1,
    Verdict.INCONCLUSIVE: 2,
    Verdict.UNSUPPORTED: 3,
    None: 4,
    Verdict.BOUNDED_PASS: 5,
    Verdict.PROVEN: 6,
}
# An engine's own model of the machine is not a condition that a caller has to meet.
_CONDITIONS = {"precondition", "bound", "stub"}
_MOST_STEPS = 5


class Finding(BaseModel):
    """One property, reduced to what a person wants to know about it."""

    id: str
    title: str
    statement: str
    verdict: Verdict | None
    asked: bool
    inferred: bool
    """Nobody wrote it down. The model concluded that it was meant."""
    overruled: bool
    reason: str = ""
    example: list[Step] = []
    """The values that break it. One step without a label unless a value changes on the way."""
    replayed: bool = False
    explanation: str = ""
    patch: str = ""
    patch_explanation: str = ""
    patched: Verdict | None = None
    covered_by: str = ""
    """The finding whose correction is the same as this one's and passes here too."""
    conditions: list[str] = []
    limitations: list[str] = []


class Digest(BaseModel):
    verdict: Verdict | None
    """The worst verdict on what was asked for, or on everything if nothing was."""
    headline: str
    findings: list[Finding]


def digest(run: Run) -> Digest:
    findings = sorted(
        (_finding(item) for item in run.properties),
        key=lambda found: (_RANK[found.verdict], not found.asked),
    )
    _share_fixes(findings)
    relevant = [found for found in findings if found.asked] or findings
    verdict = min((found.verdict for found in relevant), key=_RANK.__getitem__, default=None)
    return Digest(
        verdict=verdict, headline=_headline(findings, relevant, verdict), findings=findings
    )


def _headline(findings: list[Finding], relevant: list[Finding], verdict: Verdict | None) -> str:
    if not findings:
        return "Nothing was verified."
    match verdict:
        case Verdict.COUNTEREXAMPLE:
            return "It does not hold."
        case Verdict.PROVEN | Verdict.BOUNDED_PASS:
            text = "It holds" if verdict is Verdict.PROVEN else "It holds within limits"
            if any(found.conditions for found in relevant):
                text += ", under the conditions listed"
            if any(found.overruled for found in relevant):
                text += ". An earlier check found a violation, so compare the two"
            if any(found.verdict is Verdict.COUNTEREXAMPLE for found in findings):
                text += ". Other checks found problems"
            return f"{text}."
        case _:
            return "It is not decided."


def _finding(item: Property) -> Finding:
    found = Finding(
        id=item.id,
        title=item.title,
        statement=item.statement,
        verdict=item.verdict,
        asked=item.origin == "requested",
        inferred=not item.basis.source,
        overruled=bool(item.overruled),
    )
    decisive = item.decisive
    if decisive is None:
        return found
    evidence = decisive.evidence
    found.reason = evidence.reason
    found.explanation = decisive.diagnosis
    found.conditions = [a.condition for a in evidence.assumptions if a.kind in _CONDITIONS]
    found.limitations = evidence.limitations
    if example := evidence.counterexample:
        found.example = _example(example.steps)
        found.replayed = example.replayed
    if item.fix is not None:
        found.patch = item.fix.patch
        found.patch_explanation = item.fix.explanation
        found.patched = item.fix.evidence.verdict
    return found


def _example(steps: list[Step]) -> list[Step]:
    values: dict[str, str] = {}
    for step in steps:
        for name, value in step.values.items():
            if values.setdefault(name, value) != value:
                # Signals change from one cycle to the next. The last ones lead to the violation.
                return steps[-_MOST_STEPS:]
    return [Step(label="", values=values)] if values else []


def _share_fixes(findings: list[Finding]) -> None:
    first: dict[str, str] = {}
    for found in findings:
        if found.patch and found.patched in PASSES:
            if found.patch in first:
                found.covered_by = first[found.patch]
            else:
                first[found.patch] = found.id
