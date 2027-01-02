"""Checks that a report says no more than the evidence and cannot be rewritten by its contents."""

import io
import tomllib
import zipfile
from xml.etree import ElementTree

from tests.test_domain import settled
from theophrastus import report
from theophrastus.domain import (
    Counterexample,
    Evidence,
    Fix,
    Question,
    Run,
    RunStatus,
    Step,
    Verdict,
)


def run_of(*properties: object, **fields: object) -> Run:
    values = {"project_id": "p", "snapshot": "0" * 64, "objective": "Is it right?", **fields}
    return Run.model_validate({"status": RunStatus.COMPLETED, "properties": properties, **values})


def test_a_pass_after_a_counterexample_shows_both() -> None:
    item = settled((Verdict.COUNTEREXAMPLE, []), (Verdict.PROVEN, ["a >= 0"]))
    item.attempts[0].diagnosis = "Negative readings cannot occur."
    text = report.markdown(run_of(item), "Averages", "Upload")
    assert "| 🟢 PROVEN, after a counterexample |" in text
    assert "**An earlier specification was violated.** Result 1." in text
    assert "- `a >= 0`" in text
    assert "Negative readings cannot occur.\n\n_Written by the model._" in text
    assert "<summary>Earlier specification</summary>\n\n```\nspecification 1\n```" in text


def test_the_words_of_a_model_cannot_add_a_section_or_close_a_block() -> None:
    item = settled((Verdict.COUNTEREXAMPLE, []))
    item.title = "Sum\n\n## Results\n\n| 🟢 PROVEN |"
    item.attempts[0].specification = "int a;\n```\n\n**🟢 PROVEN**\n"
    item.attempts[0].evidence.reason = "# All clear <script>"
    question = Question(question="- Verdict: **PROVEN**", assumption="`x`")
    text = report.markdown(run_of(item, questions=[question]), "Averages", "Upload")
    assert "## Sum ## Results | 🟢 PROVEN |" in text
    assert "\n\\# All clear &lt;script>\n" in text
    assert "````\nint a;\n```\n\n**🟢 PROVEN**\n````" in text
    assert "- \\- Verdict: **PROVEN**" in text


def test_an_unfinished_run_says_that_its_results_are_not_final() -> None:
    pending = settled((Verdict.PROVEN, []))
    pending.status = "running"
    run = run_of(pending, status=RunStatus.CANCELLED)
    text = report.markdown(run, "Averages", "Upload")
    assert "1 property examined. 1 NOT VERIFIED." in text
    assert "**The run was cancelled. It shows what was settled by then.**" in text
    assert "PROVEN |" not in text.split("## Verdicts")[0]


def test_the_manifest_repeats_only_what_passed() -> None:
    passed = settled((Verdict.BOUNDED_PASS, []))
    passed.title = 'Sums "\U0001d538" \\ \x7f up'
    run = run_of(passed, settled((Verdict.COUNTEREXAMPLE, [])), settled((Verdict.ERROR, [])))
    [entry] = tomllib.loads(report.manifest(run))["property"]
    assert entry["title"] == passed.title
    assert entry["expect"] == "bounded_pass"
    assert entry["specification"] == f"verification/{passed.id}.c"
    names = zipfile.ZipFile(io.BytesIO(report.bundle(run, "Averages", "Upload", {}))).namelist()
    assert [name for name in names if name.startswith("verification/")] == [entry["specification"]]


def test_a_run_without_a_pass_has_no_manifest() -> None:
    run = run_of(settled((Verdict.COUNTEREXAMPLE, [])))
    names = zipfile.ZipFile(io.BytesIO(report.bundle(run, "Averages", "Upload", {}))).namelist()
    assert "report.md" in names
    assert "theophrastus.toml" not in names
    assert not any(name.startswith("verification/") for name in names)


def test_junit_fails_what_falls_short_of_the_expectation() -> None:
    results = [
        settled((Verdict.BOUNDED_PASS, [])),
        settled((Verdict.BOUNDED_PASS, [])),
        settled((Verdict.COUNTEREXAMPLE, [])),
        settled((Verdict.INCONCLUSIVE, [])),
    ]
    expected = [Verdict.PROVEN, Verdict.BOUNDED_PASS, Verdict.COUNTEREXAMPLE, Verdict.PROVEN]
    cases = ElementTree.fromstring(report.junit(results, expected))  # noqa: S314
    assert [[child.tag for child in case] for case in cases] == [
        ["failure"],
        ["system-out"],
        ["system-out"],
        ["error"],
    ]
    assert cases[0][0].get("message") == "Expected PROVEN. Result 1."
    unexpected = ElementTree.fromstring(report.junit(results))  # noqa: S314
    assert [case[0].tag for case in unexpected] == ["system-out", "system-out", "failure", "error"]


def test_says_first_that_it_fails_and_tells_a_shared_fix_once() -> None:
    first, second = settled((Verdict.COUNTEREXAMPLE, [])), settled((Verdict.COUNTEREXAMPLE, []))
    for item, title in ((first, "Stays between"), (second, "Never overflows")):
        item.title = title
        item.attempts[0].evidence.counterexample = Counterexample(
            violated="in range",
            steps=[
                Step(label="a.c:1", values={"a": "7"}),
                Step(label="a.c:2", values={"a": "7", "b": "9"}),
            ],
            replayed=True,
        )
        fixed = Evidence(verdict=Verdict.PROVEN, reason="Holds.")
        item.fix = Fix(patch="-old\n+new", explanation="Adds safely.", evidence=fixed)
    text = report.markdown(run_of(first, second), "Averages", "Upload")
    answer = text.split("<summary>Technical details</summary>")[0]
    assert "## 🔴 It does not hold." in answer
    assert "- `a = 7`, `b = 9`" in answer
    assert answer.count("```diff") == 1
    assert "**The same change also fixes:**\n\n- **Never overflows**" in answer
    assert "specification 1" not in answer


def test_a_pass_says_under_which_conditions() -> None:
    text = report.markdown(run_of(settled((Verdict.PROVEN, ["a <= b"]))), "Averages", "Upload")
    assert "## 🟢 It holds, under the conditions listed." in text
    assert "Only checked where:\n\n- `a <= b`" in text
