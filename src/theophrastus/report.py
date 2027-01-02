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
from dataclasses import dataclass
from itertools import zip_longest
from xml.etree import ElementTree

from theophrastus import __version__
from theophrastus.digest import Finding, digest
from theophrastus.domain import (
    PASSES,
    VERDICT_EMOJI,
    VERDICT_MEANING,
    Attempt,
    Event,
    Evidence,
    Exchange,
    Language,
    Property,
    Run,
    RunStatus,
    Step,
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
_TAG = re.compile(r"<(?=[A-Za-z/!?])")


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


@dataclass(frozen=True)
class Turn:
    """A run of a conversation with its progress and every call to a model."""

    run: Run
    events: Sequence[Event]
    exchanges: Sequence[Exchange]


def transcript(turns: Sequence[Turn], project: str, origin: str, *, full: bool) -> str:
    """Puts a conversation into one text that can be passed on.

    It holds the answers. A full one also holds the technical details, every step, every attempt
    and everything that was said to and by a model.
    """
    return "\n\n".join(_transcript(turns, project, origin, full)) + "\n"


def _transcript(turns: Sequence[Turn], project: str, origin: str, full: bool) -> Iterator[str]:
    yield f"# {_line(project)}"
    yield "Only the engines issue verdicts. What a model wrote is marked as its own."
    for turn in turns:
        yield from _answer(turn.run)
        if full:
            yield _folded("Technical details", list(_details(turn.run, origin)))
            if turn.events:
                steps = "\n".join(
                    f"- {event.at:%H:%M:%S} {_line(event.message)}" for event in turn.events
                )
                yield _folded("Every step", [steps])
            yield from _attempts(turn.run)
        for exchange in turn.exchanges:
            if exchange.question:
                model = _line(exchange.model or "the model")
                yield f"## You asked: {_line(exchange.question)}"
                yield f"{_fenced(exchange.reply, 'text')}\n\n_From {model}, not a verdict._"
            if full:
                yield from _exchange(exchange)


def _attempts(run: Run) -> Iterator[str]:
    for item in run.properties:
        for number, attempt in enumerate(item.attempts, 1):
            evidence = attempt.evidence
            parts = [_line(evidence.reason)]
            if attempt.diagnosis:
                parts.append(f"{_line(attempt.diagnosis)}\n\n{_MODEL}")
            if attempt.specification:
                parts.append(_fenced(attempt.specification))
            if evidence.command:
                parts.append(_fenced(evidence.command, "sh"))
            if evidence.log:
                parts.append(_fenced(evidence.log, "text"))
            title = f"{item.title}, attempt {number} with {attempt.engine}"
            yield _folded(f"{_line(title)}: {label(evidence.verdict)}", parts)


def _exchange(exchange: Exchange) -> Iterator[str]:
    """A call to a model. The reply to a question has already been shown."""
    parts = []
    if not exchange.question:
        parts += ["Reply:", _fenced(_indented(exchange.reply), "text")]
    if exchange.thinking:
        parts += ["Thinking:", _fenced(exchange.thinking, "text")]
    parts += ["Prompt:", _fenced(exchange.prompt, "text")]
    model = _line(exchange.model or "the model")
    facts = f"{model}, {exchange.tokens} tokens, {exchange.seconds:.1f} s"
    yield _folded(f"Call {exchange.sequence} to {facts}", parts)


def _indented(reply: str) -> str:
    """Breaks a reply in JSON into lines."""
    try:
        return json.dumps(json.loads(reply), indent=2, ensure_ascii=False)
    except ValueError:
        return reply


def _folded(summary: str, parts: Sequence[str]) -> str:
    body = "\n\n".join(parts)
    return f"<details><summary>{summary}</summary>\n\n{body}\n\n</details>"


def markdown(run: Run, project: str, origin: str) -> str:
    """The answer first and in plain words, then everything it rests on, folded away."""
    sections = [f"# Verification report for {_line(project)}", *_answer(run)]
    sections.append(_folded("Technical details", list(_details(run, origin))))
    return "\n\n".join(sections) + "\n"


def _answer(run: Run) -> Iterator[str]:
    """What a reader wants to know, in the order in which they want to know it."""
    found = digest(run)
    yield f"> {_line(run.objective)}"
    yield f"## {VERDICT_EMOJI[found.verdict] if found.verdict else '⚪'} {found.headline}"
    yield summary(run)
    if unfinished := state(run):
        yield f"**{_line(unfinished)}**"
    properties = {item.id: item for item in run.properties}
    if found.findings:
        yield "\n".join(
            [
                "| Result | Property |",
                "| --- | --- |",
                *(
                    f"| {label(f.verdict)}{', after a counterexample' if f.overruled else ''} "
                    f"| {_cell(f.title)} |"
                    for f in found.findings
                ),
            ]
        )
    for finding in found.findings:
        if finding.covered_by:
            continue
        yield from _told(finding, properties[finding.id])
        if also := [other for other in found.findings if other.covered_by == finding.id]:
            yield "**The same change also fixes:**\n\n" + "\n".join(
                f"- **{_line(other.title)}** {_line(other.reason)}{_values(other.example)}"
                for other in also
            )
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
    if used := {f.verdict for f in found.findings if f.verdict}:
        yield "## Verdicts\n\n" + "\n".join(
            f"- **{label(verdict)}** {meaning}"
            for verdict, meaning in VERDICT_MEANING.items()
            if verdict in used
        )


def _told(found: Finding, item: Property) -> Iterator[str]:
    yield f"## {_line(found.title)}"
    yield f"**{label(found.verdict)}**. {_line(found.statement)}"
    if found.reason:
        yield _line(found.reason)
    if found.inferred:
        yield "Intent: inferred by the model and not documented. Please confirm it."
    yield from _overruled(item)
    if found.example:
        confirmed = (
            "Running the compiled code with these values did the same."
            if found.replayed
            else "Running the code did not reproduce it."
        )
        rows = "\n".join(
            f"- {f'{_line(step.label)}: ' if step.label else ''}{_assigned(step.values)}"
            for step in found.example
        )
        yield f"**Fails with:**\n\n{rows}\n\n{confirmed}"
    if found.explanation:
        yield f"**Why.** {_line(found.explanation)}\n\n{_MODEL}"
    if found.patch:
        told = f" {_line(found.patch_explanation)}\n\n{_MODEL}" if found.patch_explanation else ""
        yield f"**Suggested fix.**{told}\n\n{_fenced(found.patch, 'diff')}"
        yield (
            f"With this fix the same check gives **{label(found.patched)}**. "
            "The sources were not changed."
        )
    if found.conditions:
        yield "Only checked where:\n\n" + "\n".join(f"- {_code(c)}" for c in found.conditions)
    if found.limitations:
        yield "Limits of the check:\n\n" + "\n".join(f"- {_line(t)}" for t in found.limitations)


def _assigned(values: Mapping[str, str]) -> str:
    return ", ".join(_code(f"{name} = {value}") for name, value in values.items())


def _values(example: Sequence[Step]) -> str:
    return f" With {_assigned(example[-1].values)}." if example else ""


def _details(run: Run, origin: str) -> Iterator[str]:
    """What an expert needs to repeat or to doubt the answer."""
    yield "\n".join(
        [
            "| | |",
            "| --- | --- |",
            f"| Sources | {_cell(origin)} |",
            f"| Snapshot | `sha256:{run.snapshot}` |",
            f"| Model | {_cell(run.model or 'None')} |",
            f"| Started | {run.created_at:%Y-%m-%d %H:%M} UTC |",
            f"| Theophrastus | {__version__} |",
        ]
    )
    if run.understanding:
        yield f"### Understanding\n\n{_line(run.understanding)}\n\n{_MODEL}"
    for item in run.properties:
        yield from _property(item)


def _property(item: Property) -> Iterator[str]:
    yield f"### {_line(item.title)}"
    decisive = item.decisive
    facts = [f"- Origin: {_ORIGINS[item.origin]}"]
    if item.basis.source:
        facts.append(f'- Intent: "{_line(item.basis.quote)}" in {_code(item.basis.source)}')
    facts.append(f"- Target: {_code(item.target.symbol)} in {_code(item.target.path)}")
    facts.append(f"- Engine: {decisive.engine if decisive else item.engine}")
    if item.priority_reason:
        facts.append(f"- Priority: {item.priority}. {_line(item.priority_reason)}")
    yield "\n".join(facts)
    if decisive is None:
        return
    yield from _evidence(decisive.evidence)
    if decisive.specification:
        yield f"#### Specification\n\n{_fenced(decisive.specification)}"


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
        yield "#### Assumptions\n\n" + "\n".join(
            f"- {_KINDS[a.kind]}: {_code(a.condition)}"
            + (f" ({_line(a.reason)})" if a.reason else "")
            for a in evidence.assumptions
        )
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
        yield f"#### Counterexample\n\nViolates {violated}{place}. {confirmed}\n\n{steps}"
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
    # Only what could start a tag. `a <= b` stays readable as plain text.
    flat = _TAG.sub("&lt;", " ".join(text.split()))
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
