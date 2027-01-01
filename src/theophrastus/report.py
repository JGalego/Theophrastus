"""Turns a run into a report, an evidence bundle and a JUnit file.

Verdicts, assumptions and evidence come from the engines. Properties, explanations and questions
are the words of a model or of the sources. They are kept on one line each, so that none of them
can pass for a part of the report that an engine stands behind.
"""

import io
import json
import re
import zipfile
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from itertools import zip_longest
from xml.etree import ElementTree

from theophrastus import __version__
from theophrastus.domain import (
    PASSES,
    VERDICT_EMOJI,
    VERDICT_MEANING,
    Attempt,
    Evidence,
    Language,
    Property,
    Run,
    RunStatus,
    Verdict,
    meets,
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
_STATES = {
    RunStatus.QUEUED: "The run has not started.",
    RunStatus.RUNNING: "The run is not finished. Its results can still change.",
    RunStatus.CANCELLED: "The run was cancelled. It shows what was settled by then.",
    RunStatus.FAILED: "The run did not finish.",
}
_MODEL = "_Written by the model._"
_BLOCK_MARKERS = tuple("#>-+*=|~`")


def label(verdict: Verdict | None) -> str:
    return f"{VERDICT_EMOJI[verdict]} {_plain(verdict)}" if verdict else _plain(verdict)


def _plain(verdict: Verdict | None) -> str:
    return str(verdict or "not verified").replace("_", " ").upper()


def summary(run: Run) -> str:
    """Counts verdicts. It never claims more than the individual results do."""
    counts = Counter(item.verdict for item in run.properties)
    if not counts:
        return "No property was verified."
    parts = [f"{counts[v]} {label(v)}" for v in [*Verdict, None] if counts[v]]
    return f"{plural(len(run.properties), 'property')} examined. {', '.join(parts)}."


def state(run: Run) -> str:
    """Says why the results are not final, or nothing for a run that is complete."""
    return f"{_STATES.get(run.status, '')} {run.error}".strip()


def markdown(run: Run, project: str, origin: str) -> str:
    return "\n\n".join(_sections(run, project, origin)) + "\n"


def _sections(run: Run, project: str, origin: str) -> Iterator[str]:
    yield f"# Verification report for {_line(project)}"
    yield summary(run)
    if unfinished := state(run):
        yield f"**{_line(unfinished)}**"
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
        yield f"## Understanding\n\n{_line(run.understanding)}\n\n{_MODEL}"
    yield "## Results\n\n" + "\n".join(
        [
            "| Verdict | Property | Target | Engine | Priority |",
            "| --- | --- | --- | --- | --- |",
            *(
                f"| {label(p.verdict)}{', after a counterexample' if p.overruled else ''} "
                f"| {_cell(p.title)} | {_code(p.target.symbol)} "
                f"| {p.decisive.engine if p.decisive else p.engine} | {p.priority} |"
                for p in run.properties
            ),
        ]
    )
    for item in run.properties:
        yield from _property(item)
    if run.questions:
        yield "## Questions\n\n" + "\n".join(
            f"- {_line(q.question)}\n  - Assumed: {_line(q.assumption)}"
            + (f"\n  - Answered: {_line(q.answer)}" if q.answer else "")
            for q in run.questions
        )
    if run.exclusions:
        yield "## Not verified\n\n" + "\n".join(
            f"- **{_line(e.subject)}** {_line(e.reason)}" for e in run.exclusions
        )
    yield "## Verdicts\n\n" + "\n".join(
        f"- **{label(verdict)}** {meaning}" for verdict, meaning in VERDICT_MEANING.items()
    )


def _property(item: Property) -> Iterator[str]:
    yield f"## {_line(item.title)}"
    yield _line(item.statement)
    facts = [f"- Verdict: **{label(item.verdict)}**", f"- Origin: {_ORIGINS[item.origin]}"]
    if item.basis.source:
        facts.append(f'- Intent: "{_line(item.basis.quote)}" in {_code(item.basis.source)}')
    else:
        facts.append("- Intent: inferred by the model and not documented. Please confirm it.")
    if item.priority_reason:
        facts.append(f"- Priority: {item.priority}. {_line(item.priority_reason)}")
    yield "\n".join(facts)
    decisive = item.decisive
    if decisive is None:
        return
    yield _line(decisive.evidence.reason)
    yield from _overruled(item)
    yield from _evidence(decisive.evidence)
    if decisive.diagnosis:
        yield f"### Diagnosis\n\n{_line(decisive.diagnosis)}\n\n{_MODEL}"
    if decisive.specification:
        yield f"### Specification\n\n{_fenced(decisive.specification)}"
    if item.fix is not None:
        explanation = (
            f"{_line(item.fix.explanation)}\n\n{_MODEL}\n\n" if item.fix.explanation else ""
        )
        yield (
            f"### Proposed correction\n\n{explanation}{_fenced(item.fix.patch, 'diff')}\n\n"
            f"The same specification applied to the corrected code: "
            f"**{label(item.fix.evidence.verdict)}**. The sources were not changed."
        )


def _overruled(item: Property) -> Iterator[str]:
    """Shows the counterexample that a pass followed. An engine found it, and only a model judged
    that its specification was the mistake."""
    if not item.overruled:
        return
    earlier = item.overruled[-1]
    yield (
        f"**An earlier specification was violated.** {_line(earlier.evidence.reason)} The model "
        "judged that specification wrong and wrote the one below. No engine decided that, so "
        "compare the two before you rely on this result."
    )
    if item.added_restrictions:
        yield "The later specification added these restrictions:\n\n" + "\n".join(
            f"- {_code(assumption.condition)}" for assumption in item.added_restrictions
        )
    if earlier.diagnosis:
        yield f"{_line(earlier.diagnosis)}\n\n{_MODEL}"
    specification = _fenced(earlier.specification)
    yield f"<details><summary>Earlier specification</summary>\n\n{specification}\n\n</details>"


def _evidence(evidence: Evidence) -> Iterator[str]:
    if evidence.assumptions:
        yield "### Assumptions\n\n" + "\n".join(
            f"- {_KINDS[a.kind]}: {_code(a.condition)}"
            + (f" ({_line(a.reason)})" if a.reason else "")
            for a in evidence.assumptions
        )
    if evidence.limitations:
        yield "### Limitations\n\n" + "\n".join(f"- {_line(text)}" for text in evidence.limitations)
    if example := evidence.counterexample:
        place = f" at `{example.location.path}:{example.location.line}`" if example.location else ""
        confirmed = (
            "Executing the compiled code with these inputs reproduced it."
            if example.replayed
            else "It was not reproduced by executing the code."
        )
        steps = "\n".join(
            f"- {_line(step.label)}: "
            + ", ".join(_code(f"{name} = {value}") for name, value in step.values.items())
            for step in example.steps
        )
        violated = _code(example.violated)
        yield f"### Counterexample\n\nViolates {violated}{place}. {confirmed}\n\n{steps}"
    if coverage := evidence.coverage:
        text = f"The engine reached {coverage.reached} of {coverage.total} locations of the target."
        if coverage.unreached_lines:
            text += f" Unreached lines: {', '.join(map(str, coverage.unreached_lines))}."
        yield text
    if evidence.checks:
        rows = "\n".join(
            f"- {check.status}: {_line(check.description)}"
            + (f" (`{check.location.path}:{check.location.line}`)" if check.location else "")
            for check in evidence.checks
        )
        title = plural(len(evidence.checks), "check")
        yield f"<details><summary>{title}</summary>\n\n{rows}\n\n</details>"
    tools = ", ".join(f"{name} {version}" for name, version in evidence.tools.items())
    yield f"Tools: {tools or 'none'}. Image: `{evidence.image}`. Time: {evidence.seconds:.1f} s."


def bundle(run: Run, project: str, origin: str, sources: Mapping[str, str]) -> bytes:
    """Packs everything needed to read, repeat and keep the verification.

    Unpacked into the directory that was verified, `theophrastus.toml` lets `theophrastus ci`
    repeat the checks without a model. It is left out when nothing passed.
    """
    files = {
        "report.md": markdown(run, project, origin),
        "report.json": run.model_dump_json(indent=2),
        "junit.xml": junit(run.properties),
    }
    if kept := manifest(run):
        files["theophrastus.toml"] = kept
    for item in run.properties:
        folder = f"evidence/{item.id}"
        if item.fix is not None:
            files[f"fixes/{item.id}.patch"] = item.fix.patch
        for number, attempt in enumerate(item.attempts, 1):
            files.update(_attempt_files(f"{folder}/attempt-{number}", attempt))
    for item, decisive in _passed(run):
        if decisive.specification:
            files[specification_path(item)] = f"{decisive.specification}\n"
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
    for item, decisive in _passed(run):
        lines = [
            "[[property]]",
            f"title = {_toml(item.title)}",
            f"engine = {_toml(decisive.engine)}",
            f"file = {_toml(item.target.path)}",
            f"symbol = {_toml(item.target.symbol)}",
            f"concern = {_toml(item.concern)}",
            f"expect = {_toml(decisive.evidence.verdict)}",
        ]
        if decisive.specification:
            lines.append(f"specification = {_toml(specification_path(item))}")
        entries.append("\n".join(lines) + "\n")
    return "\n".join(entries)


def _passed(run: Run) -> Iterator[tuple[Property, Attempt]]:
    for item in run.properties:
        if item.decisive is not None and item.verdict in PASSES:
            yield item, item.decisive


def _toml(text: str) -> str:
    """Quotes a string. TOML reads the escapes of JSON, except those for half a character."""
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def junit(properties: Sequence[Property], expected: Sequence[Verdict] = ()) -> str:
    """Reports a result that falls short as a failure if it is decided and as an error if not.

    A pass is wanted unless `expected` says otherwise for the property at the same position.
    """
    suite = ElementTree.Element("testsuite", name="theophrastus", tests=str(len(properties)))
    for item, wanted in zip_longest(properties, expected):
        case = ElementTree.SubElement(
            suite,
            "testcase",
            classname=item.target.path,
            name=f"{item.target.symbol}: {item.title}",
        )
        verdict = item.verdict
        reason = item.decisive.evidence.reason if item.decisive else ""
        if wanted is not None and not meets(verdict, wanted):
            reason = f"Expected {_plain(wanted)}. {reason}"
        elif wanted is not None or verdict in PASSES:
            ElementTree.SubElement(case, "system-out").text = f"{_plain(verdict)}. {reason}"
            continue
        kind = "failure" if verdict in (*PASSES, Verdict.COUNTEREXAMPLE) else "error"
        ElementTree.SubElement(case, kind, message=reason, type=_plain(verdict))
    return ElementTree.tostring(suite, encoding="unicode", xml_declaration=True)


def _cell(text: str) -> str:
    return _line(text).replace("|", "\\|")


def _line(text: str) -> str:
    """Keeps words from a model or a source file in one paragraph of plain text."""
    flat = " ".join(text.split()).replace("<", "&lt;")
    return f"\\{flat}" if flat.startswith(_BLOCK_MARKERS) else flat


def _code(text: str) -> str:
    """Marks text as code, whatever backticks it holds."""
    flat = " ".join(text.split())
    ticks = _ticks(flat, 1)
    pad = " " if flat.startswith("`") or flat.endswith("`") else ""
    return f"{ticks}{pad}{flat}{pad}{ticks}"


def _fenced(text: str, language: str = "") -> str:
    ticks = _ticks(text, 3)
    return f"{ticks}{language}\n{text.rstrip()}\n{ticks}"


def _ticks(text: str, least: int) -> str:
    """Returns a row of backticks longer than any in the text."""
    longest = max(map(len, re.findall("`+", text)), default=0)
    return "`" * max(least, longest + 1)
