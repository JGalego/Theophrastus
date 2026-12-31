"""The REST API, which also serves the web application and the MCP endpoint."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from theophrastus import __version__, report
from theophrastus.client import Client
from theophrastus.domain import (
    Concern,
    Evidence,
    Language,
    Project,
    Run,
    RunStatus,
    Target,
    Verdict,
)
from theophrastus.engines import create_engines
from theophrastus.mcp_server import create_mcp_server
from theophrastus.models import create_model
from theophrastus.sandbox import Sandbox, SandboxError
from theophrastus.service import NotFoundError, Service, Submission
from theophrastus.settings import Settings
from theophrastus.sources import MAX_FILES, SourceError, collect, fetch_github
from theophrastus.store import Store

_STATIC = Path(__file__).parent / "static"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class RunSummary(BaseModel):
    id: str
    project_id: str
    objective: str
    status: RunStatus
    created_at: str
    verdicts: dict[Verdict, int]


class ProjectSummary(Project):
    runs: list[RunSummary]


class EngineStatus(BaseModel):
    name: str
    title: str
    languages: list[Language]
    strengths: str
    homepage: str
    licence: str
    image: str
    ready: bool


class Health(BaseModel):
    version: str
    model: str
    model_problem: str
    engine_problem: str
    engines: list[EngineStatus]


class NewName(BaseModel):
    name: str


class NewAnswer(BaseModel):
    answer: str


class CheckRequest(BaseModel):
    """A specification to run as it is, without a model."""

    sources: dict[str, str]
    target: Target
    engine: str
    specification: str = ""
    concern: Concern = Concern.CORRECTNESS


def _service(request: Request) -> Service:
    service: Service = request.app.state.service
    return service


Current = Annotated[Service, Depends(_service)]
router = APIRouter(prefix="/api")


@router.get("/health")
async def health(service: Current) -> Health:
    """Reports whether the model and the engines are ready to use."""
    ready, engine_problem = set(), ""
    try:
        ready = {name for name, engine in service.engines.items() if await engine.image_id()}
    except SandboxError as error:
        engine_problem = str(error)
    engines = [
        EngineStatus(
            name=engine.name,
            title=engine.title,
            languages=sorted(engine.languages),
            strengths=engine.strengths,
            homepage=engine.homepage,
            licence=engine.licence,
            image=engine.image,
            ready=engine.name in ready,
        )
        for engine in service.engines.values()
    ]
    return Health(
        version=__version__,
        model=service.model.name,
        model_problem=await service.model.problem(),
        engine_problem=engine_problem,
        engines=engines,
    )


@router.get("/engines/{name}/guide", response_class=PlainTextResponse)
async def guide(name: str, service: Current) -> str:
    """Returns the notation in which an engine expects specifications."""
    return service.engine(name).guide


@router.get("/projects")
async def list_projects(service: Current) -> list[ProjectSummary]:
    runs = service.store.runs()
    return [
        ProjectSummary(
            **project.model_dump(),
            runs=[_summary(run) for run in runs if run.project_id == project.id],
        )
        for project in service.store.projects()
    ]


@router.patch("/projects/{project_id}")
async def rename_project(project_id: str, body: NewName, service: Current) -> Project:
    project = service.project(project_id).model_copy(update={"name": body.name})
    service.store.save_project(project)
    return project


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: str, service: Current) -> None:
    """Deletes a project with its sources, runs and evidence."""
    await service.delete(project_id)


@router.post("/runs", status_code=201, form_limits={"max_files": MAX_FILES})
async def start_run(
    request: Request,
    service: Current,
    objective: Annotated[str, Form(min_length=1)],
    name: Annotated[str, Form()] = "",
    github: Annotated[str, Form()] = "",
    previous_id: Annotated[str, Form()] = "",
    files: Annotated[list[UploadFile] | None, File()] = None,
    documents: Annotated[list[UploadFile] | None, File()] = None,
) -> Run:
    """Submits files, an archive or a GitHub repository together with an objective."""
    sources, origin = None, ""
    if github:
        sources, origin = await fetch_github(github, request.app.state.client)
        name = name or origin.removeprefix("https://github.com/").partition("@")[0]
    elif files:
        uploads = [(file.filename or "file", await file.read()) for file in files]
        sources, origin = collect(uploads), uploads[0][0] if len(uploads) == 1 else ""
    texts = {
        file.filename or f"document-{number}": (await file.read()).decode(errors="replace")
        for number, file in enumerate(documents or [], 1)
    }
    return service.submit(
        Submission(
            objective=objective,
            sources=sources,
            origin=origin,
            name=name,
            documents=texts,
            previous_id=previous_id or None,
        )
    )


@router.get("/runs/{run_id}")
async def get_run(run_id: str, service: Current) -> Run:
    return service.run(run_id)


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def follow_run(
    run_id: str, service: Current, after: int = 0
) -> AsyncIterator[ServerSentEvent]:
    """Streams progress until the run ends."""
    async for event in service.follow(run_id, after):
        yield ServerSentEvent(data=event, id=str(event.sequence))


@router.post("/runs/{run_id}/cancel", status_code=204)
async def cancel_run(run_id: str, service: Current) -> None:
    await service.cancel(run_id)


@router.put("/runs/{run_id}/questions/{number}")
async def answer_question(run_id: str, number: int, body: NewAnswer, service: Current) -> Run:
    """Records an answer, which the next run of the project takes into account."""
    return service.answer(run_id, number, body.answer)


@router.get("/runs/{run_id}/sources")
async def get_sources(run_id: str, service: Current) -> dict[str, str]:
    files = service.store.snapshot(service.run(run_id).snapshot)
    return {path: text.encode(errors="replace").decode() for path, text in files.items()}


@router.get("/runs/{run_id}/report.md")
async def get_report(run_id: str, service: Current) -> Response:
    run = service.run(run_id)
    project = service.project(run.project_id)
    text = report.markdown(run, project.name, project.origin)
    return Response(text, media_type="text/markdown; charset=utf-8")


@router.get("/runs/{run_id}/bundle.zip")
async def get_bundle(run_id: str, service: Current) -> Response:
    """Returns the report with every specification, command, log and source file."""
    run = service.run(run_id)
    project = service.project(run.project_id)
    sources = service.store.snapshot(run.snapshot)
    data = report.bundle(run, project.name, project.origin, sources)
    disposition = f'attachment; filename="theophrastus-{run.id}.zip"'
    headers = {"Content-Disposition": disposition}
    return Response(data, media_type="application/zip", headers=headers)


@router.post("/checks")
async def check(body: CheckRequest, service: Current) -> Evidence:
    """Runs one engine on a given specification and returns its evidence."""
    return await service.check(
        body.sources,
        body.target,
        engine=body.engine,
        specification=body.specification,
        concern=body.concern,
    )


def _summary(run: Run) -> RunSummary:
    verdicts: dict[Verdict, int] = {}
    for item in run.properties:
        if item.verdict is not None:
            verdicts[item.verdict] = verdicts.get(item.verdict, 0) + 1
    return RunSummary(
        id=run.id,
        project_id=run.project_id,
        objective=run.objective,
        status=run.status,
        created_at=run.created_at.isoformat(),
        verdicts=verdicts,
    )


def create_app(settings: Settings, service: Service | None = None) -> FastAPI:
    # The tools use the public API like any other client, so there is only one way in.
    tools = create_mcp_server(
        Client(f"http://127.0.0.1:{settings.port}"), local=False
    ).streamable_http_app(
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(tools.router.lifespan_context(tools))
            client = await stack.enter_async_context(httpx.AsyncClient())
            app.state.client = client
            app.state.service = service or Service(
                settings,
                Store(settings.data_dir / "theophrastus.db"),
                create_model(settings, client),
                create_engines(Sandbox(settings)),
            )
            await app.state.service.start()
            yield
            await app.state.service.stop()
            app.state.service.store.close()

    app = FastAPI(title="Theophrastus", version=__version__, lifespan=lifespan)
    app.include_router(router)
    app.router.routes.extend(tools.routes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.middleware("http")(_reject_foreign_origins)
    app.add_exception_handler(NotFoundError, _problem(404))
    app.add_exception_handler(SourceError, _problem(422))
    app.add_exception_handler(ValueError, _problem(409))

    @app.get("/{path:path}", include_in_schema=False)
    async def interface(path: str) -> FileResponse:
        """Serves the web application. Unknown paths belong to its client-side routes."""
        file = (_STATIC / path).resolve()
        if not file.is_relative_to(_STATIC) or not file.is_file():
            file = _STATIC / "index.html"
        if path.startswith("api/"):
            raise NotFoundError("Nothing exists at this address.")
        if not file.is_file():
            raise NotFoundError("The web application is missing. Install npm and then reinstall.")
        return FileResponse(file)

    return app


async def _reject_foreign_origins(
    request: Request, proceed: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Stops other websites from using the API through the browser of a user."""
    origin = request.headers.get("origin")
    foreign = origin is not None and urlsplit(origin).netloc != request.headers.get("host")
    if foreign and request.method not in _SAFE_METHODS:
        return JSONResponse({"detail": "Requests from other origins are not allowed."}, 403)
    return await proceed(request)


def _problem(status: int) -> Callable[[Request, Exception], Awaitable[Response]]:
    async def handler(_: Request, error: Exception) -> Response:
        return JSONResponse({"detail": str(error)}, status)

    return handler
