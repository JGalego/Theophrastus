"""The command line interface."""

import argparse
import asyncio
import io
import os
import sys
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path

import uvicorn

from theophrastus import __version__, ci, report
from theophrastus.analysis import CodeMap
from theophrastus.api import create_app
from theophrastus.client import Client, ClientError
from theophrastus.domain import (
    PASSES,
    Concern,
    Evidence,
    Property,
    Run,
    RunStatus,
    Target,
    Verdict,
    meets,
)
from theophrastus.engines import create_engines
from theophrastus.engines.base import Task
from theophrastus.local import path_within, read_directory
from theophrastus.mcp_server import create_mcp_server
from theophrastus.progress import Progress
from theophrastus.sandbox import Sandbox, SandboxError
from theophrastus.settings import Settings
from theophrastus.sources import MANIFEST, SourceError, SourceTree

SUCCESS, UNSATISFIED, FAILURE = 0, 1, 2

type Arguments = argparse.Namespace
type Command = Callable[[Arguments], int]

BANNER = """\
╔╦╗╦ ╦╔═╗╔═╗╔═╗╦ ╦╦═╗╔═╗╔═╗╔╦╗╦ ╦╔═╗
 ║ ╠═╣║╣ ║ ║╠═╝╠═╣╠╦╝╠═╣╚═╗ ║ ║ ║╚═╗
 ╩ ╩ ╩╚═╝╚═╝╩  ╩ ╩╩╚═╩ ╩╚═╝ ╩ ╚═╝╚═╝"""


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")  # Windows may not default to it.
    _greet(sys.argv[1:])
    arguments = _parser().parse_args()
    try:
        sys.exit(arguments.command(arguments))
    except (ClientError, SourceError, SandboxError, ci.ManifestError, OSError, ValueError) as error:
        print(f"theophrastus: {error}", file=sys.stderr)
        sys.exit(FAILURE)
    except KeyboardInterrupt:
        sys.exit(130)


def _greet(words: list[str]) -> None:
    """Show the banner to a person who is starting out, never to a program reading the output."""
    wanted = not words or words[0] in ("-h", "--help", "serve", "check")
    if not sys.stdout.isatty() or not wanted or "--json" in words:
        return
    green, plain = "\033[32m", "\033[0m"
    if "NO_COLOR" in os.environ or sys.platform == "win32":
        green = plain = ""
    print(f"{green}{BANNER}{plain}\n🌿 Tests pass. Proofs hold.  v{__version__}\n", flush=True)


def _serve(arguments: Arguments) -> int:
    settings = Settings(host=arguments.host, port=arguments.port)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
    return SUCCESS


async def _verify(client: Client, arguments: Arguments) -> int:
    path: str = arguments.path
    documents = {file.name: file.read_text(encoding="utf-8") for file in arguments.document}
    name: str = arguments.name or ""
    if path.startswith("https://"):
        run = await client.start(
            arguments.objective,
            name=name,
            github=path,
            documents=documents,
            model=arguments.model,
        )
    else:
        sources = read_directory(Path(path))
        name = name or Path(path).resolve().name
        run = await client.start(
            arguments.objective,
            sources,
            name=name,
            documents=documents,
            model=arguments.model,
        )
    return await _started(client, run, arguments)


async def _continue(client: Client, arguments: Arguments) -> int:
    sources = read_directory(arguments.path) if arguments.path else None
    run = await client.start(
        arguments.objective, sources, previous_id=arguments.run, model=arguments.model
    )
    return await _started(client, run, arguments)


async def _started(client: Client, run: Run, arguments: Arguments) -> int:
    print(f"Run {run.id}: {client.url}/runs/{run.id}")
    return SUCCESS if arguments.detach else await _follow(client, run.id)


async def _wait(client: Client, arguments: Arguments) -> int:
    return await _follow(client, arguments.run)


async def _follow(client: Client, run_id: str) -> int:
    async for event in client.follow(run_id):
        print(f"  {event.at.astimezone():%H:%M:%S}  {event.message}", flush=True)
    run = await client.run(run_id)
    _print_run(run)
    if run.status is not RunStatus.COMPLETED:
        return FAILURE
    # A run that verified nothing has not shown that anything holds.
    passed = bool(run.properties) and all(p.verdict in PASSES for p in run.properties)
    return SUCCESS if passed else UNSATISFIED


async def _show(client: Client, arguments: Arguments) -> int:
    run = await client.run(arguments.run)
    if arguments.json:
        print(run.model_dump_json(indent=2))
    elif arguments.report:
        print(await client.report(arguments.run))
    else:
        _print_run(run)
    return SUCCESS


async def _list(client: Client, _: Arguments) -> int:
    for project in await client.projects():
        print(f"{project['id']}  {project['name']}  ({project['origin']})")
        for run in project["runs"]:
            verdicts = ", ".join(
                f"{count} {report.label(Verdict(name))}" for name, count in run["verdicts"].items()
            )
            print(f"  {run['id']}  {run['status']:<10} {run['objective'][:60]}  {verdicts}")
    return SUCCESS


