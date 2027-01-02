"""Exercises the API over HTTP with a scripted model and, where marked, a real engine."""

import asyncio
import io
import json
import sqlite3
import sys
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from mcp import Client as McpClient
from pydantic import BaseModel

from tests.conftest import example
from tests.test_agent import AVERAGE, FAITHFUL, SMALL_READINGS, ScriptedModel, plan
from tests.test_domain import settled
from tests.test_report import run_of
from theophrastus.agent.answers import Diagnosis, Explanation
from theophrastus.api import create_app
from theophrastus.client import Client
from theophrastus.domain import Project, Question, Run, RunStatus, Verdict
from theophrastus.engines import create_engines
from theophrastus.mcp_server import create_mcp_server
from theophrastus.models import Heard
from theophrastus.sandbox import Sandbox
from theophrastus.service import Service
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree
from theophrastus.store import Store

pytestmark = pytest.mark.anyio

FILES = [("files", ("moving_average.c", example("c/moving_average.c")))]


class StallingModel(ScriptedModel):
    """Plans and then never finishes a specification."""

    def __init__(self, *answers: BaseModel) -> None:
        super().__init__([], *answers)
        self.asked = asyncio.Event()

    async def _chat(
        self, messages: list[dict[str, str]], schema: dict[str, object] | None, heard: Heard
    ) -> None:
        if schema is None:
            self.asked.set()
            await asyncio.Event().wait()
        await super()._chat(messages, schema, heard)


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
        assert {"report.md", "report.json", "junit.xml"} <= set(names)
        assert "theophrastus.toml" not in names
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
        await client.patch(address, json={"name": " Averages "})
        assert (await client.patch(address, json={"name": " "})).status_code == 422
        assert (await client.get("/api/projects")).json()[0]["name"] == "Averages"
        assert (await client.delete(address)).status_code == 204
        assert (await client.get("/api/projects")).json() == []
        assert (await client.get(f"/api/runs/{run['id']}")).status_code == 404
        assert (await client.get(f"/api/runs/{run['id']}/events")).status_code == 404


async def test_stops_a_run_that_waits_and_keeps_its_answers_for_later(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    service = Service(settings, Store(tmp_path / "db"), ScriptedModel([]), {})
    app = create_app(settings, service)
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        # Nothing takes runs from the queue, because the service was never started.
        app.state.service = service
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        address = f"/api/runs/{reply.json()['id']}"
        early = await client.put(f"{address}/questions/0", json={"answer": "Yes."})
        assert early.status_code == 409
        assert (await client.post(f"{address}/cancel")).status_code == 204
        assert (await client.get(address)).json()["status"] == "cancelled"
        assert "data:" in (await client.get(f"{address}/events")).text
        assert (
            await client.put(f"{address}/questions/0", json={"answer": "Yes."})
        ).status_code == 404
    service.store.close()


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
        (tmp_path / "app.js").write_text("The script")
        assert (await client.get("/projects")).text == "The interface"
        assert (await client.get("/app.js")).text == "The script"
        assert (await client.get("/..%2Fdb")).text == "The interface"
        assert (await client.get("/%00")).text == "The interface"
        assert (await client.get("/api/missing")).status_code == 404
        assert (await client.get("/docs")).text == "The interface"


@pytest.mark.parametrize(
    ("form", "files", "status"),
    [
        ({}, FILES, 422),
        ({"objective": " "}, FILES, 422),
        ({"objective": "Any", "github": "https://github.com/owner/name"}, FILES, 422),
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


@pytest.mark.parametrize(
    ("document", "problem"),
    [(b"\x89PNG\0\0", "is not text"), (b"x" * (1024 * 1024 + 1), "exceed")],
)
async def test_rejects_documents_a_model_cannot_read(
    tmp_path: Path, document: bytes, problem: str
) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        files = [("files", ("a.c", b"int a;")), ("documents", ("requirements", document))]
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=files)
    assert reply.status_code == 422
    assert problem in reply.json()["detail"]


async def test_rejects_other_websites_and_hosts(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel([])) as client:
        form = {"objective": "Any"}
        foreign = {"Origin": "https://evil.example"}
        reply = await client.post("/api/runs", data=form, files=FILES, headers=foreign)
        assert reply.status_code == 403
        own = {"Origin": "http://localhost"}
        reply = await client.post("/api/runs", data=form, files=FILES, headers=own)
        assert reply.status_code == 201
        reply = await client.get("/api/projects", headers={"Host": "evil.example"})
        assert reply.status_code == 400
        embedded = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}
        assert (await client.get("/api/health", headers=embedded)).status_code == 403
        followed = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}
        reply = await client.get("/api/projects", headers=followed)
        assert reply.status_code == 200
        assert reply.headers["Content-Security-Policy"] == "frame-ancestors 'none'"


