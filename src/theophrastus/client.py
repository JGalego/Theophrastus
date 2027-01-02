"""A Python client for a running Theophrastus server."""

import json
from collections.abc import AsyncIterator, Mapping
from types import TracebackType
from typing import Any, Self

import httpx

from theophrastus.domain import Concern, Event, Evidence, Run

DEFAULT_URL = "http://127.0.0.1:8080"
# A server can take long to answer while it reads a large project, but not to accept a connection.
_TIMEOUT = httpx.Timeout(10, read=None, write=None)

type Json = Any


class ClientError(Exception):
    """The server is unreachable or refused a request."""


class Client:
    """Use as `async with Client() as client`."""

    def __init__(
        self, url: str = DEFAULT_URL, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.url = url.rstrip("/")
        self._http = httpx.AsyncClient(
            base_url=f"{self.url}/api", transport=transport, timeout=_TIMEOUT
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self._http.aclose()

    async def guide(self, engine: str) -> str:
        return (await self._send("GET", f"/engines/{engine}/guide")).text

    async def projects(self) -> Json:
        return (await self._send("GET", "/projects")).json()

    async def rename(self, project_id: str, name: str) -> None:
        await self._send("PATCH", f"/projects/{project_id}", json={"name": name})

    async def delete(self, project_id: str) -> None:
        await self._send("DELETE", f"/projects/{project_id}")

    async def start(
        self,
        objective: str,
        sources: Mapping[str, str] | None = None,
        *,
        name: str = "",
        github: str = "",
        documents: Mapping[str, str] | None = None,
        previous_id: str = "",
        model: str = "",
    ) -> Run:
        """Starts a run on the given files, a GitHub repository or an earlier run."""
        form = {
            "objective": objective,
            "name": name,
            "github": github,
            "previous_id": previous_id,
            "model": model,
        }
        parts = [
            (kind, (path, text.encode(errors="surrogateescape")))
            for kind, files in (("files", sources), ("documents", documents))
            for path, text in (files or {}).items()
        ]
        reply = await self._send("POST", "/runs", data=form, files=parts or None)
        return Run.model_validate_json(reply.content)

    async def run(self, run_id: str) -> Run:
        return Run.model_validate_json((await self._send("GET", f"/runs/{run_id}")).content)

    async def follow(self, run_id: str) -> AsyncIterator[Event]:
        """Yields progress until the run ends."""
        try:
            async with self._http.stream("GET", f"/runs/{run_id}/events") as reply:
                if reply.is_error:
                    await reply.aread()
                    _raise(reply)
                async for line in reply.aiter_lines():
                    if line.startswith("data:"):
                        yield Event.model_validate_json(line.removeprefix("data:"))
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error

    async def cancel(self, run_id: str) -> None:
        await self._send("POST", f"/runs/{run_id}/cancel")

    async def answer(self, run_id: str, number: int, answer: str) -> None:
        body = {"answer": answer}
        await self._send("PUT", f"/runs/{run_id}/questions/{number}", json=body)

    async def report(self, run_id: str) -> str:
        return (await self._send("GET", f"/runs/{run_id}/report.md")).text

    async def bundle(self, run_id: str) -> bytes:
        return (await self._send("GET", f"/runs/{run_id}/bundle.zip")).content

    async def check(
        self,
        sources: Mapping[str, str],
        target: tuple[str, str],
        engine: str,
        specification: str,
        concern: Concern = Concern.CORRECTNESS,
    ) -> Evidence:
        """Runs one engine on a specification you wrote."""
        body = {
            "sources": dict(sources),
            "target": {"path": target[0], "symbol": target[1]},
            "engine": engine,
            "specification": specification,
            "concern": concern,
        }
        reply = await self._send("POST", "/checks", json=body)
        return Evidence.model_validate_json(reply.content)

    async def _send(self, method: str, path: str, **options: Any) -> httpx.Response:
        try:
            reply = await self._http.request(method, path, **options)
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error
        if reply.is_error:
            _raise(reply)
        return reply

    def _unreachable(self, error: httpx.HTTPError) -> ClientError:
        detail = str(error) or type(error).__name__
        return ClientError(f"No server answers at {self.url}. Run `theophrastus serve`. {detail}")


def _raise(reply: httpx.Response) -> None:
    try:
        detail = reply.json()["detail"]
    except (json.JSONDecodeError, LookupError, TypeError):
        detail = reply.text
    raise ClientError(f"The server answered {reply.status_code}. {detail}")
