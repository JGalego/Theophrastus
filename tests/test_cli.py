"""Checks what the command line concludes from results, without an engine."""

import io
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import httpx
import pytest

from tests.conftest import Command
from tests.test_agent import ScriptedModel
from tests.test_domain import settled
from tests.test_report import run_of
from theophrastus import ci, cli
from theophrastus.api import create_app
from theophrastus.client import Client
from theophrastus.domain import Project, Property, Run, RunStatus, Verdict
from theophrastus.progress import Progress
from theophrastus.service import Service
from theophrastus.settings import Settings
from theophrastus.store import Store

type Stored = Callable[[Run], str]


@pytest.fixture
def stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Stored]:
    """Keeps a run on a server that answers the command line."""
    settings = Settings(data_dir=tmp_path)
    store = Store(tmp_path / "db")
    app = create_app(settings)
    app.state.service = Service(settings, store, ScriptedModel([]), {})
    transport = httpx.ASGITransport(app)
    monkeypatch.setattr(cli, "Client", lambda url: Client(url, transport))
    project = Project(name="Averages", origin="Upload")
    store.save_project(project)

    def save(run: Run) -> str:
        store.save_run(run.model_copy(update={"project_id": project.id}))
        return run.id

    yield save
    store.close()


@pytest.mark.parametrize(
    ("verdicts", "status", "code"),
    [
        ([Verdict.PROVEN, Verdict.BOUNDED_PASS], RunStatus.COMPLETED, cli.SUCCESS),
        ([Verdict.PROVEN, Verdict.INCONCLUSIVE], RunStatus.COMPLETED, cli.UNSATISFIED),
        ([], RunStatus.COMPLETED, cli.UNSATISFIED),
        ([Verdict.PROVEN], RunStatus.CANCELLED, cli.FAILURE),
    ],
)
def test_a_run_succeeds_only_when_it_ended_and_everything_passed(
    local: Command, stored: Stored, verdicts: list[Verdict], status: RunStatus, code: int
) -> None:
    run = run_of(*[settled((verdict, [])) for verdict in verdicts], status=status)
    assert local("wait", stored(run)) == code


def test_shows_what_a_result_leaves_open(
    local: Command, stored: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    unsettled = settled((Verdict.PROVEN, []))
    unsettled.status = "pending"
    overruled = settled((Verdict.COUNTEREXAMPLE, []), (Verdict.PROVEN, ["a >= 0"]))
    run = run_of(unsettled, overruled, status=RunStatus.FAILED, error="The model stopped.")
    assert local("show", stored(run)) == cli.SUCCESS
    output = capsys.readouterr().out
    assert "2 properties examined. 1 🟢 PROVEN, 1 NOT VERIFIED." in output
    assert "The run did not finish. The model stopped." in output
    assert "An earlier specification was violated: Result 1." in output
    assert "Added after the violation: a >= 0" in output


@pytest.mark.parametrize(
    ("results", "code"),
    [
        ([(Verdict.PROVEN, Verdict.BOUNDED_PASS)], cli.SUCCESS),
        ([(Verdict.BOUNDED_PASS, Verdict.PROVEN)], cli.UNSATISFIED),
        ([(Verdict.COUNTEREXAMPLE, Verdict.PROVEN), (Verdict.ERROR, Verdict.PROVEN)], cli.FAILURE),
    ],
)
def test_ci_tells_a_check_that_could_not_run_from_one_that_fell_short(
    local: Command,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    results: list[tuple[Verdict, Verdict]],
    code: int,
) -> None:
    async def repeat(*_: object) -> AsyncIterator[tuple[Property, ci.Entry]]:
        for verdict, expect in results:
            entry = ci.Entry(title="T", engine="cbmc", file="a.c", symbol="f", expect=expect)
            yield settled((verdict, [])), entry

    monkeypatch.setattr(ci, "repeat", repeat)
    junit = tmp_path / "junit.xml"
    assert local("ci", "--junit", str(junit)) == code
    text = junit.read_text(encoding="utf-8")
    assert ("<failure" in text) == (code != cli.SUCCESS)
    assert ("<error" in text) == (code == cli.FAILURE)


@pytest.mark.parametrize(
    "arguments",
    [
        ("ci",),
        ("ci", "empty.toml"),
        ("check", "cbmc", "a.c", "f", "missing.c"),
        ("verify", "-", "Any"),
    ],
)
def test_explains_what_it_cannot_read(
    local: Command,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("a.c").write_text("int f(void) { return 0; }", encoding="utf-8")
    Path("empty.toml").write_text("property = []", encoding="utf-8")
    assert local(*arguments) == cli.FAILURE
    assert capsys.readouterr().err.startswith("theophrastus: ")


@pytest.mark.parametrize(
    ("words", "terminal", "greets"),
    [
        ([], True, True),
        (["--help"], True, True),
        (["serve"], True, True),
        (["mcp"], True, False),
        (["check", "cbmc"], True, True),
        (["check", "cbmc", "--json"], True, False),
        (["list"], True, False),
        (["--help"], False, False),
    ],
)
def test_only_greets_a_person_who_is_starting_out(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    words: list[str],
    terminal: bool,
    greets: bool,
) -> None:
    monkeypatch.setattr("sys.stdout.isatty", lambda: terminal)
    cli._greet(words)
    assert (cli.BANNER in capsys.readouterr().out) is greets


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.anyio
async def test_follows_the_steps_on_a_terminal_only() -> None:
    screen, pipe = Terminal(), io.StringIO()
    for stream in (screen, pipe):
        async with Progress(stream) as progress:
            progress("Reading")
            progress("Searching")
    assert "✓ Reading (0s)\n" in screen.getvalue()
    assert "✓ Searching (0s)\n" in screen.getvalue()
    assert pipe.getvalue() == ""
