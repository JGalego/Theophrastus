"""Lets coding agents use Theophrastus through the Model Context Protocol."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from pydantic import Field

from theophrastus import __version__
from theophrastus.client import Client
from theophrastus.domain import Concern, Property, Run
from theophrastus.local import read_directory

_INSTRUCTIONS = """Theophrastus verifies code formally with CBMC, ESBMC, Kani, Verus, SymbiYosys and Lean. Only these engines produce verdicts.

Start a run with `verify`, then call `wait` until its status is no longer queued or running. Runs take minutes. Report verdicts exactly as given. A BOUNDED_PASS is not a proof, and every verdict depends on the assumptions and limitations listed with it. When a property has an `earlier_violation`, the model changed the specification after an engine had refuted it, so report the restrictions that were added. If a run asks questions, show them to the user together with the assumption that was made, record the reply with `answer` and call `follow_up`.

You can also write a specification yourself. Read `engine_guide` first and run it with `check`."""
_WAIT = 45

type Files = Annotated[dict[str, str], Field(description="Relative paths mapped to file contents")]
type Documents = Annotated[
    dict[str, str] | None,
    Field(description="Requirements the code has to meet, as names mapped to plain text"),
]


def create_mcp_server(client: Client, *, local: bool) -> MCPServer:
    """Creates the server. Only a local one may read paths, because they are the user's own."""
    server = MCPServer("theophrastus", instructions=_INSTRUCTIONS, version=__version__)

    async def verify(
        objective: str, files: Files, name: str = "", documents: Documents = None
    ) -> dict[str, Any]:
        """Start a verification run on the given files. Returns the run identifier."""
        return _started(await client.start(objective, files, name=name, documents=documents))

    async def verify_directory(
        objective: str, path: str, name: str = "", documents: Documents = None
    ) -> dict[str, Any]:
        """Start a verification run on a local file or directory. Ignored files, credentials and
        binaries are left out. Returns the run identifier."""
        root = Path(path).expanduser()
        sources = await asyncio.to_thread(read_directory, root)
        name = name or root.resolve().name
        return _started(await client.start(objective, sources, name=name, documents=documents))

    async def verify_github(
        objective: str, url: str, documents: Documents = None
    ) -> dict[str, Any]:
        """Start a verification run on a public GitHub repository, optionally at /tree/REF."""
        return _started(await client.start(objective, github=url, documents=documents))

    async def follow_up(run_id: str, objective: str) -> dict[str, Any]:
        """Continue a finished run with a new objective. Sources, answers and results carry over."""
        return _started(await client.start(objective, previous_id=run_id))

    async def wait(run_id: str) -> dict[str, Any]:
        """Wait up to 45 seconds for a run to finish and return its status, properties and
        questions. Call again while the status is queued or running."""
        progress = ""
        with suppress(TimeoutError):
            async with asyncio.timeout(_WAIT):
                async for event in client.follow(run_id):
                    progress = event.message
        return _overview(await client.run(run_id), progress)

    async def get_property(run_id: str, property_id: str) -> dict[str, Any]:
        """Return the full evidence for one property: specification, assumptions, limitations,
        counterexample, correction and tool output."""
        run = await client.run(run_id)
        found = next((item for item in run.properties if item.id == property_id), None)
        if found is None:
            raise ValueError(f"The run has no property {property_id}.")
        return found.model_dump(mode="json")

    async def get_report(run_id: str) -> str:
        """Return the complete report of a run as Markdown."""
        return await client.report(run_id)

    async def answer(run_id: str, number: int, answer: str) -> str:
        """Record the user's answer to a question of a finished run. Questions count from 0."""
        await client.answer(run_id, number, answer)
        return "Recorded. Call follow_up to continue with this answer."

    async def cancel(run_id: str) -> str:
        """Stop a run."""
        await client.cancel(run_id)
        return "Cancelled."

    async def list_projects() -> list[dict[str, Any]]:
        """List projects with their runs and verdicts, newest first."""
        projects: list[dict[str, Any]] = await client.projects()
        return projects

    async def engine_guide(engine: str) -> str:
        """Explain how to write a specification for cbmc, esbmc, kani, verus, sby or lean."""
        return await client.guide(engine)

    async def check(
        files: Files,
        path: str,
        symbol: str,
        engine: str,
        specification: str,
        concern: Concern = Concern.CORRECTNESS,
    ) -> dict[str, Any]:
        """Run one engine on a specification you wrote for the function or module `symbol` in
        `path`. No model is involved. The specification must follow `engine_guide`. Name the
        `concern` it addresses. One for correctness has to state a result, and `concurrency`
        makes ESBMC examine threads."""
        evidence = await client.check(files, (path, symbol), engine, specification, concern)
        return evidence.model_dump(mode="json", exclude={"artifacts", "inputs"})

    tools: list[Callable[..., Awaitable[Any]]] = [
        verify,
        verify_github,
        follow_up,
        wait,
        get_property,
        get_report,
        answer,
        cancel,
        list_projects,
        engine_guide,
        check,
    ]
    for tool in [verify_directory, *tools] if local else tools:
        server.add_tool(tool)
    return server


def _started(run: Run) -> dict[str, Any]:
    return {"run_id": run.id, "project_id": run.project_id, "status": run.status}


def _overview(run: Run, progress: str) -> dict[str, Any]:
    return {
        "status": run.status,
        "progress": progress,
        "error": run.error,
        "understanding": run.understanding,
        "properties": [_property(item) for item in run.properties],
        "questions": [question.model_dump() for question in run.questions],
        "not_verified": [exclusion.model_dump() for exclusion in run.exclusions],
    }


def _property(item: Property) -> dict[str, Any]:
    evidence = item.decisive.evidence if item.decisive else None
    return {
        "id": item.id,
        "title": item.title,
        "statement": item.statement,
        "target": f"{item.target.path}:{item.target.symbol}",
        "origin": item.origin,
        "priority": item.priority,
        "status": item.status,
        "verdict": item.verdict,
        "reason": evidence.reason if evidence else "",
        "assumptions": [a.model_dump() for a in evidence.assumptions] if evidence else [],
        "limitations": evidence.limitations if evidence else [],
        "earlier_violation": item.earlier_violation,
        "added_restrictions": [a.model_dump() for a in item.added_restrictions],
        "has_correction": item.fix is not None,
    }
