"""Exercises the API over HTTP with a scripted model and, where marked, a real engine."""

import io
import json
import sys
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from tests.conftest import example
from tests.test_agent import AVERAGE, FAITHFUL, SMALL_READINGS, ScriptedModel, plan
from theophrastus.agent.answers import Diagnosis, Explanation
from theophrastus.api import create_app
from theophrastus.domain import RunStatus
from theophrastus.engines import create_engines
from theophrastus.sandbox import Sandbox
from theophrastus.service import Service
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree
from theophrastus.store import Store

pytestmark = pytest.mark.anyio

FILES = [("files", ("moving_average.c", example("c/moving_average.c")))]


@asynccontextmanager
async def serve(data: Path, model: ScriptedModel) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(data_dir=data, attempts=2, engine_timeout=60)
    service = Service(settings, Store(data / "db"), model, create_engines(Sandbox(settings)))
    app = create_app(settings, service)
    transport = httpx.ASGITransport(app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://localhost") as client,
    ):
        yield client


async def finished(client: httpx.AsyncClient, run_id: str) -> dict[str, object]:
    """Follows the event stream, which only ends when the run does."""
    reply = await client.get(f"/api/runs/{run_id}/events", timeout=90)
    assert "data:" in reply.text
    run: dict[str, object] = (await client.get(f"/api/runs/{run_id}")).json()
    return run


@pytest.mark.engine
async def test_runs_a_submission_from_upload_to_bundle(tmp_path: Path) -> None:
    safe = "int average(int first, int second) { return (int)(((long)first + second) / 2); }"
    model = ScriptedModel(
        [AVERAGE, safe],
        plan("moving_average.c:average"),
        Diagnosis(explanation="The sum overflows.", cause="defect_in_code", advice=""),
        Explanation(explanation="Adds in a wider type."),
    )
    async with serve(tmp_path, model) as client:
        reply = await client.post("/api/runs", data={"objective": "Is it right?"}, files=FILES)
        assert reply.status_code == 201
        run = await finished(client, reply.json()["id"])
        assert run["status"] == "completed"
        [project] = (await client.get("/api/projects")).json()
        assert project["runs"][0]["verdicts"] == {"counterexample": 1}
        assert "'verdict': 'counterexample'" in str(run["properties"])

        text = (await client.get(f"/api/runs/{run['id']}/report.md")).text
        assert "**🔴 COUNTEREXAMPLE**" in text
        assert "reproduced it" in text
        assert "The sources were not changed." in text

        data = (await client.get(f"/api/runs/{run['id']}/bundle.zip")).content
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        assert {"report.md", "report.json", "junit.xml", "theophrastus.toml"} <= set(names)
        assert any(name.endswith("artifacts/reproducer.c") for name in names)
        assert "sources/moving_average.c" in names


@pytest.mark.engine
async def test_a_follow_up_sees_the_answers_and_reuses_the_sources(tmp_path: Path) -> None:
    model = ScriptedModel([SMALL_READINGS] * 2, *[plan("moving_average.c:average"), FAITHFUL] * 2)
    async with serve(tmp_path, model) as client:
        reply = await client.post("/api/runs", data={"objective": "First"}, files=FILES)
        first = await finished(client, reply.json()["id"])
        answer = {"answer": "It must round down."}
        await client.put(f"/api/runs/{first['id']}/questions/0", json=answer)
        form = {"objective": "Second", "previous_id": str(first["id"])}
        reply = await client.post("/api/runs", data=form)
        second = await finished(client, reply.json()["id"])
    assert second["project_id"] == first["project_id"]
    assert second["snapshot"] == first["snapshot"]
    assert "It must round down." in model.prompts[3]


