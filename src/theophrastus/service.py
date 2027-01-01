"""Queues runs, executes them in the background and keeps their history."""

import asyncio
import logging
from collections import defaultdict
from collections.abc import AsyncIterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime

from theophrastus.agent import Investigation, Tools
from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Event, Evidence, Project, Run, RunStatus, Target
from theophrastus.engines.base import Engine, Task
from theophrastus.models import Model, ModelError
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


class Service:
    def __init__(
        self, settings: Settings, store: Store, model: Model, engines: Mapping[str, Engine]
    ) -> None:
        self.store = store
        self.model = model
        self.engines = engines
        self._settings = settings
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._active: dict[str, asyncio.Task[None]] = {}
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

    def submit(self, submission: Submission) -> Run:
        """Stores a run and queues it. A follow-up reuses the sources unless new ones are given."""
        previous = self.run(submission.previous_id) if submission.previous_id else None
        documents = dict(submission.documents)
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
            model=self.model.name,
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
        tools = Tools(model=self.model, engines=self.engines, settings=self._settings)
        sources = self.store.snapshot(run.snapshot)
        investigation = None
        try:
            # Parsing a large project takes a while, and the server has to answer meanwhile.
            investigation = await asyncio.to_thread(
                Investigation, run, sources, previous, tools, report
            )
            await investigation.conduct()
            status = RunStatus.COMPLETED
        except asyncio.CancelledError:
            status = RunStatus.CANCELLED
        except ModelError as error:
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