@pytest.mark.parametrize(("host", "own"), [("192.0.2.7", "192.0.2.7"), ("::", "[::1]")])
async def test_always_answers_at_its_own_address(tmp_path: Path, host: str, own: str) -> None:
    settings = Settings(data_dir=tmp_path, host=host, allowed_hosts=["verify.example"])
    app = create_app(settings, Service(settings, Store(tmp_path / "db"), ScriptedModel([]), {}))
    transport = httpx.ASGITransport(app)
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=transport) as client:
        assert (await client.get(f"http://{own}:8080/api/projects")).status_code == 200
        assert (await client.get("http://verify.example/api/projects")).status_code == 200
        assert (await client.get("http://localhost/api/projects")).status_code == 400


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


async def test_a_stopped_run_settles_nothing_it_had_not_finished(tmp_path: Path) -> None:
    model = StallingModel(plan("moving_average.c:average"))
    async with serve(tmp_path, model) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        address = f"/api/runs/{reply.json()['id']}"
        await model.asked.wait()
        assert (await client.get(address)).json()["properties"][0]["status"] == "running"
        assert (await client.post(f"{address}/cancel")).status_code == 204
        run = (await client.get(address)).json()
    assert run["status"] == "cancelled"
    assert [(item["status"], item["verdict"]) for item in run["properties"]] == [("pending", None)]


async def test_a_run_ends_even_when_its_result_cannot_be_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = []
    save = Store.save_snapshot

    def fail_later(store: Store, sources: SourceTree) -> None:
        saved.append(sources)
        if len(saved) > 1:
            raise sqlite3.OperationalError("The disk is full.")
        save(store, sources)

    monkeypatch.setattr(Store, "save_snapshot", fail_later)
    async with serve(tmp_path, ScriptedModel([])) as client:
        reply = await client.post("/api/runs", data={"objective": "Any"}, files=FILES)
        run = await finished(client, reply.json()["id"])
    assert run["status"] == "failed"
    assert run["error"] == "Theophrastus failed unexpectedly."


async def test_tells_a_coding_agent_what_a_verdict_depends_on(tmp_path: Path) -> None:
    item = settled((Verdict.COUNTEREXAMPLE, []), (Verdict.BOUNDED_PASS, ["a >= 0"]))
    item.attempts[1].evidence.limitations = ["Loops ran at most 4 times."]
    settings = Settings(data_dir=tmp_path)
    store = Store(tmp_path / "db")
    project = Project(name="Averages", origin="Upload")
    store.save_project(project)
    run = run_of(item, project_id=project.id)
    store.save_run(run)
    app = create_app(settings, Service(settings, store, ScriptedModel([]), {}))
    async with (
        app.router.lifespan_context(app),
        Client("http://localhost", httpx.ASGITransport(app)) as client,
        McpClient(create_mcp_server(client, local=False)) as agent,
    ):
        result = await agent.call_tool("wait", {"run_id": run.id})
        tools = {
            tool.name: tool.input_schema["properties"] for tool in (await agent.list_tools()).tools
        }
    assert result.structured_content is not None
    [shown] = result.structured_content["properties"]
    assert shown["verdict"] == "bounded_pass"
    assert shown["limitations"] == ["Loops ran at most 4 times."]
    assert shown["earlier_violation"] == "Result 1."
    assert [added["condition"] for added in shown["added_restrictions"]] == ["a >= 0"]
    assert "concern" in tools["check"]
    assert "documents" in tools["verify"]


