"""Turns a run into a report, an evidence bundle and a JUnit file.

Nothing here is written by a model except text that is labelled as such.
"""

import io
import json
import zipfile
from collections import Counter
from collections.abc import Iterator, Mapping
from xml.etree import ElementTree

from theophrastus import __version__
from theophrastus.domain import (
    PASSES,
    VERDICT_MEANING,
    Assumption,
    Attempt,
    Evidence,
    Language,
    Property,
    Run,
    Verdict,
)
from theophrastus.engines.base import plural

_SUFFIXES = {"cbmc": ".c", "esbmc": ".cpp", "kani": ".rs", "verus": ".rs", "sby": ".v"}
_KINDS = {
    "precondition": "Callers must ensure",
    "bound": "Search limited to",
    "stub": "Replaced code",
    "model": "Engine model",
}
_ORIGINS = {
    "requested": "Requested",
    "added": "Added by Theophrastus",
    "existing": "Already in the sources",
    "narrowed": "Narrowed from an undecided property",
}


def label(verdict: Verdict | None) -> str:
    return str(verdict or "not verified").replace("_", " ").upper()


def summary(run: Run) -> str:
    """Counts verdicts. It never claims more than the individual results do."""
    counts = Counter(item.verdict for item in run.properties)
    if not counts:
        return "No property was verified."
    parts = [f"{counts[v]} {label(v)}" for v in [*Verdict, None] if counts[v]]
    return f"{plural(len(run.properties), 'property')} examined. {', '.join(parts)}."


def added_restrictions(item: Property) -> list[Assumption]:
    """Returns what a pass assumes that an earlier, violated specification did not."""
    decisive = item.decisive
    if decisive is None or decisive.evidence.verdict not in PASSES:
        return []
    earlier = [
        {assumption.condition for assumption in attempt.evidence.assumptions}
        for attempt in item.attempts[: item.attempts.index(decisive)]
        if attempt.evidence.verdict is Verdict.COUNTEREXAMPLE
    ]
    if not earlier:
        return []
    return [a for a in decisive.evidence.assumptions if a.condition not in earlier[-1]]


def markdown(run: Run, project: str, origin: str) -> str:
    return "\n\n".join(_sections(run, project, origin)) + "\n"


def _sections(run: Run, project: str, origin: str) -> Iterator[str]:
    yield f"# Verification report for {project}"
    yield summary(run)
    if run.error:
        yield f"**The run did not finish.** {run.error}"
    yield "\n".join(
        [
            "| | |",
            "| --- | --- |",
            f"| Objective | {_cell(run.objective)} |",
            f"| Sources | {_cell(origin)} |",
            f"| Snapshot | `sha256:{run.snapshot}` |",
            f"| Model | {_cell(run.model or 'None')} |",
            f"| Started | {run.created_at:%Y-%m-%d %H:%M} UTC |",
            f"| Theophrastus | {__version__} |",
        ]
    )
    if run.understanding:
        yield f"## Understanding\n\n{run.understanding}\n\n_Written by the model._"
    yield "## Results\n\n" + "\n".join(
        [
            "| Verdict | Property | Target | Engine | Priority |",
            "| --- | --- | --- | --- | --- |",
            *(
                f"| {label(p.verdict)} | {_cell(p.title)} | `{p.target.symbol}` | {p.engine} "
                f"| {p.priority} |"
                for p in run.properties
            ),
        ]
    )
    for item in run.properties:
        yield from _property(item)
    if run.questions:
        yield "## Questions\n\n" + "\n".join(
            f"- {q.question}\n  - Assumed: {q.assumption}"
            + (f"\n  - Answered: {q.answer}" if q.answer else "")
            for q in run.questions
        )
    if run.exclusions:
        yield "## Not verified\n\n" + "\n".join(
            f"- **{e.subject}** {e.reason}" for e in run.exclusions
        )
    yield "## Verdicts\n\n" + "\n".join(
        f"- **{label(verdict)}** {meaning}" for verdict, meaning in VERDICT_MEANING.items()
    )


def _property(item: Property) -> Iterator[str]:
    yield f"## {item.title}"
    yield item.statement
    facts = [f"- Verdict: **{label(item.verdict)}**", f"- Origin: {_ORIGINS[item.origin]}"]
    if item.basis.source:
        facts.append(f'- Intent: "{item.basis.quote}" in `{item.basis.source}`')
    else:
        facts.append("- Intent: inferred by the model and not documented. Please confirm it.")
    if item.priority_reason:
        facts.append(f"- Priority: {item.priority}. {item.priority_reason}")
    yield "\n".join(facts)
    decisive = item.decisive
    if decisive is None:
        return
    yield decisive.evidence.reason
    yield from _evidence(decisive.evidence)
    if restrictions := added_restrictions(item):
        yield (
            "**The property is violated without these restrictions**, which were added after the "
            "engine found a counterexample:\n\n"
            + "\n".join(f"- `{assumption.condition}`" for assumption in restrictions)
        )
    if decisive.diagnosis:
        yield f"### Diagnosis\n\n{decisive.diagnosis}\n\n_Written by the model._"
    if decisive.specification:
        yield f"### Specification\n\n```\n{decisive.specification}\n```"
    if item.fix is not None:
        yield (
            f"### Proposed correction\n\n{item.fix.explanation}\n\n```diff\n{item.fix.patch}```\n\n"
            f"The same specification applied to the corrected code: "
            f"**{label(item.fix.evidence.verdict)}**. The sources were not changed."
        )


