"""Uses a live server the way people and coding agents do: command line, MCP and CI."""

import socket
import sys
import threading
import zipfile
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

import pytest
import uvicorn
from mcp import Client as McpClient

from tests.conftest import EXAMPLES
from tests.test_agent import AVERAGE, FAITHFUL, SMALL_READINGS, ScriptedModel, plan
from theophrastus import cli
from theophrastus.agent.answers import Diagnosis, Explanation
from theophrastus.api import create_app
from theophrastus.client import Client
from theophrastus.engines import create_engines
from theophrastus.mcp_server import create_mcp_server
from theophrastus.sandbox import Sandbox
from theophrastus.service import Service
from theophrastus.settings import Settings
from theophrastus.store import Store

pytestmark = pytest.mark.engine

SOURCE = str(EXAMPLES / "c" / "moving_average.c")
SAFE = "int average(int first, int second) { return (int)(((long)first + second) / 2); }"

type Command = Callable[..., int]


@pytest.fixture
def server(tmp_path: Path) -> Iterator[str]:
    """Runs the real application on a free port. The model finds a defect, then a bounded pass."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    settings = Settings(data_dir=tmp_path, port=port, attempts=2, engine_timeout=60)
    running: list[uvicorn.Server] = []

    def run() -> None:
        proposal = plan("moving_average.c:average")
        model = ScriptedModel(
            [AVERAGE, SAFE, SMALL_READINGS],
            proposal,
            proposal,
            Diagnosis(explanation="The sum overflows.", cause="defect_in_code", advice=""),
            Explanation(explanation="Adds in a wider type."),
            FAITHFUL,
        )
        engines = create_engines(Sandbox(settings))
        service = Service(settings, Store(tmp_path / "db"), model, engines)
        config = uvicorn.Config(create_app(settings, service), port=port, log_level="warning")
        running.append(uvicorn.Server(config))
        running[0].run()

    thread = threading.Thread(target=run)
    thread.start()
    while not running or not running[0].started:
        thread.join(0.05)
    yield f"http://127.0.0.1:{port}"
    running[0].should_exit = True
    thread.join()


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> Command:
    def run(*arguments: str) -> int:
        monkeypatch.setattr(sys, "argv", ["theophrastus", *arguments])
        with pytest.raises(SystemExit) as exit_:
            cli.main()
        return int(exit_.value.code or 0)

    return run


@pytest.fixture
def command(server: str, local: Command) -> Command:
    return partial(local, "--server", server)


def test_command_line(command: Command, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert command("verify", SOURCE, "Is it right?", "--name", "Averages") == cli.UNSATISFIED
    output = capsys.readouterr().out
    run_id = output.split("Run ")[1].split(":")[0]
    assert "🔴 COUNTEREXAMPLE  Result is right  (moving_average.c:average)" in output
    assert "A correction passes the same specification" in output
    assert "Question 1: May it round?" in output

    assert command("answer", run_id, "1", "Yes.") == cli.SUCCESS
    assert command("continue", run_id, "Check small readings") == cli.SUCCESS
    assert "BOUNDED PASS" in capsys.readouterr().out
    assert command("show", run_id, "--report") == cli.SUCCESS
    assert "# Verification report for Averages" in capsys.readouterr().out
    assert command("download", run_id, "--output", str(tmp_path / "bundle.zip")) == cli.SUCCESS
    assert "report.md" in zipfile.ZipFile(tmp_path / "bundle.zip").namelist()
    assert command("list") == cli.SUCCESS
    assert "Averages" in capsys.readouterr().out


@pytest.mark.anyio
async def test_mcp_tools(server: str) -> None:
    async with Client(server) as client:
        async with McpClient(create_mcp_server(client, local=True)) as agent:
            started = await agent.call_tool(
                "verify_directory", {"objective": "Is it right?", "path": SOURCE}
            )
            assert started.structured_content is not None
            run_id = started.structured_content["run_id"]
            result = await agent.call_tool("wait", {"run_id": run_id})
            assert result.structured_content is not None
            assert result.structured_content["status"] == "completed"
            [item] = result.structured_content["properties"]
            assert (item["verdict"], item["has_correction"]) == ("counterexample", True)
        async with McpClient(f"{server}/mcp") as remote:
            names = {tool.name for tool in (await remote.list_tools()).tools}
            assert "verify" in names
            assert "verify_directory" not in names
            guide = await remote.call_tool("engine_guide", {"engine": "cbmc"})
            assert "INPUT(type, name)" in str(guide.content)


def test_check(
    local: Command,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The specification lies next to the code and paths are relative to the working directory."""
    monkeypatch.chdir(tmp_path)
    folder = Path("project", "src")
    folder.mkdir(parents=True)
    (folder / "average.c").write_text(Path(SOURCE).read_text(encoding="utf-8"))
    (folder / "average.spec.c").write_text(AVERAGE)
    arguments = ["check", "--project", "project", "cbmc", "project/src/average.c", "average"]
    assert local(*arguments, "project/src/average.spec.c") == cli.UNSATISFIED
    output = capsys.readouterr().out
    assert "mean = " in output
    assert "Running the compiled code with these inputs reproduced it." in output
    assert local("check", "cbmc", SOURCE, "average") == cli.FAILURE
    assert "is not inside" in capsys.readouterr().err


def test_continuous_integration(
    local: Command,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = (EXAMPLES / "c" / "moving_average.c").read_text()
    (tmp_path / "average.c").write_text(
        source.replace("(first + second)", "((long)first + second)")
    )
    (tmp_path / "average.spec.c").write_text(AVERAGE)
    (tmp_path / "theophrastus.toml").write_text(
        '[[property]]\ntitle = "In between"\nengine = "cbmc"\nfile = "average.c"\n'
        'symbol = "average"\nspecification = "average.spec.c"\nexpect = "proven"\n'
    )
    monkeypatch.chdir(tmp_path)
    assert local("ci", "--junit", "junit.xml") == cli.SUCCESS
    assert "PROVEN" in Path("junit.xml").read_text(encoding="utf-8")

    (tmp_path / "average.c").write_text(source)
    assert local("ci", "--junit", "junit.xml") == cli.UNSATISFIED
    assert "Expected 🟢 PROVEN." in capsys.readouterr().out
    assert "<failure" in Path("junit.xml").read_text(encoding="utf-8")
