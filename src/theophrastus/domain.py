"""The vocabulary shared by every component.

A run investigates one objective against one snapshot of a project. It holds properties, each
property holds attempts, and each attempt holds the evidence an engine produced. A verdict is only
ever computed by an engine adapter from that engine's output.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, computed_field


class Verdict(StrEnum):
    """What the evidence for a property supports."""

    PROVEN = "proven"
    BOUNDED_PASS = "bounded_pass"
    COUNTEREXAMPLE = "counterexample"
    INCONCLUSIVE = "inconclusive"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


VERDICT_MEANING = {
    Verdict.PROVEN: "Established by the engine within the stated model and assumptions.",
    Verdict.BOUNDED_PASS: "No violation exists within the stated bounds. Beyond them, unknown.",
    Verdict.COUNTEREXAMPLE: "The engine found a concrete violation.",
    Verdict.INCONCLUSIVE: "The engine could neither establish nor refute the property.",
    Verdict.UNSUPPORTED: "The code or property is outside what the engine can analyse.",
    Verdict.ERROR: "Verification did not complete because of a technical failure.",
}
VERDICT_EMOJI = {
    Verdict.PROVEN: "🟢",
    Verdict.BOUNDED_PASS: "🔵",
    Verdict.COUNTEREXAMPLE: "🔴",
    Verdict.INCONCLUSIVE: "🟡",
    Verdict.UNSUPPORTED: "⚪",
    Verdict.ERROR: "🟣",
}


PASSES = {Verdict.PROVEN, Verdict.BOUNDED_PASS}
CONCLUSIVE = PASSES | {Verdict.COUNTEREXAMPLE}


class Language(StrEnum):
    C = "c"
    CPP = "cpp"
    RUST = "rust"
    VERILOG = "verilog"
    LEAN = "lean"


class Concern(StrEnum):
    """The kind of question a property asks."""

    CORRECTNESS = "correctness"
    SAFETY = "safety"
    MEMORY_SAFETY = "memory_safety"
    CONCURRENCY = "concurrency"
    LOGIC = "logic"


class Priority(StrEnum):
    """How much harm a violation would do to the people who ship or run the code."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Location(BaseModel):
    path: str
    line: int


class Assumption(BaseModel):
    """Something the verdict depends on.

    A `precondition` constrains callers, a `bound` limits the search, a `stub` replaces code the
    engine did not see, and a `model` assumption comes from the engine's view of the platform.
    """

    kind: Literal["precondition", "bound", "stub", "model"]
    condition: str
    reason: str = ""


class Check(BaseModel):
    """One question the engine answered."""

    description: str
    status: Literal["passed", "failed", "unknown"]
    location: Location | None = None


class Step(BaseModel):
    """A point in a counterexample and the values observed there."""

    label: str
    values: dict[str, str]


class Counterexample(BaseModel):
    """A concrete violation. `replayed` means that executing the compiled code reproduced it."""

    violated: str
    location: Location | None = None
    steps: list[Step]
    replayed: bool = False


class Coverage(BaseModel):
    """How much of the target the engine could reach under the assumptions."""

    reached: int
    total: int
    unreached_lines: list[int] = []


class Evidence(BaseModel):
    """What one engine run established and everything needed to judge or repeat it."""

    verdict: Verdict
    reason: str
    checks: list[Check] = []
    assumptions: list[Assumption] = []
    limitations: list[str] = []
    counterexample: Counterexample | None = None
    coverage: Coverage | None = None
    tools: dict[str, str] = {}
    image: str = ""
    command: str = ""
    inputs: dict[str, str] = {}
    artifacts: dict[str, str] = {}
    log: str = ""
    seconds: float = 0


class Attempt(BaseModel):
    engine: str
    specification: str
    evidence: Evidence
    diagnosis: str = ""


class Target(BaseModel):
    path: str
    symbol: str


class Basis(BaseModel):
    """Where the intended behaviour comes from.

    `source` names the document or file that contains `quote` verbatim. It is empty when the intent
    was inferred, which a reader must confirm.
    """

    quote: str = ""
    source: str = ""


class Fix(BaseModel):
    """A proposed change under which the violated specification passes unchanged."""

    explanation: str
    patch: str
    evidence: Evidence


class Property(BaseModel):
    """A statement about the code.

    A property was `requested` by the user, `added` by the agent, `existing` in the sources or
    `narrowed` from a parent property the engine could not decide.
    """

    id: str = Field(default_factory=lambda: uuid4().hex[:8])
    title: str
    statement: str
    concern: Concern
    engine: str
    target: Target
    origin: Literal["requested", "added", "existing", "narrowed"]
    basis: Basis = Basis()
    priority: Priority = Priority.MEDIUM
    priority_reason: str = ""
    parent: str | None = None
    status: Literal["pending", "running", "done"] = "pending"
    attempts: list[Attempt] = []
    fix: Fix | None = None

    @property
    def decisive(self) -> Attempt | None:
        """The last attempt that says the most. An error says less than an undecided result."""
        conclusive = [a for a in self.attempts if a.evidence.verdict in CONCLUSIVE]
        completed = [a for a in self.attempts if a.evidence.verdict is not Verdict.ERROR]
        ranked = conclusive or completed or self.attempts
        return ranked[-1] if ranked else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Verdict | None:
        return self.decisive.evidence.verdict if self.decisive else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def added_restrictions(self) -> list[Assumption]:
        """What a pass assumes that an earlier, violated specification did not."""
        if self.decisive is None or self.verdict not in PASSES:
            return []
        violated = [
            {assumption.condition for assumption in attempt.evidence.assumptions}
            for attempt in self.attempts[: self.attempts.index(self.decisive)]
            if attempt.evidence.verdict is Verdict.COUNTEREXAMPLE
        ]
        if not violated:
            return []
        return [a for a in self.decisive.evidence.assumptions if a.condition not in violated[-1]]


class Question(BaseModel):
    """An ambiguity in the requirements and the assumption the run made in the meantime."""

    question: str
    assumption: str
    answer: str = ""


class Exclusion(BaseModel):
    """Something the run deliberately did not verify."""

    subject: str
    reason: str


class Event(BaseModel):
    sequence: int
    at: datetime
    message: str
    property_id: str | None = None


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _now() -> datetime:
    return datetime.now(UTC)


class Run(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    project_id: str
    previous_id: str | None = None
    snapshot: str
    objective: str
    model: str = ""
    status: RunStatus = RunStatus.QUEUED
    created_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    documents: dict[str, str] = {}
    understanding: str = ""
    questions: list[Question] = []
    exclusions: list[Exclusion] = []
    properties: list[Property] = []
    error: str = ""


class Project(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    name: str
    origin: str
    created_at: datetime = Field(default_factory=_now)