def _evidence(evidence: Evidence) -> Iterator[str]:
    if evidence.assumptions:
        yield "### Assumptions\n\n" + "\n".join(
            f"- {_KINDS[a.kind]}: `{a.condition}`" + (f" ({a.reason})" if a.reason else "")
            for a in evidence.assumptions
        )
    if evidence.limitations:
        yield "### Limitations\n\n" + "\n".join(f"- {text}" for text in evidence.limitations)
    if example := evidence.counterexample:
        place = f" at `{example.location.path}:{example.location.line}`" if example.location else ""
        confirmed = (
            "Executing the compiled code with these inputs reproduced it."
            if example.replayed
            else "It was not reproduced by executing the code."
        )
        steps = "\n".join(
            f"- {step.label}: "
            + ", ".join(f"`{name} = {value}`" for name, value in step.values.items())
            for step in example.steps
        )
        yield f"### Counterexample\n\nViolates `{example.violated}`{place}. {confirmed}\n\n{steps}"
    if coverage := evidence.coverage:
        text = f"The engine reached {coverage.reached} of {coverage.total} locations of the target."
        if coverage.unreached_lines:
            text += f" Unreached lines: {', '.join(map(str, coverage.unreached_lines))}."
        yield text
    if evidence.checks:
        rows = "\n".join(
            f"- {check.status}: {check.description}"
            + (f" (`{check.location.path}:{check.location.line}`)" if check.location else "")
            for check in evidence.checks
        )
        title = plural(len(evidence.checks), "check")
        yield f"<details><summary>{title}</summary>\n\n{rows}\n\n</details>"
    tools = ", ".join(f"{name} {version}" for name, version in evidence.tools.items())
    yield f"Tools: {tools or 'none'}. Image: `{evidence.image}`. Time: {evidence.seconds:.1f} s."


def bundle(run: Run, project: str, origin: str, sources: Mapping[str, str]) -> bytes:
    """Packs everything needed to read, repeat and keep the verification.

    Unpacked next to the project, `theophrastus.toml` lets `theophrastus ci` repeat the checks
    without a model.
    """
    files = {
        "report.md": markdown(run, project, origin),
        "report.json": run.model_dump_json(indent=2),
        "junit.xml": junit(run),
        "theophrastus.toml": manifest(run),
    }
    for item in run.properties:
        folder = f"evidence/{item.id}"
        if item.fix is not None:
            files[f"fixes/{item.id}.patch"] = item.fix.patch
        for number, attempt in enumerate(item.attempts, 1):
            files.update(_attempt_files(f"{folder}/attempt-{number}", attempt))
        if item.decisive is not None and item.decisive.specification:
            files[specification_path(item)] = f"{item.decisive.specification}\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            archive.writestr(path, text)
        for path, text in sources.items():
            archive.writestr(f"sources/{path}", text.encode(errors="surrogateescape"))
    return buffer.getvalue()


def _attempt_files(folder: str, attempt: Attempt) -> dict[str, str]:
    evidence = attempt.evidence
    files = {f"{folder}/command.txt": f"{evidence.image}\n\n{evidence.command}\n"}
    if evidence.log:
        files[f"{folder}/log.txt"] = evidence.log
    for kind, group in (("inputs", evidence.inputs), ("artifacts", evidence.artifacts)):
        files.update({f"{folder}/{kind}/{name}": text for name, text in group.items()})
    return files


def specification_path(item: Property) -> str:
    engine = item.decisive.engine if item.decisive else item.engine
    suffix = f".{Language.LEAN}" if engine == "lean" else _SUFFIXES[engine]
    return f"verification/{item.id}{suffix}"


def manifest(run: Run) -> str:
    """Lists the properties that passed, so that later changes cannot break them unnoticed."""
    entries = []
    for item in run.properties:
        decisive = item.decisive
        if decisive is None or decisive.evidence.verdict not in PASSES:
            continue
        lines = [
            "[[property]]",
            f"title = {json.dumps(item.title)}",
            f"engine = {json.dumps(decisive.engine)}",
            f"file = {json.dumps(item.target.path)}",
            f"symbol = {json.dumps(item.target.symbol)}",
            f"concern = {json.dumps(item.concern)}",
            f"expect = {json.dumps(decisive.evidence.verdict)}",
        ]
        if decisive.specification:
            lines.append(f"specification = {json.dumps(specification_path(item))}")
        entries.append("\n".join(lines))
    return "\n\n".join(entries) + "\n"


def junit(run: Run) -> str:
    """Reports a counterexample as a failure and everything undecided as an error."""
    suite = ElementTree.Element("testsuite", name="theophrastus", tests=str(len(run.properties)))
    for item in run.properties:
        case = ElementTree.SubElement(
            suite,
            "testcase",
            classname=item.target.path,
            name=f"{item.target.symbol}: {item.title}",
        )
        verdict = item.verdict
        reason = item.decisive.evidence.reason if item.decisive else ""
        if verdict is Verdict.COUNTEREXAMPLE:
            ElementTree.SubElement(case, "failure", message=reason, type=label(verdict))
        elif verdict not in PASSES:
            ElementTree.SubElement(case, "error", message=reason, type=label(verdict))
        else:
            ElementTree.SubElement(case, "system-out").text = f"{label(verdict)}. {reason}"
    return ElementTree.tostring(suite, encoding="unicode", xml_declaration=True)


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")
