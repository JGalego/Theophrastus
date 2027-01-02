"""Runs Theophrastus inside a web page, where the engines and the model are WebAssembly modules.

Planning, the rules for specifications and the evidence are the same as on a server. Only the
functions that reach the engines and the model differ. They exchange JSON with the page.
"""

import json
import re
from collections.abc import Awaitable, Callable
from typing import override

import httpx

from theophrastus.agent import Investigation, Tools
from theophrastus.analysis import CodeMap, language_of
from theophrastus.browser.cbmc import BrowserCbmc, CbmcModule
from theophrastus.browser.webassembly import RunProgram, VersionOf
from theophrastus.browser.yosys import Yosys, YosysModule
from theophrastus.domain import Concern, Run, RunStatus, Target
from theophrastus.engines.base import Engine, SpecificationError, Task
from theophrastus.models import Json, ModelError, OpenAICompatible
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree

_TIMEOUT = 60
_CALL = re.compile(r"(\w+)\s*\(")

type Chat = Callable[[str], Awaitable[str]]
"""Takes a request for a chat completion as JSON and returns the reply as JSON."""


class Page:
    """What the web page calls."""

    def __init__(self, run: RunProgram, version_of: VersionOf) -> None:
        self._settings = Settings(
            model_context=8192, properties=1, attempts=3, engine_timeout=_TIMEOUT
        )
        engines: list[Engine] = [
            BrowserCbmc(CbmcModule(self._settings, run, version_of)),
            Yosys(YosysModule(self._settings, run, version_of)),
        ]
        self._engines = {engine.name: engine for engine in engines}

    async def check(self, path: str, source: str, symbol: str, specification: str) -> str:
        """Runs an engine on a specification the visitor wrote. No model is involved.

        Without a symbol, it is about the first function of the source file it calls.
        """
        sources = {path: source}
        code = CodeMap(sources)
        names = [symbol] if symbol else _CALL.findall(specification)
        targets = [Target(path=path, symbol=name) for name in names]
        target = next(filter(code.find, targets), None)
        if target is None:
            raise SpecificationError(f"The specification calls no function of {path}.")
        task = Task(
            sources=sources,
            code=code,
            target=target,
            concern=Concern.CORRECTNESS,
            specification=specification,
            timeout=_TIMEOUT,
        )
        language = language_of(path)
        [engine] = [e for e in self._engines.values() if language in e.languages]
        return (await engine.verify(task)).model_dump_json()

    async def investigate(  # noqa: PLR0913, PLR0917
        self,
        path: str,
        source: str,
        objective: str,
        model: str,
        chat: Chat,
        report: Callable[[str, str], None],
    ) -> None:
        """Lets the model of the visitor investigate. `report` gets a message and the run."""
        tree = SourceTree({path: source})
        run = Run(project_id="", snapshot=tree.digest, objective=objective, model=model)
        run.status = RunStatus.RUNNING
        tools = Tools(
            model=_PageModel(self._settings, model, chat),
            engines=self._engines,
            settings=self._settings,
        )

        def tell(message: str, _: str | None = None) -> None:
            report(message, run.model_dump_json())

        try:
            await Investigation(run, tree, None, tools, tell).conduct()
        except ModelError as error:
            run.status, run.error = RunStatus.FAILED, str(error)
            tell("The investigation failed.")
        else:
            run.status = RunStatus.COMPLETED
            tell("The investigation is complete.")


class _PageModel(OpenAICompatible):
    def __init__(self, settings: Settings, name: str, chat: Chat) -> None:
        super().__init__(settings, httpx.AsyncClient())
        self.name = name
        self._complete = chat

    @override
    async def _stream(
        self, path: str, body: Json, headers: dict[str, str], take: Callable[[Json], None]
    ) -> None:
        """The page hands back the whole reply at once."""
        take(json.loads(await self._complete(json.dumps(body))))
