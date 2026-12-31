"""Repeats known specifications without a server or a model, for continuous integration."""

import asyncio
import tomllib
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

from pydantic import BaseModel, ValidationError

from theophrastus.analysis import CodeMap
from theophrastus.domain import (
    PASSES,
    Attempt,
    Concern,
    Property,
    Run,
    RunStatus,
    Target,
    Verdict,
)
from theophrastus.engines import create_engines
from theophrastus.engines.base import Engine, Task
from theophrastus.local import read_directory
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings


class ManifestError(Exception):
    """The manifest is missing or invalid."""


class Entry(BaseModel):
    title: str
    engine: str
    file: str
    symbol: str
    specification: str = ""
    concern: Concern = Concern.CORRECTNESS
    expect: Verdict = Verdict.PROVEN


class Manifest(BaseModel):
    property: list[Entry]


def load(path: Path) -> Manifest:
    try:
        return Manifest.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise ManifestError(f"{path} cannot be used. {error}") from error


def meets(verdict: Verdict | None, expected: Verdict) -> bool:
    """A proof also satisfies an expected bounded pass, but never the other way round."""
    if expected is Verdict.BOUNDED_PASS:
        return verdict in PASSES
    return verdict is expected


async def repeat(manifest: Path, settings: Settings) -> AsyncIterator[tuple[Property, Entry]]:
    """Checks every property of the manifest and yields results in its order."""
    entries = load(manifest).property
    root = manifest.parent
    sources = read_directory(root)
    code = CodeMap(sources)
    engines = create_engines(Sandbox(settings))
    checks = [
        asyncio.create_task(_check(entry, root, (sources, code), engines, settings))
        for entry in entries
    ]
    for entry, check in zip(entries, checks, strict=True):
        yield await check, entry


def as_run(results: list[Property], root: Path) -> Run:
    """Wraps results in a run, so that they share the report formats."""
    return Run(
        project_id="",
        snapshot=read_directory(root).digest,
        objective="Repeat the specifications of the manifest.",
        status=RunStatus.COMPLETED,
        properties=results,
    )


async def _check(
    entry: Entry,
    root: Path,
    project: tuple[Mapping[str, str], CodeMap],
    engines: Mapping[str, Engine],
    settings: Settings,
) -> Property:
    sources, code = project
    if entry.engine not in engines:
        raise ManifestError(f"There is no engine named {entry.engine}.")
    try:
        text = (
            (root / entry.specification).read_text(encoding="utf-8") if entry.specification else ""
        )
    except OSError as error:
        raise ManifestError(f"The specification of {entry.title} is missing. {error}") from error
    target = Target(path=entry.file, symbol=entry.symbol)
    task = Task(
        sources=sources,
        code=code,
        target=target,
        concern=entry.concern,
        specification=text.strip(),
        timeout=settings.engine_timeout,
    )
    evidence = await engines[entry.engine].verify(task)
    return Property(
        title=entry.title,
        statement=entry.title,
        concern=entry.concern,
        engine=entry.engine,
        target=target,
        origin="existing",
        status="done",
        attempts=[Attempt(engine=entry.engine, specification=text, evidence=evidence)],
    )