async def _answer(client: Client, arguments: Arguments) -> int:
    await client.answer(arguments.run, arguments.number - 1, arguments.answer)
    print("Recorded. Use `theophrastus continue` to verify with this answer.")
    return SUCCESS


async def _cancel(client: Client, arguments: Arguments) -> int:
    await client.cancel(arguments.run)
    return SUCCESS


async def _rename(client: Client, arguments: Arguments) -> int:
    await client.rename(arguments.project, arguments.name)
    return SUCCESS


async def _delete(client: Client, arguments: Arguments) -> int:
    await client.delete(arguments.project)
    return SUCCESS


async def _download(client: Client, arguments: Arguments) -> int:
    path: Path = arguments.output or Path(f"theophrastus-{arguments.run}.zip")
    path.write_bytes(await client.bundle(arguments.run))
    print(path)
    return SUCCESS


async def _mcp(client: Client, _: Arguments) -> int:
    await create_mcp_server(client, local=True).run_stdio_async()
    return SUCCESS


async def _check(arguments: Arguments) -> int:
    settings = Settings()
    engine = create_engines(Sandbox(settings))[arguments.engine]
    file, root, specification = arguments.file, arguments.project, arguments.specification
    # A specification kept next to the code is not part of the code.
    files = {
        path: text
        for path, text in read_directory(root).items()
        if specification is None or (root / path).resolve() != specification.resolve()
    }
    sources = SourceTree(files)
    task = Task(
        sources=sources,
        code=CodeMap(sources),
        target=Target(path=path_within(file, root), symbol=arguments.symbol),
        concern=Concern(arguments.concern),
        specification=specification.read_text(encoding="utf-8") if specification else "",
        timeout=settings.engine_timeout,
    )
    async with Progress(sys.stderr) as progress:
        evidence = await engine.verify(replace(task, report=progress))
    if progress.shown:
        print(file=sys.stderr)
    if arguments.json:
        print(evidence.model_dump_json(indent=2))
    else:
        _print_evidence(evidence, "")
        if evidence.log and evidence.verdict not in PASSES:
            print(evidence.log)
    return _exit_code(evidence.verdict)


async def _ci(arguments: Arguments) -> int:
    settings = Settings()
    manifest: Path = arguments.manifest
    results: list[Property] = []
    expected: list[Verdict] = []
    code = SUCCESS
    async for item, entry in ci.repeat(manifest, settings):
        results.append(item)
        expected.append(entry.expect)
        _print_property(item)
        if not meets(item.verdict, entry.expect):
            print(f"    Expected {report.label(entry.expect)}.")
            code = max(code, FAILURE if item.verdict is Verdict.ERROR else UNSATISFIED)
    if arguments.junit:
        arguments.junit.write_text(report.junit(results, expected), encoding="utf-8")
    return code


async def _engines(arguments: Arguments) -> int:
    engines = create_engines(Sandbox(Settings()))
    chosen = [engines[name] for name in arguments.names or engines]
    if arguments.action == "guide":
        print("\n".join(engine.guide for engine in chosen))
        return SUCCESS
    for engine in chosen:
        if arguments.action == "build" and not await engine.image_id():
            print(f"Building {engine.image}. This can take several minutes.", flush=True)
            await engine.build()
        state = "ready" if await engine.image_id() else "not built"
        print(f"{engine.name:<8} {state:<10} {engine.title}: {engine.strengths}")
    return SUCCESS


def _print_run(run: Run) -> None:
    print(f"\n{report.summary(run)}")
    if unfinished := report.state(run):
        print(unfinished)
    for item in run.properties:
        _print_property(item)
    for number, question in enumerate(run.questions, 1):
        print(f"\nQuestion {number}: {question.question}")
        answered = f"Answer: {question.answer}" if question.answer else ""
        print(f"  {answered or f'Assumed: {question.assumption}'}")


def _print_property(item: Property) -> None:
    print(
        f"\n{report.label(item.verdict)}  {item.title}  ({item.target.path}:{item.target.symbol})"
    )
    if item.decisive:
        _print_evidence(item.decisive.evidence, "    ", heading=False)
    if item.earlier_violation:
        print(f"    An earlier specification was violated: {item.earlier_violation}")
        print("    The model judged that specification wrong. Compare the two in the report.")
    for assumption in item.added_restrictions:
        print(f"    Added after the violation: {assumption.condition}")
    if item.fix:
        print(f"    A correction passes the same specification: {item.fix.explanation}")


