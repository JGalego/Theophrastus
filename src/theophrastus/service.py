"""Queues runs, executes them in the background and keeps their history."""

import asyncio
import logging
from collections import defaultdict
from collections.abc import AsyncIterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime

from theophrastus.agent import Investigation, Tools
from theophrastus.agent.context import follow_up
from theophrastus.analysis import CodeMap
from theophrastus.catalogue import path_of
from theophrastus.domain import (
    Concern,
    Event,
    Evidence,
    Exchange,
    Project,
    Run,
    RunStatus,
    Target,
)
from theophrastus.engines.base import Engine, Task
from theophrastus.models import Call, Model, ModelError, Recorder, recording
from theophrastus.report import Turn
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree
from theophrastus.store import Store

_log = logging.getLogger(__name__)
_OUTCOMES = {
    RunStatus.COMPLETED: "is complete",
    RunStatus.FAILED: "failed",
    RunStatus.CANCELLED: "was cancelled",
}
_ACTIVE = {RunStatus.QUEUED, RunStatus.RUNNING}


class NotFoundError(Exception):
    """The requested project, run or engine does not exist."""


class ConflictError(Exception):
    """The request does not fit the state of a run."""


@dataclass(frozen=True)
class Submission:
    """What a user hands in to start a run."""

    objective: str
    sources: SourceTree | None = None
    origin: str = ""
    name: str = ""
    documents: Mapping[str, str] = field(default_factory=dict)
    previous_id: str | None = None
    model: str = ""
    """The name of a model of the server. Without one, a follow-up keeps that of its run."""


