"""Plans properties, settles them one by one and corrects the defects it finds."""

import asyncio
import difflib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from theophrastus.agent import prompts
from theophrastus.agent.answers import (
    Choice,
    Diagnosis,
    Explanation,
    FileName,
    Narrowing,
    Plan,
    PlannedProperty,
    Review,
    Selection,
)
from theophrastus.agent.context import (
    Context,
    describe_counterexample,
    describe_result,
    identifier,
    previous_run,
)
from theophrastus.analysis import CodeMap, Unit, language_of
from theophrastus.domain import (
    CONCLUSIVE,
    PASSES,
    Attempt,
    Basis,
    Concern,
    Evidence,
    Exclusion,
    Fix,
    Language,
    Priority,
    Property,
    Question,
    Run,
    Target,
    Verdict,
    readable,
)
from theophrastus.engines.base import Engine, Task, plural
from theophrastus.models import Model, ModelError, UnfinishedError
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree

_MAX_UNITS = 12
_MAX_PARTS = 3
_FIX_ATTEMPTS = 2
_FILE_NAME = re.compile(r"[\w.-]+")
_DEFAULT_ENGINES = {
    Language.C: "cbmc",
    Language.CPP: "esbmc",
    Language.RUST: "kani",
    Language.VERILOG: "sby",
    Language.LEAN: "lean",
}
_ALTERNATIVES = {"cbmc": "esbmc", "esbmc": "cbmc", "verus": "kani"}
_UNDECIDED = (Verdict.INCONCLUSIVE, Verdict.UNSUPPORTED)
"""An error says that no specification was usable, and a narrower property does not help then."""
_UNCORRECTED = (
    "No correction passed the specification. Check that it asks for what you meant, because the "
    "mistake can also be there."
)
_WRITTEN = (
    "The model wrote this file from the objective. Nobody has checked that it is what you meant."
)
_ORDER = list(Priority)

type Report = Callable[[str, str | None], None]


@dataclass(frozen=True)
class Tools:
    model: Model
    engines: Mapping[str, Engine]
    settings: Settings


