"""The contract every verification engine fulfils."""

import hashlib
import inspect
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from theophrastus.analysis import CodeMap, Unit
from theophrastus.domain import (
    Assumption,
    Concern,
    Evidence,
    Language,
    Target,
    Verdict,
    readable,
)
from theophrastus.sandbox import Sandbox, SandboxError


def _unheard(step: str) -> None:
    """Stands in when nobody is following the steps of a task."""


class SpecificationError(Exception):
    """The specification breaks a rule that keeps verdicts meaningful."""


@dataclass(frozen=True)
class Task:
    """One property to check. An empty specification means the sources already contain it."""

    sources: Mapping[str, str]
    code: CodeMap
    target: Target
    concern: Concern
    specification: str
    timeout: int
    report: Callable[[str], None] = _unheard
    """Told about each step as it starts."""

    @property
    def unit(self) -> Unit:
        unit = self.code.find(self.target)
        if unit is None:
            raise SpecificationError(f"{self.target.path} does not define {self.target.symbol}.")
        return unit


class Engine(ABC):
    """Translates a task into tool invocations and their output into evidence.

    An engine is a package that also holds its `Dockerfile` and `guide.md`, which teaches a
    specification author the notation the adapter accepts.
    """

    name: ClassVar[str]
    title: ClassVar[str]
    languages: ClassVar[frozenset[Language]]
    strengths: ClassVar[str]
    homepage: ClassVar[str]
    licence: ClassVar[str]

    def __init__(self, sandbox: Sandbox) -> None:
        self._sandbox = sandbox

    @cached_property
    def directory(self) -> Path:
        return Path(inspect.getfile(type(self))).parent

    @cached_property
    def guide(self) -> str:
        return (self.directory / "guide.md").read_text(encoding="utf-8")

    def outline(self, unit: Unit) -> str:  # noqa: ARG002
        """The start of a specification for a unit, or nothing if its author has to begin."""
        return ""

    @cached_property
    def image(self) -> str:
        """The image name. Its tag identifies the exact Dockerfile it was built from."""
        digest = hashlib.sha256((self.directory / "Dockerfile").read_bytes()).hexdigest()
        return f"theophrastus/{self.name}:{digest[:12]}"

    async def image_id(self) -> str:
        return await self._sandbox.image_id(self.image)

    async def build(self) -> None:
        await self._sandbox.build(self.image, self.directory)

    async def verify(self, task: Task) -> Evidence:
        """Checks a task. Every failure becomes evidence, so nothing is ever reported as passed
        by accident."""
        image_id = ""
        try:
            image_id = await self.image_id()
            if not image_id:
                reason = f"The image is missing. Run `theophrastus engines build {self.name}`."
                return Evidence(verdict=Verdict.ERROR, reason=reason)
            task.report(f"Checking with {self.title}")
            evidence = await self._verify(task)
        except SpecificationError as error:
            evidence = Evidence(verdict=Verdict.ERROR, reason=f"Specification rejected. {error}")
        except SandboxError as error:
            evidence = Evidence(verdict=Verdict.ERROR, reason=f"The sandbox failed. {error}")
        except (LookupError, ValueError) as error:
            reason = f"{self.title} returned a report the adapter does not understand."
            evidence = Evidence(verdict=Verdict.ERROR, reason=reason, log=repr(error))
        if evidence.verdict in (Verdict.PROVEN, Verdict.BOUNDED_PASS) and not evidence.checks:
            reason = f"{self.title} reported success without checking anything."
            evidence = evidence.model_copy(update={"verdict": Verdict.ERROR, "reason": reason})
        image = f"{self.image}@{image_id}" if image_id else ""
        return Evidence.model_validate(readable({**evidence.model_dump(), "image": image}))

    @abstractmethod
    async def _verify(self, task: Task) -> Evidence: ...


def passed(assumptions: list[Assumption]) -> Verdict:
    """Classifies a pass. Any bound on the search rules out a claim of proof."""
    bounded = any(assumption.kind == "bound" for assumption in assumptions)
    return Verdict.BOUNDED_PASS if bounded else Verdict.PROVEN


def plural(count: int, noun: str) -> str:
    if count == 1:
        return f"{count} {noun}"
    return f"{count} {noun[:-1]}ies" if noun.endswith("ty") else f"{count} {noun}s"