class Service:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        models: Model | Mapping[str, Model],
        engines: Mapping[str, Engine],
    ) -> None:
        """`models` are those to choose from, the first one being the default."""
        self.store = store
        self.models = {models.name: models} if isinstance(models, Model) else dict(models)
        self.models_file = path_of(settings)
        self.engines = engines
        self._settings = settings
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._active: dict[str, asyncio.Task[None]] = {}
        # Calls that a model is still writing, by run.
        self._writing: dict[str, dict[int, Exchange]] = {}
        self._changed: dict[str, asyncio.Event] = defaultdict(asyncio.Event)
        self._workers: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        for run in reversed(self.store.runs()):
            if run.status is RunStatus.RUNNING:
                run.error = "The server stopped during this run."
                self._finish(run, RunStatus.FAILED)
            elif run.status is RunStatus.QUEUED:
                self._queue.put_nowait(run.id)
        self._workers = [
            asyncio.create_task(self._work()) for _ in range(self._settings.concurrent_runs)
        ]

    async def stop(self) -> None:
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)

    def project(self, project_id: str) -> Project:
        project = self.store.project(project_id)
        if project is None:
            raise NotFoundError("The project does not exist.")
        return project

    def run(self, run_id: str) -> Run:
        run = self.store.run(run_id)
        if run is None:
            raise NotFoundError("The run does not exist.")
        return run

    def engine(self, name: str) -> Engine:
        if name not in self.engines:
            raise NotFoundError(f"There is no engine named {name}.")
        return self.engines[name]

    def model(self, choice: str = "") -> tuple[str, Model]:
        """Returns the chosen model with its name, or the default one if none is chosen."""
        choice = choice or next(iter(self.models))
        if choice not in self.models:
            # Never another model instead, which could send the code somewhere else.
            raise NotFoundError(f"There is no model named {choice}.")
        return choice, self.models[choice]

    def submit(self, submission: Submission) -> Run:
        """Stores a run and queues it. A follow-up reuses the sources unless new ones are given."""
        previous = self.run(submission.previous_id) if submission.previous_id else None
        documents = dict(submission.documents)
        choice, model = self.model(submission.model or (previous.choice if previous else ""))
        if previous is None:
            sources = submission.sources or SourceTree({})
            name = submission.name or " ".join(submission.objective.split())[:60]
            project = Project(name=name, origin=submission.origin or "Upload")
            self.store.save_project(project)
        else:
            sources = submission.sources or self.store.snapshot(previous.snapshot)
            project = self.project(previous.project_id)
            documents = {**previous.documents, **documents}
        self.store.save_snapshot(sources)
        run = Run(
            project_id=project.id,
            previous_id=submission.previous_id,
            snapshot=sources.digest,
            objective=submission.objective,
            documents=documents,
            model=model.name,
            choice=choice,
        )
        self.store.save_run(run)
        self.store.add_event(run.id, "Queued.")
        self._queue.put_nowait(run.id)
        return run

    async def cancel(self, run_id: str) -> None:
        run = self.run(run_id)
        if task := self._active.get(run_id):
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        elif run.status is RunStatus.QUEUED:
            self._finish(run, RunStatus.CANCELLED)

    def answer(self, run_id: str, number: int, answer: str) -> Run:
        """Records the user's answer. It takes effect in the next run of the project."""
        run = self.run(run_id)
        if run.status in _ACTIVE:
            raise ConflictError("Questions can be answered once the run has finished.")
        if not 0 <= number < len(run.questions):
            raise NotFoundError("The question does not exist.")
        run.questions[number].answer = answer
        self.store.save_run(run)
        return run

    def exchanges(self, run_id: str) -> list[Exchange]:
        """Every call made for a run, ending with those that the model is still writing."""
        stored = self.store.exchanges(self.run(run_id).id)
        writing = self._writing.get(run_id, {}).values()
        after = stored[-1].sequence if stored else 0
        return stored + [
            exchange.model_copy(update={"sequence": after + number})
            for number, exchange in enumerate(writing, 1)
        ]

    def conversation(self, run_id: str) -> list[Turn]:
        """Returns a run after all the runs it continues, the first one first."""
        turns: list[Turn] = []
        run: Run | None = self.run(run_id)
        while run is not None:
            turns.append(Turn(run, self.store.events(run.id), self.exchanges(run.id)))
            run = self.store.run(run.previous_id) if run.previous_id else None
        return turns[::-1]

    def _recalled(self, run: Run) -> Run:
        """Returns the run with what the user answered in the runs before it."""
        questions = {}
        for turn in self.conversation(run.id):
            for question in turn.run.questions:
                # A later answer replaces an earlier one, and silence replaces nothing.
                if question.answer or question.question not in questions:
                    questions[question.question] = question
        kept = [q for q in questions.values() if q.answer or q in run.questions]
        return run.model_copy(update={"questions": kept})

    async def ask(self, run_id: str, question: str, choice: str = "") -> Exchange:
        """Has the model answer a question about a finished run. No verdict comes of it."""
        run = self.run(run_id)
        if run.status in _ACTIVE:
            raise ConflictError("Ask once the run has finished.")
        _, model = self.model(choice or run.choice)
        prompt = follow_up(
            self._recalled(run),
            self.store.snapshot(run.snapshot),
            self.store.exchanges(run.id),
            question,
            model.context,
        )
        with recording(self._recorder(run.id, model.name, question)):
            await model.reply(prompt)
        return self.store.exchanges(run.id)[-1]

    def _recorder(self, run_id: str, model: str, question: str = "") -> Recorder:
        """Returns what keeps the calls that are made for a run, and stores those that ended."""

        def record(call: Call) -> None:
            writing = self._writing.setdefault(run_id, {})
            begun = writing.pop(call.key, None) if call.done else writing.get(call.key)
            exchange = Exchange(
                at=begun.at if begun else datetime.now(UTC),
                prompt=call.prompt,
                thinking=call.thinking,
                reply=call.reply,
                seconds=call.seconds,
                tokens=call.tokens,
                limit=call.limit,
                done=call.done,
                model=model,
                question=question,
            )
            if call.done:
                self.store.add_exchange(run_id, exchange)
            else:
                writing[call.key] = exchange
            if not writing:
                del self._writing[run_id]

        return record

    async def delete(self, project_id: str) -> None:
        for run in self.store.runs(self.project(project_id).id):
            await self.cancel(run.id)
        self.store.delete_project(project_id)

    async def follow(self, run_id: str, after: int = 0) -> AsyncIterator[Event]:
        """Yields the events of a run as they happen and ends when the run does."""
        while True:
            changed = self._changed[run_id]
            run = self.store.run(run_id)
            if run is None:
                return  # Its project was deleted meanwhile.
            active = run.status in _ACTIVE
            for event in self.store.events(run_id, after):
                after = event.sequence
                yield event
            if not active:
                return
            await changed.wait()

    async def check(
        self,
        sources: Mapping[str, str],
        target: Target,
        *,
        engine: str,
        specification: str,
        concern: Concern,
    ) -> Evidence:
        """Runs one engine on a specification somebody else wrote. No model is involved."""
        task = Task(
            sources=sources,
            code=await asyncio.to_thread(CodeMap, sources),
            target=target,
            concern=concern,
            specification=specification,
            timeout=self._settings.engine_timeout,
        )
        return await self.engine(engine).verify(task)

    async def _work(self) -> None:
        while True:
            run_id = await self._queue.get()
            try:
                await self._carry_out(run_id)
            except Exception:
                # A run that cannot even be ended must not keep the next ones from starting.
                _log.exception("Run %s was abandoned", run_id)

    async def _carry_out(self, run_id: str) -> None:
        run = self.store.run(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return
        task = asyncio.create_task(self._execute(run))
        self._active[run_id] = task
        try:
            await asyncio.wait([task])
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.wait([task])
            raise
        finally:
            del self._active[run_id]
            self._end(run_id, task)

    def _end(self, run_id: str, task: asyncio.Task[None]) -> None:
        """Ends a run whose task stopped before it could say how."""
        run = self.store.run(run_id)
        if run is None or run.status not in _ACTIVE:
            return
        if task.cancelled():
            self._finish(run, RunStatus.CANCELLED)
        else:
            _log.error("Run %s stopped without a result", run_id, exc_info=task.exception())
            run.error = "Theophrastus failed unexpectedly."
            self._finish(run, RunStatus.FAILED)

    async def _execute(self, run: Run) -> None:
        def report(message: str, property_id: str | None) -> None:
            self.store.save_run(run)
            self._announce(run.id, message, property_id)

        run.status = RunStatus.RUNNING
        previous = self.store.run(run.previous_id) if run.previous_id else None
        previous = self._recalled(previous) if previous else None
        sources = self.store.snapshot(run.snapshot)
        investigation = None
        try:
            _, model = self.model(run.choice)
            # The prompts have to fit the model that reads them.
            settings = self._settings.model_copy(update={"model_context": model.context})
            tools = Tools(model=model, engines=self.engines, settings=settings)
            # Parsing a large project takes a while, and the server has to answer meanwhile.
            investigation = await asyncio.to_thread(
                Investigation, run, sources, previous, tools, report
            )
            with recording(self._recorder(run.id, model.name)):
                await investigation.conduct()
            status = RunStatus.COMPLETED
        except asyncio.CancelledError:
            status = RunStatus.CANCELLED
        except (ModelError, NotFoundError) as error:
            run.error, status = str(error), RunStatus.FAILED
        except Exception as error:
            _log.exception("Run %s failed", run.id)
            run.error = f"Theophrastus failed unexpectedly. {type(error).__name__}: {error}"
            status = RunStatus.FAILED
        if investigation is not None:
            sources = investigation.sources
        self.store.save_snapshot(sources)
        run.snapshot = sources.digest
        self._finish(run, status)

    def _finish(self, run: Run, status: RunStatus) -> None:
        run.status = status
        run.finished_at = datetime.now(UTC)
        for item in run.properties:
            if item.status == "running":
                # The attempts so far could still have been overturned, so they settle nothing.
                item.status = "pending"
        self.store.save_run(run)
        self._announce(run.id, run.error or f"The run {_OUTCOMES[status]}.")

    def _announce(self, run_id: str, message: str, property_id: str | None = None) -> None:
        self.store.add_event(run_id, message, property_id)
        self._changed.pop(run_id, asyncio.Event()).set()