def _print_evidence(evidence: Evidence, indent: str, *, heading: bool = True) -> None:
    if heading:
        print(f"{indent}{report.label(evidence.verdict)}")
    print(f"{indent}{evidence.reason}")
    if example := evidence.counterexample:
        for step in example.steps:
            values = ", ".join(f"{name} = {value}" for name, value in step.values.items())
            print(f"{indent}    {step.label}: {values}")
        if example.replayed:
            print(f"{indent}Running the compiled code with these inputs reproduced it.")
    for assumption in evidence.assumptions:
        print(f"{indent}Assumes ({assumption.kind}): {assumption.condition}")
    for limitation in evidence.limitations:
        print(f"{indent}Limitation: {limitation}")


def _exit_code(verdict: Verdict) -> int:
    if verdict in PASSES:
        return SUCCESS
    return FAILURE if verdict is Verdict.ERROR else UNSATISFIED


def _remote(action: Callable[[Client, Arguments], Awaitable[int]]) -> Command:
    async def connected(arguments: Arguments) -> int:
        async with Client(arguments.server) as client:
            return await action(client, arguments)

    return lambda arguments: asyncio.run(connected(arguments))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="theophrastus",
        description="Verifies code formally with open-source engines and a model you host.",
        epilog="Exit codes: 0 everything passed, 1 something did not pass, 2 the run failed.",
    )
    defaults = Settings()
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--server", default=f"http://127.0.0.1:{defaults.port}", help="address of the server"
    )
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(
        name: str, summary: str, command: Callable[[Arguments], int]
    ) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=summary, description=summary)
        added.set_defaults(command=command)
        return added

    serve = add("serve", "start the server and the web application", _serve)
    serve.add_argument("--host", default=defaults.host)
    serve.add_argument("--port", type=int, default=defaults.port)

    verify = add("verify", "verify a file, a directory or a GitHub repository", _remote(_verify))
    verify.add_argument("path", help="local path or https://github.com/OWNER/NAME")
    verify.add_argument("objective", help="what to verify, in your own words")
    verify.add_argument("--name", help="name of the project")
    verify.add_argument("--model", default="", help="which of the server's models to use")
    verify.add_argument(
        "--document", type=Path, action="append", default=[], help="requirements or specification"
    )
    verify.add_argument("--detach", action="store_true", help="do not wait for the result")

    follow = add("continue", "continue a run with its answers and results", _remote(_continue))
    follow.add_argument("run")
    follow.add_argument("objective")
    follow.add_argument("--path", type=Path, help="submit the sources again after changes")
    follow.add_argument("--detach", action="store_true", help="do not wait for the result")
    follow.add_argument("--model", default="", help="which of the server's models to use")

    show = add("show", "show the results of a run", _remote(_show))
    show.add_argument("run")
    form = show.add_mutually_exclusive_group()
    form.add_argument("--report", action="store_true", help="print the full report")
    form.add_argument("--json", action="store_true", help="print everything as JSON")

    add("wait", "follow a run until it ends", _remote(_wait)).add_argument("run")
    add("list", "list projects and runs", _remote(_list))
    add("cancel", "stop a run", _remote(_cancel)).add_argument("run")

    answer = add("answer", "answer a question of a run", _remote(_answer))
    answer.add_argument("run")
    answer.add_argument("number", type=int, help="number of the question, starting at 1")
    answer.add_argument("answer")

    download = add("download", "save the evidence of a run", _remote(_download))
    download.add_argument("run")
    download.add_argument("--output", type=Path)

    rename = add("rename", "rename a project", _remote(_rename))
    rename.add_argument("project")
    rename.add_argument("name")
    add("delete", "delete a project with its evidence", _remote(_delete)).add_argument("project")

    names = [engine.name for engine in create_engines(Sandbox(defaults)).values()]
    engines = add("engines", "list, build or explain engines", lambda a: asyncio.run(_engines(a)))
    engines.add_argument("action", choices=["list", "build", "guide"])
    engines.add_argument(
        "names", nargs="*", choices=names, metavar="ENGINE", help="all if left out"
    )

    check = add(
        "check", "run one engine on your own specification", lambda a: asyncio.run(_check(a))
    )
    check.add_argument("engine", choices=names)
    check.add_argument("file", type=Path, help="file that defines the target")
    check.add_argument("symbol", help="function or module to verify")
    check.add_argument("specification", type=Path, nargs="?", help="left out if in the sources")
    check.add_argument(
        "--project", type=Path, default=Path(), help="root of the sources, here if left out"
    )
    check.add_argument("--concern", choices=list(Concern), default=Concern.CORRECTNESS)
    check.add_argument("--json", action="store_true")

    repeat = add("ci", f"repeat the checks in {MANIFEST}", lambda a: asyncio.run(_ci(a)))
    repeat.add_argument("manifest", type=Path, nargs="?", default=Path(MANIFEST))
    repeat.add_argument("--junit", type=Path, help="also write a JUnit report")

    add("mcp", "serve coding agents over standard input and output", _remote(_mcp))
    return parser
