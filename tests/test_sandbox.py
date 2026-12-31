import pytest

from theophrastus.engines import create_engines
from theophrastus.sandbox import Sandbox, SandboxError
from theophrastus.settings import Settings

pytestmark = [pytest.mark.engine, pytest.mark.anyio]


@pytest.fixture
async def sandbox() -> tuple[Sandbox, str]:
    sandbox = Sandbox(Settings())
    engine = create_engines(sandbox)["cbmc"]
    if not await engine.image_id():
        pytest.skip("The cbmc image is not built.")
    return sandbox, engine.image


async def test_returns_status_output_and_files(sandbox: tuple[Sandbox, str]) -> None:
    runner, image = sandbox
    script = "cat a/b.txt; echo problem >&2; echo result > /tmp/out/report; exit 3"
    execution = await runner.run(image, {"a/b.txt": "hello"}, script, 20)
    assert (execution.status, execution.stdout, execution.stderr) == (3, "hello", "problem\n")
    assert execution.files["report"] == "result\n"
    assert not execution.timed_out


async def test_stops_a_script_that_runs_too_long(sandbox: tuple[Sandbox, str]) -> None:
    runner, image = sandbox
    execution = await runner.run(image, {}, "echo started; sleep 30", 1)
    assert execution.timed_out
    assert execution.stdout == "started\n"


@pytest.mark.parametrize(
    "attempt",
    [
        "getent hosts example.com",
        "touch /usr/local/bin/x",
        "cat /etc/shadow",
        "test -S /var/run/docker.sock",
        "test $(id -u) = 0",
    ],
)
async def test_isolates_untrusted_code(sandbox: tuple[Sandbox, str], attempt: str) -> None:
    runner, image = sandbox
    execution = await runner.run(image, {}, attempt, 10)
    assert execution.status != 0


async def test_reports_a_missing_image() -> None:
    with pytest.raises(SandboxError):
        await Sandbox(Settings()).run("theophrastus/none:none", {}, "true", 10)
