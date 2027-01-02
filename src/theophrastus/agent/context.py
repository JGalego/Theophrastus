"""Selects what a model gets to read, within the limits of its context."""

import re
from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath

from theophrastus.agent.prompts import FOLLOW_UP
from theophrastus.analysis import CodeMap, Unit
from theophrastus.domain import Counterexample, Evidence, Exchange, Property, Run

_CHARACTERS_PER_TOKEN = 3
_DOCUMENTS = (".adoc", ".md", ".rst", ".txt")
_INCLUDE = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE)
_MAX_LOG = 3000
_MAX_STEPS = 24
_MIN_QUOTE = 3


class Context:
    """Renders parts of a project as prompt text."""

    def __init__(
        self,
        tokens: int,
        sources: Mapping[str, str],
        documents: Mapping[str, str],
        objective: str = "",
    ) -> None:
        # The answer gets a quarter of the context, and the instructions, the guide of an engine
        # and earlier attempts need room as well.
        budget = tokens * _CHARACTERS_PER_TOKEN // 2
        self._source_budget = budget * 2 // 3
        self._document_budget = budget // 3
        self._index_budget = self._source_budget // 4
        self._objective = objective
        self.sources = sources
        self.code = CodeMap(sources)
        # What the user handed in as a document wins over a project file of the same name.
        self.documents = {**_project_documents(sources), **documents}

    def fits(self, units: Iterable[Unit]) -> bool:
        paths = {unit.path for unit in units}
        return sum(len(self.sources[path]) for path in paths) <= self._source_budget

    def index(self, units: Iterable[Unit]) -> str:
        return "\n".join(_entry(unit) for unit in units)[: self._index_budget]

    def source(self, units: Iterable[Unit]) -> str:
        """Returns whole files as long as they fit, and then only the units themselves."""
        units = list(units)
        remaining = self._source_budget
        parts = []
        for path in dict.fromkeys(path for unit in units for path in self._files(unit)):
            text = self.sources[path]
            if len(text) > remaining:
                text = "\n\n".join(unit.text for unit in units if unit.path == path)[:remaining]
            if text:
                parts.append(f"## {path}\n\n```\n{text}\n```")
                remaining -= len(text)
        return "\n\n".join(parts)

    def related(self, unit: Unit) -> str:
        return self.source([unit, *self.code.dependencies(unit)])

    def references(self) -> str:
        if not self.documents:
            return "None."
        share = self._document_budget // len(self.documents)
        return "\n\n".join(f"## {name}\n\n{t[:share]}" for name, t in self.documents.items())

    def locate(self, quote: str) -> str:
        """Returns the name of the document or file that contains `quote`, ignoring layout.

        A word or two occur almost anywhere, so they do not count as a quote.
        """
        wanted = _flat(quote)
        if len(wanted.split()) < _MIN_QUOTE:
            return ""
        texts = {"The objective": self._objective, **self.documents, **self.sources}
        return next((name for name, text in texts.items() if wanted in _flat(text)), "")

    def _files(self, unit: Unit) -> list[str]:
        included = {PurePosixPath(p).name for p in _INCLUDE.findall(self.sources[unit.path])}
        headers = [path for path in self.sources if PurePosixPath(path).name in included]
        return [*headers, unit.path]


def identifier(unit: Unit) -> str:
    return f"{unit.path}:{unit.name}"


def follow_up(
    run: Run, sources: Mapping[str, str], earlier: Iterable[Exchange], question: str, tokens: int
) -> str:
    """Writes the prompt for a question about a finished run, within the limits of the context."""
    budget = tokens * _CHARACTERS_PER_TOKEN // 4
    results = [run.understanding, *(_account(item) for item in run.properties)]
    results += [f"Not verified: {e.subject}. {e.reason}" for e in run.exclusions]
    results += [
        f"Question: {q.question} Answer of the user: {q.answer}"
        if q.answer
        else f"Open question: {q.question} Assumed: {q.assumption}"
        for q in run.questions
    ]
    if run.error:
        results.append(f"The run failed: {run.error}")
    code = "\n\n".join(f"## {path}\n{text}" for path, text in sources.items())
    talk = "\n\n".join(f"User: {e.question}\nYou: {e.reply}" for e in earlier if e.question)
    return FOLLOW_UP.format(
        objective=run.objective,
        results="\n\n".join(filter(None, results))[:budget] or "None.",
        source=code[:budget] or "None.",
        earlier=talk[-budget:] or "Nothing.",
        question=question,
    )


def _account(item: Property) -> str:
    """Everything a run found out about one property, as text."""
    lines = [f"## {item.title}", item.statement, f"Verdict: {item.verdict or 'none'}"]
    for attempt in item.attempts:
        evidence = attempt.evidence
        lines.append(f"{attempt.engine}: {evidence.verdict}. {evidence.reason} {attempt.diagnosis}")
    if decisive := item.decisive:
        lines.append(f"Specification:\n{decisive.specification}")
        if found := decisive.evidence.counterexample:
            lines += [f"{step.label}: {step.values}" for step in found.steps[-_MAX_STEPS:]]
        lines += [f"Assumes: {a.condition}" for a in decisive.evidence.assumptions]
    if item.fix:
        lines.append(f"Proposed correction: {item.fix.explanation}\n{item.fix.patch}")
    return "\n".join(lines)


def previous_run(run: Run | None) -> str:
    """Summarises an earlier run so that the next one builds on it."""
    if run is None:
        return ""
    answers = [f"- {q.question} Answer: {q.answer}" for q in run.questions if q.answer]
    results = [f"- {p.title}: {p.verdict}" for p in run.properties if p.verdict]
    return "\n".join(
        [
            "# Previous run\n",
            f"Objective: {run.objective}\n{run.understanding}\n",
            "Answers from the user:",
            *(answers or ["- None"]),
            "\nAlready examined. Do not propose these again unless an answer changes them:",
            *(results or ["- None"]),
            "\n",
        ]
    )


def describe_result(evidence: Evidence) -> str:
    """Tells a model everything it needs to improve a specification."""
    parts = [evidence.reason]
    if evidence.counterexample is not None:
        parts.append(describe_counterexample(evidence.counterexample))
    if evidence.log:
        parts.append(f"Output of the engine:\n{evidence.log[:_MAX_LOG]}")
    return "\n".join(parts)


def describe_counterexample(example: Counterexample) -> str:
    place = f" at {example.location.path}:{example.location.line}" if example.location else ""
    steps = [
        f"{step.label}: " + ", ".join(f"{name} = {value}" for name, value in step.values.items())
        for step in example.steps
    ]
    if len(steps) > _MAX_STEPS:
        steps = [*steps[: _MAX_STEPS // 2], "...", *steps[-_MAX_STEPS // 2 :]]
    return "\n".join([f"Violated: {example.violated}{place}", *steps])


def _entry(unit: Unit) -> str:
    traits = f" [{', '.join(sorted(unit.traits))}]" if unit.traits else ""
    comment = " ".join(unit.comment.split())[:200]
    return f"- `{identifier(unit)}`{traits} {unit.signature[:200]} {comment}".rstrip()


def _project_documents(sources: Mapping[str, str]) -> dict[str, str]:
    paths = [path for path in sources if path.lower().endswith(_DOCUMENTS)]
    paths.sort(key=lambda path: (path.count("/"), path))
    return {path: sources[path] for path in paths[:8]}


def _flat(text: str) -> str:
    """Drops comment markers and layout, so that a quote may span several comment lines."""
    return " ".join(re.sub(r"[/*#]+", " ", text).split()).lower()