def test_stores_a_run_whose_sources_hold_bytes_that_are_not_text(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    project = Project(name="Names", origin="Upload")
    store.save_project(project)
    run = Run(project_id=project.id, snapshot="0" * 64, objective="Check caf\udce9.c")
    store.save_run(run)
    store.add_event(run.id, "Found caf\udce9.c.")
    stored = store.run(run.id)
    [event] = store.events(run.id)
    store.close()
    assert stored is not None
    assert stored.objective == "Check caf\ufffd.c"
    assert event.message == "Found caf\ufffd.c."


async def test_answers_a_follow_up_and_keeps_every_call(tmp_path: Path) -> None:
    model = ScriptedModel(["Because the sum overflows."])
    store = Store(tmp_path / "db")
    run = run_of(settled((Verdict.COUNTEREXAMPLE, [])))
    store.save_project(Project(id=run.project_id, name="average", origin="Upload"))
    run.status, run.snapshot = RunStatus.COMPLETED, SourceTree({}).digest
    store.save_snapshot(SourceTree({}))
    store.save_run(run)
    store.close()
    async with serve(tmp_path, model) as client:
        reply = await client.post(f"/api/runs/{run.id}/ask", json={"question": "Why did it fail?"})
        assert reply.status_code == 201
        assert "Because the sum overflows." in reply.json()["reply"]
        [kept] = (await client.get(f"/api/runs/{run.id}/exchanges")).json()
        assert kept["question"] == "Why did it fail?"
        assert "Verdict: counterexample" in kept["prompt"]
        address = f"/api/runs/{run.id}/transcript.md"
        copied = (await client.get(address)).text
        assert "Why did it fail?" in copied
        assert "not a verdict" in copied
        assert "COUNTEREXAMPLE" in copied
        assert "Prompt:" not in copied
        assert "<details>" not in copied
        assert "Prompt:" in (await client.get(address, params={"full": True})).text


async def test_runs_and_follow_ups_use_the_chosen_model(tmp_path: Path) -> None:
    first, second = ScriptedModel([]), ScriptedModel([])
    first.name, second.name = "small", "large"
    settings = Settings(data_dir=tmp_path)
    models = {"here": first, "there": second}
    app = create_app(settings, Service(settings, Store(tmp_path / "db"), models, {}))
    transport = httpx.ASGITransport(app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://localhost") as client,
    ):
        health = (await client.get("/api/health")).json()
        assert [(m["id"], m["name"]) for m in health["models"]] == [
            ("here", "small"),
            ("there", "large"),
        ]
        plain = (await client.post("/api/runs", data={"objective": "a"})).json()
        assert (plain["choice"], plain["model"]) == ("here", "small")
        chosen = (await client.post("/api/runs", data={"objective": "b", "model": "there"})).json()
        assert (chosen["choice"], chosen["model"]) == ("there", "large")
        follow = {"objective": "c", "previous_id": chosen["id"]}
        assert (await client.post("/api/runs", data=follow)).json()["choice"] == "there"
        unknown = await client.post("/api/runs", data={"objective": "d", "model": "gone"})
        assert unknown.status_code == 404


async def test_an_answer_counts_in_later_turns_of_a_conversation(tmp_path: Path) -> None:
    model = ScriptedModel(["It is assumed."])
    store = Store(tmp_path / "db")
    first = run_of(settled((Verdict.COUNTEREXAMPLE, [])))
    first.status, first.snapshot = RunStatus.COMPLETED, SourceTree({}).digest
    first.questions = [Question(question="Negative inputs?", assumption="No.", answer="Never.")]
    later = first.model_copy(update={"id": "later", "previous_id": first.id, "questions": []})
    store.save_project(Project(id=first.project_id, name="middle", origin="Upload"))
    store.save_snapshot(SourceTree({}))
    store.save_run(first)
    store.save_run(later)
    store.close()
    async with serve(tmp_path, model) as client:
        reply = await client.post("/api/runs/later/ask", json={"question": "Why?"})
        assert "Negative inputs? Answer of the user: Never." in reply.json()["prompt"]