@pytest.mark.engine
async def test_checks_a_given_specification_without_a_model(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        body = {
            "sources": {"moving_average.c": example("c/moving_average.c")},
            "target": {"path": "moving_average.c", "symbol": "average"},
            "engine": "cbmc",
            "specification": AVERAGE,
        }
        reply = await client.post("/api/checks", json=body, timeout=60)
    assert reply.json()["verdict"] == "counterexample"


async def test_reports_a_failing_model_instead_of_inventing_results(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        run = await finished(client, reply.json()["id"])
    assert run["status"] == "failed"
    assert run["error"]
    assert run["properties"] == []


async def test_accepts_large_folders(tmp_path: Path) -> None:
    files = [("files", (f"project/{number}.c", "int value;")) for number in range(1100)]
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=files)
        run = await finished(client, reply.json()["id"])
        assert len((await client.get(f"/api/runs/{run['id']}/sources")).json()) == len(files)


async def test_renames_and_deletes_a_project(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        run = await finished(client, reply.json()["id"])
        address = f"/api/projects/{run['project_id']}"
        await client.patch(address, json={"name": "Averages"})
        assert (await client.get("/api/projects")).json()[0]["name"] == "Averages"
        assert (await client.delete(address)).status_code == 204
        assert (await client.get("/api/projects")).json() == []
        assert (await client.get(f"/api/runs/{run['id']}")).status_code == 404


@pytest.mark.skipif(sys.platform == "win32", reason="Windows also searches its system folder.")
async def test_explains_that_docker_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    async with serve(tmp_path, ScriptedModel([])) as client:
        health = (await client.get("/api/health")).json()
    assert health["engine_problem"] == "Docker is not installed."
    assert not any(engine["ready"] for engine in health["engines"])


async def test_names_a_project_after_its_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fetch(url: str, _: httpx.AsyncClient) -> tuple[SourceTree, str]:
        return SourceTree({"main.c": "int main(void) { return 0; }"}), f"{url}@abc1234"

    monkeypatch.setattr("theophrastus.api.fetch_github", fetch)
    async with serve(tmp_path, ScriptedModel([])) as client:
        form = {"objective": "Any", "github": "https://github.com/owner/name"}
        await finished(client, (await client.post("/api/runs", data=form)).json()["id"])
        assert (await client.get("/api/projects")).json()[0]["name"] == "owner/name"


async def test_serves_the_interface_at_every_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("theophrastus.api._STATIC", tmp_path)
    async with serve(tmp_path / "data", ScriptedModel([])) as client:
        reply = await client.get("/projects")
        assert reply.status_code == 404
        assert "npm" in reply.json()["detail"]
        (tmp_path / "index.html").write_text("The interface")
        assert (await client.get("/projects")).text == "The interface"
        assert (await client.get("/api/missing")).status_code == 404


@pytest.mark.parametrize(
    ("form", "files", "status"),
    [
        ({}, FILES, 422),
        ({"objective": "Any", "previous_id": "missing"}, None, 404),
        ({"objective": "Any", "github": "https://example.com/a/b"}, None, 422),
        ({"objective": "Any"}, [("files", ("../../etc/passwd", "x"))], 422),
    ],
)
async def test_rejects_unusable_submissions(
    tmp_path: Path, form: dict[str, str], files: list[tuple[str, tuple[str, str]]], status: int
) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data=form, files=files)
    assert reply.status_code == status
    assert reply.json()["detail"]


async def test_rejects_other_websites_and_hosts(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        foreign = {"Origin": "https://evil.example"}
        reply = await client.post("/api/runs", data={"objective": "Any"}, headers=foreign)
        assert reply.status_code == 403
        reply = await client.get("/api/projects", headers={"Host": "evil.example"})
        assert reply.status_code == 400


async def test_marks_interrupted_runs_after_a_restart(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        run = await finished(client, reply.json()["id"])
    store = Store(tmp_path / "db")
    stored = store.run(str(run["id"]))
    assert stored is not None
    store.save_run(stored.model_copy(update={"status": RunStatus.RUNNING, "error": ""}))
    store.close()
    async with serve(tmp_path, ScriptedModel([])) as client:
        again = (await client.get(f"/api/runs/{run['id']}")).json()
    assert again["status"] == "failed"
    assert "stopped" in json.dumps(again["error"])