class Investigation:
    """One run. It updates `run` in place and calls `report` after every step."""

    def __init__(
        self,
        run: Run,
        sources: SourceTree,
        previous: Run | None,
        tools: Tools,
        report: Report,
    ) -> None:
        self.sources = sources
        self._run = run
        self._previous = previous
        self._model = tools.model
        self._engines = tools.engines
        self._settings = tools.settings
        self._report = report
        self._context = self._read(sources)

    async def conduct(self) -> None:
        if not self.sources:
            await self._implement()
        units = self._context.code.units
        if not units:
            reason = "None of its files defines a function or module in a supported language."
            self._run.exclusions.append(Exclusion(subject="The submission", reason=reason))
            self._report(reason, None)
            return
        paths = {unit.path for unit in units}
        place = plural(len(paths), "file") if len(paths) > 1 else "".join(paths)
        self._report(f"Found {plural(len(units), 'unit')} in {place}.", None)
        existing = [_existing(unit) for unit in units if unit.engine]
        self._run.properties += existing
        for item in existing:
            await self._settle(item)
        plan = self._restate if self._settings.properties == 1 else self._plan
        planned = await plan([unit for unit in units if not unit.engine])
        self._run.properties += planned
        for item in planned:
            await self._settle(item)

    def _read(self, sources: SourceTree) -> Context:
        return Context(
            self._settings.model_context, sources, self._run.documents, self._run.objective
        )

    async def _implement(self) -> None:
        """Writes the code first when the user only submitted a description of it."""
        self._report("The submission holds no code. Writing it first.", None)
        documents = self._context.references()
        objective = self._run.objective
        answer = await self._model.answer(
            f"Choose a file name for this program unit.\n\n{objective}", FileName
        )
        name = PurePosixPath(answer.path).name
        path = name if _FILE_NAME.fullmatch(name) and language_of(name) else "main.c"
        prompt = prompts.IMPLEMENT.format(
            language=language_of(path), objective=objective, documents=documents
        )
        self.sources = SourceTree({path: await self._model.code(prompt)})
        self._context = self._read(self.sources)
        self._run.exclusions.append(Exclusion(subject=path, reason=_WRITTEN))

    async def _restate(self, units: list[Unit]) -> list[Property]:
        """Takes the objective as the property, which leaves a small model less to get wrong."""
        if not units:
            return []
        objective, unit = self._run.objective, units[0]
        if len(units) > 1:
            self._report("Choosing what to verify.", None)
            names = [identifier(unit) for unit in units]
            source = self._context.source(units)
            prompt = prompts.CHOOSE.format(objective=objective, source=source)
            choice = await self._model.answer(prompt, Choice.among(names))
            unit = next(self._resolve([choice.unit], units), unit)
        return [
            Property(
                title=unit.name,
                statement=objective,
                concern=Concern.CORRECTNESS,
                engine=self._default_engine(unit.language),
                target=unit.target,
                origin="requested",
                basis=Basis(quote=objective, source="The objective"),
                priority=Priority.HIGH,
                priority_reason="The objective asks for it.",
            )
        ]

    async def _plan(self, units: list[Unit]) -> list[Property]:
        if not units:
            return []
        context = self._context
        chosen = units
        if not context.fits(units):
            self._report("Selecting the units that matter for the objective.", None)
            prompt = prompts.SELECT.format(
                objective=self._run.objective, index=context.index(units), limit=_MAX_UNITS
            )
            selection = await self._model.answer(prompt, Selection)
            chosen = list(self._resolve(selection.units, units))[:_MAX_UNITS] or units[:_MAX_UNITS]
        self._report("Planning what to verify.", None)
        languages = {unit.language for unit in chosen} | {Language.LEAN}
        available = [e for e in self._engines.values() if e.languages & languages]
        plan = await self._model.answer(
            prompts.PLAN.format(
                objective=self._run.objective,
                context=previous_run(self._previous),
                engines="\n".join(f"- `{engine.name}`: {engine.strengths}" for engine in available),
                documents=context.references(),
                index=context.index(chosen),
                source=context.source(chosen),
                limit=self._settings.properties,
            ),
            Plan.limited(
                self._settings.properties,
                [identifier(unit) for unit in chosen],
                [engine.name for engine in available],
            ),
        )
        self._run.understanding = plan.understanding
        self._run.questions = [
            Question(question=q.question, assumption=q.assumption) for q in plan.questions
        ]
        self._run.exclusions += [
            Exclusion(subject=e.subject, reason=e.reason) for e in plan.exclusions
        ]
        planned = []
        for proposal in plan.properties[: self._settings.properties]:
            unit = next(self._resolve([proposal.unit], units), None)
            if unit is None:
                reason = f"The plan refers to `{proposal.unit}`, which the sources do not define."
                self._run.exclusions.append(Exclusion(subject=proposal.title, reason=reason))
            else:
                planned.append(self._property(proposal, unit))
        self._report(f"Planned {plural(len(planned), 'property')}.", None)
        return sorted(planned, key=lambda item: _ORDER.index(item.priority))

    def _resolve(self, names: Iterable[str], units: list[Unit]) -> Iterator[Unit]:
        known = {identifier(unit): unit for unit in units}
        for name in names:
            path, _, symbol = name.strip("`").rpartition(":")
            found = known.get(name.strip("`")) or self._context.code.find(
                Target(path=path.rstrip(":"), symbol=symbol)
            )
            found = found or self._context.code.find(Target(path="", symbol=symbol))
            if found is not None:
                yield found

    def _property(self, proposal: PlannedProperty, unit: Unit) -> Property:
        engine = self._engines.get(proposal.engine)
        suitable = engine is not None and (
            unit.language in engine.languages or engine.name == "lean"
        )
        name = proposal.engine if suitable else self._default_engine(unit.language)
        concurrent = proposal.concern is Concern.CONCURRENCY and "esbmc" in self._engines
        if concurrent and unit.language in (Language.C, Language.CPP):
            name = "esbmc"
        # A quote only counts as the source of an intent if it really occurs somewhere.
        source = self._context.locate(proposal.quote)
        return Property(
            title=proposal.title,
            statement=proposal.statement,
            concern=proposal.concern,
            engine=name,
            target=unit.target,
            origin="requested" if proposal.requested else "added",
            basis=Basis(quote=proposal.quote, source=source) if source else Basis(),
            priority=proposal.priority,
            priority_reason=proposal.priority_reason,
        )

    def _default_engine(self, language: Language) -> str:
        """A web page does not offer every engine."""
        name = _DEFAULT_ENGINES[language]
        offered = (e.name for e in self._engines.values() if language in e.languages)
        return name if name in self._engines else next(offered)

    async def _settle(self, item: Property) -> None:
        item.status = "running"
        if item.origin == "existing":
            self._report(f"Checking the existing specification of {item.title}.", item.id)
            await self._attempt(item, "")
        else:
            await self._refine(item)
            if _so_far(item) is Verdict.COUNTEREXAMPLE:
                await self._correct(item)
            elif _so_far(item) in _UNDECIDED and item.parent is None:
                await self._narrow(item)
        item.status = "done"
        verdict = str(item.verdict).replace("_", " ")
        self._report(f"{item.title}: {verdict}.", item.id)

    async def _refine(self, item: Property) -> None:
        """Improves the specification until the engine settles it or the attempts run out."""
        limit = self._settings.attempts
        objections = 0
        for number in range(1, limit + 1):
            engine = self._engines[item.engine]
            article = "an" if engine.title.startswith("E") else "a"
            writing = f"Writing {article} {engine.title} specification, attempt {number}."
            self._report(writing, item.id)
            try:
                specification = await self._specify(item, engine)
            except UnfinishedError as error:
                self._unusable(item, str(error), "Write a shorter specification.")
                continue
            if not specification:
                # An engine reads an empty specification as one that the sources already hold.
                self._unusable(item, "The model wrote no specification.", "Write one.")
                continue
            if any(
                (attempt.engine, attempt.specification) == (item.engine, specification)
                for attempt in item.attempts
            ):
                # The same question gets the same answer, so only another engine can help.
                self._report("The model repeats a specification.", item.id)
                if _so_far(item) in CONCLUSIVE or not self._switch_engine(item):
                    return
                continue
            self._report(f"Running {engine.title}.", item.id)
            attempt = await self._attempt(item, specification)
            verdict = attempt.evidence.verdict
            self._report(attempt.evidence.reason, item.id)
            if verdict in PASSES:
                problem = await self._review(item, attempt)
                objections += bool(problem)
                if not problem or objections > 1:
                    return
            elif verdict is Verdict.COUNTEREXAMPLE:
                diagnosis = await self._diagnose(item, attempt)
                if diagnosis.cause == "defect_in_code":
                    return
            elif verdict is Verdict.UNSUPPORTED or number * 2 >= limit:
                self._switch_engine(item)

    def _unusable(self, item: Property, reason: str, advice: str) -> None:
        self._report(reason, item.id)
        evidence = Evidence(verdict=Verdict.ERROR, reason=reason)
        item.attempts.append(
            Attempt(engine=item.engine, specification="", evidence=evidence, diagnosis=advice)
        )

    async def _specify(self, item: Property, engine: Engine) -> str:
        unit = self._unit(item)
        history = "".join(
            prompts.ATTEMPT.format(
                specification=attempt.specification,
                result=describe_result(attempt.evidence),
                advice=attempt.diagnosis,
            )
            for attempt in item.attempts[-2:]
            if attempt.engine == engine.name
        )
        outline = engine.outline(unit)
        return await self._model.code(
            prompts.SPECIFY.format(
                guide=engine.guide,
                statement=item.statement,
                unit=unit.name,
                path=unit.path,
                basis=_describe(item.basis),
                documents=self._context.references(),
                source=self._context.related(unit),
                outline=prompts.OUTLINE.format(outline=outline) if outline else "",
                history=history,
            )
        )

    async def _attempt(self, item: Property, specification: str) -> Attempt:
        evidence = await self._verify(item, specification, self.sources)
        attempt = Attempt(engine=item.engine, specification=specification, evidence=evidence)
        item.attempts.append(attempt)
        return attempt

    async def _verify(
        self, item: Property, specification: str, sources: Mapping[str, str]
    ) -> Evidence:
        same = sources is self.sources
        task = Task(
            sources=sources,
            code=self._context.code if same else await asyncio.to_thread(CodeMap, sources),
            target=item.target,
            concern=item.concern,
            specification=specification,
            timeout=self._settings.engine_timeout,
        )
        return await self._engines[item.engine].verify(task)

    async def _review(self, item: Property, attempt: Attempt) -> str:
        """Asks whether a pass answers the question. An objection can only weaken the result."""
        self._report("Reviewing the specification.", item.id)
        review = await self._model.answer(
            prompts.REVIEW.format(
                statement=item.statement,
                specification=attempt.specification,
                source=self._context.related(self._unit(item)),
            ),
            Review,
        )
        if review.faithful:
            return ""
        problem = review.problem or "It does not express the statement."
        attempt.diagnosis = f"The model's review of the specification objects: {problem}"
        attempt.evidence.limitations.append(attempt.diagnosis)
        self._report(attempt.diagnosis, item.id)
        return problem

    async def _diagnose(self, item: Property, attempt: Attempt) -> Diagnosis:
        self._report("Explaining the counterexample.", item.id)
        diagnosis = await self._model.answer(
            prompts.DIAGNOSE.format(
                statement=item.statement,
                basis=_describe(item.basis),
                specification=attempt.specification,
                counterexample=describe_result(attempt.evidence),
                documents=self._context.references(),
                source=self._context.related(self._unit(item)),
            ),
            Diagnosis,
        )
        attempt.diagnosis = f"{diagnosis.explanation} {diagnosis.advice}".strip()
        self._report(attempt.diagnosis, item.id)
        return diagnosis

    def _switch_engine(self, item: Property) -> bool:
        """Returns whether another engine is left to try."""
        alternative = self._engines.get(_ALTERNATIVES.get(item.engine, ""))
        if alternative is None or self._unit(item).language not in alternative.languages:
            return False
        if any(attempt.engine == alternative.name for attempt in item.attempts):
            return False
        self._report(f"Switching to {alternative.title}.", item.id)
        item.engine = alternative.name
        return True

    async def _narrow(self, item: Property) -> None:
        """Splits an undecided property. The original stays undecided whatever the parts say."""
        if item.decisive is None:
            return
        unit = self._unit(item)
        self._report("Looking for narrower properties that can be decided.", item.id)
        narrowing = await self._model.answer(
            prompts.NARROW.format(
                statement=item.statement,
                result=describe_result(item.decisive.evidence),
                source=self._context.related(unit),
            ),
            Narrowing,
        )
        for proposal in narrowing.properties[:_MAX_PARTS]:
            part = Property(
                title=proposal.title,
                statement=proposal.statement,
                concern=item.concern,
                engine=self._default_engine(unit.language),
                target=item.target,
                origin="narrowed",
                priority=item.priority,
                priority_reason=item.priority_reason,
                parent=item.id,
            )
            self._run.properties.append(part)
            await self._settle(part)

    async def _correct(self, item: Property) -> None:
        """Proposes a change under which the same specification passes and nothing else breaks."""
        attempt = item.decisive
        if attempt is None or attempt.evidence.counterexample is None:
            return
        unit = self._unit(item)
        violation = describe_counterexample(attempt.evidence.counterexample)
        # Later attempts may have moved the property to another engine.
        violated = item.model_copy(update={"engine": attempt.engine})
        history = ""
        for _ in range(_FIX_ATTEMPTS):
            self._report("Looking for a correction.", item.id)
            prompt = prompts.FIX.format(
                statement=item.statement,
                counterexample=violation,
                explanation=attempt.diagnosis,
                history=history,
                unit=unit.text,
                source=self._context.related(unit),
            )
            try:
                answer = await self._model.code(prompt)
            except UnfinishedError as error:
                self._report(str(error), item.id)
                break
            corrected = self._replace(unit, answer)
            if not answer or corrected[unit.path] == self.sources[unit.path]:
                break
            evidence = await self._verify(violated, attempt.specification, corrected)
            if evidence.verdict in PASSES:
                broken = await self._regressions(item, corrected)
                if not broken:
                    patch = _patch(unit.path, self.sources[unit.path], corrected[unit.path])
                    item.fix = Fix(
                        explanation=await self._explain(patch, violation),
                        patch=patch,
                        evidence=evidence,
                    )
                    self._report("The specification passes with a proposed correction.", item.id)
                    return
                result = f"It violates another property: {broken}"
            else:
                result = describe_result(evidence)
            history = prompts.ATTEMPT.format(specification=answer, result=result, advice="")
        self._report("No correction passed the specification.", item.id)
        attempt.evidence.limitations.append(_UNCORRECTED)

    async def _explain(self, patch: str, violation: str) -> str:
        """Describes a correction. The engine has accepted it by now, with or without words."""
        prompt = prompts.EXPLAIN.format(patch=patch, violation=violation)
        try:
            return (await self._model.answer(prompt, Explanation)).explanation
        except ModelError:
            return ""

    def _replace(self, unit: Unit, answer: str) -> SourceTree:
        """Swaps one unit, ignoring anything else the answer contains."""
        name = unit.name.rsplit("::", 1)[-1]
        units = CodeMap({unit.path: answer}).units
        text = next((u.text for u in units if u.name.rsplit("::", 1)[-1] == name), answer)
        changed = self.sources[unit.path].replace(unit.text, text, 1)
        return SourceTree({**self.sources, unit.path: changed})

    async def _regressions(self, item: Property, corrected: SourceTree) -> str:
        """Repeats what already passed for the same file and returns what no longer does."""
        for other in self._run.properties:
            decisive = other.decisive
            if other is item or decisive is None or decisive.evidence.verdict not in PASSES:
                continue
            if other.target.path != item.target.path or decisive.engine == "verus":
                continue  # A Verus specification repeats the code, so it cannot outlive a change.
            repeated = other.model_copy(update={"engine": decisive.engine})
            evidence = await self._verify(repeated, decisive.specification, corrected)
            if evidence.verdict not in PASSES:
                return other.statement
        return ""

    def _unit(self, item: Property) -> Unit:
        unit = self._context.code.find(item.target)
        if unit is None:
            raise LookupError(f"{item.target.path} does not define {item.target.symbol}.")
        return unit


def _existing(unit: Unit) -> Property:
    return Property(
        title=unit.name,
        statement=unit.comment or f"The specification in `{unit.name}` holds.",
        concern=Concern.LOGIC if unit.language is Language.LEAN else Concern.CORRECTNESS,
        engine=unit.engine,
        target=unit.target,
        origin="existing",
        basis=Basis(quote=unit.signature, source=unit.path),
        priority=Priority.HIGH,
        priority_reason="The project already states it.",
    )


def _so_far(item: Property) -> Verdict | None:
    """What the attempts say while the property is not settled yet."""
    return item.decisive.evidence.verdict if item.decisive else None


def _describe(basis: Basis) -> str:
    return f'"{basis.quote}" ({basis.source})' if basis.source else "Inferred, not documented."


def _patch(path: str, before: str, after: str) -> str:
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    return readable("".join(difflib.unified_diff(old, new, f"a/{path}", f"b/{path}")))
