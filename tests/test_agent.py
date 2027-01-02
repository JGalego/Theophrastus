"""Drives the agent with scripted model answers and a real engine."""

from collections import defaultdict

import httpx
import pytest
from pydantic import BaseModel

from tests.conftest import example
from theophrastus.agent import Investigation, Tools
from theophrastus.agent.answers import (
    Diagnosis,
    Explanation,
    FileName,
    Narrowing,
    Plan,
    Review,
)
from theophrastus.analysis import CodeMap
from theophrastus.domain import Run, Verdict
from theophrastus.engines import create_engines
from theophrastus.models import Heard, Model, UnfinishedError
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings
from theophrastus.sources import SourceTree

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

SETTINGS = Settings(attempts=3, engine_timeout=60)
FAITHFUL = Review(problem="", faithful=True)
AVERAGE = """void harness(void) {
    INPUT(int, first);
    INPUT(int, second);
    int mean = average(first, second);
    CHECK((first <= mean && mean <= second) || (second <= mean && mean <= first), "in between");
}"""
SMALL_READINGS = AVERAGE.replace(
    "int mean",
    'BOUND(0 <= first && first < 9 && 0 <= second && second < 9, "small");\n    int mean',
)
PUSH = """void harness(void) {
    INPUT(ring_buffer, ring);
    INPUT(uint8_t, value);
    ring_push(&ring, value);
    CHECK(ring.count <= RING_CAPACITY, "count never exceeds the capacity");
}"""
INVARIANT = 'REQUIRE(ring.count <= RING_CAPACITY && ring.head < RING_CAPACITY, "documented");'


class ScriptedModel(Model):
    """Answers each kind of question from a list, in order."""

    def __init__(self, code: list[str | None], *answers: BaseModel) -> None:
        super().__init__(SETTINGS, httpx.AsyncClient())
        self.prompts: list[str] = []
        self._code = code
        self._answers: dict[type, list[BaseModel]] = defaultdict(list)
        for answer in answers:
            self._answers[type(answer)].append(answer)

    async def _available(self) -> set[str]:
        return {self.name}

    async def _chat(
        self, messages: list[dict[str, str]], schema: dict[str, object] | None, heard: Heard
    ) -> None:
        self.prompts.append(messages[-1]["content"])
        if schema is None:
            code = self._code.pop(0)
            if code is None:
                raise UnfinishedError
            heard.add("", f"Here it is.\n\n```c\n{code}\n```\n")
            return
        form = next(form for form in self._answers if form.__name__ == schema["title"])
        heard.add("", self._answers[form].pop(0).model_dump_json())


def plan(unit: str, **changes: object) -> Plan:
    proposal = {
        "title": "Result is right",
        "statement": "The function returns what its comment promises.",
        "unit": unit,
        "concern": "correctness",
        "engine": "cbmc",
        "priority": "high",
        "priority_reason": "Callers rely on it.",
        "requested": True,
        "quote": "",
        **changes,
    }
    return Plan.model_validate(
        {
            "understanding": "A small program.",
            "properties": [proposal],
            "questions": [{"question": "May it round?", "assumption": "Yes, towards zero."}],
            "exclusions": [],
        }
    )


async def investigate(
    model: Model, *paths: str, objective: str = "Is it correct?", **sources: str
) -> tuple[Run, Investigation]:
    engines = create_engines(Sandbox(SETTINGS))
    tree = SourceTree({path.rsplit("/", 1)[-1]: example(path) for path in paths} | sources)
    run = Run(project_id="p", snapshot=tree.digest, objective=objective)
    tools = Tools(model=model, engines=engines, settings=SETTINGS)
    investigation = Investigation(run, tree, None, tools, lambda *_: None)
    await investigation.conduct()
    return run, investigation


async def test_finds_a_defect_and_verifies_its_correction() -> None:
    overflowing = (
        "int average(int first, int second) {\n    return first + (second - first) / 2;\n}"
    )
    safe = "int average(int first, int second) { return (int)(((long)first + second) / 2); }"
    model = ScriptedModel(
        [AVERAGE, overflowing, safe],
        plan("moving_average.c:average"),
        Diagnosis(explanation="The sum overflows.", cause="defect_in_code", advice=""),
        Explanation(explanation="Adds in a wider type."),
    )
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert item.verdict is Verdict.COUNTEREXAMPLE
    assert item.fix is not None
    assert item.fix.evidence.verdict is Verdict.PROVEN
    assert "+int average(int first, int second) { return (int)(((long)first" in item.fix.patch
    assert run.questions[0].assumption == "Yes, towards zero."


async def test_refines_a_specification_with_a_documented_precondition() -> None:
    model = ScriptedModel(
        [PUSH, PUSH.replace("ring_push(&ring", f"{INVARIANT}\n    ring_push(&ring")],
        plan("ring_buffer.c:ring_push"),
        Diagnosis(
            explanation="The ring was never initialised.",
            cause="impossible_input",
            advice="Require the invariant.",
        ),
        FAITHFUL,
    )
    run, _ = await investigate(model, "c/ring_buffer.c", "c/ring_buffer.h")
    [item] = run.properties
    assert [a.evidence.verdict for a in item.attempts] == [Verdict.COUNTEREXAMPLE, Verdict.PROVEN]
    assert "Require the invariant." in model.prompts[3]


async def test_asks_for_less_after_an_endless_specification() -> None:
    model = ScriptedModel([None, SMALL_READINGS], plan("moving_average.c:average"), FAITHFUL)
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert [a.evidence.verdict for a in item.attempts] == [Verdict.ERROR, Verdict.BOUNDED_PASS]
    assert "Write a shorter specification." in model.prompts[2]


async def test_does_not_split_a_property_for_lack_of_a_specification() -> None:
    empty = 'void harness(void) { CHECK(1, "nothing"); }'
    model = ScriptedModel([empty, empty, empty], plan("moving_average.c:average"))
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert item.verdict is Verdict.ERROR


async def test_ignores_a_correction_that_changes_nothing() -> None:
    [unit] = CodeMap({"a.c": example("c/moving_average.c")}).units
    model = ScriptedModel(
        [AVERAGE, unit.text],
        plan("moving_average.c:average"),
        Diagnosis(explanation="The sum overflows.", cause="defect_in_code", advice=""),
    )
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert item.verdict is Verdict.COUNTEREXAMPLE
    assert item.fix is None
    assert "No correction passed" in item.attempts[0].evidence.limitations[-1]


async def test_starts_the_specification_of_a_function() -> None:
    model = ScriptedModel([SMALL_READINGS], plan("moving_average.c:average"), FAITHFUL)
    await investigate(model, "c/moving_average.c")
    assert "int result = average(first, second);" in model.prompts[1]


async def test_never_upgrades_an_undecided_property() -> None:
    vacuous = AVERAGE.replace("int mean", 'REQUIRE(first != first, "never");\n    int mean')
    narrow = Narrowing.model_validate(
        {"properties": [{"title": "Small readings", "statement": "It holds for small readings."}]}
    )
    model = ScriptedModel(
        [vacuous, vacuous, vacuous, SMALL_READINGS],
        plan("moving_average.c:average"),
        narrow,
        FAITHFUL,
    )
    run, _ = await investigate(model, "c/moving_average.c")
    parent, part = run.properties
    assert parent.verdict is Verdict.INCONCLUSIVE
    assert [attempt.engine for attempt in parent.attempts] == ["cbmc", "esbmc"]
    assert part.verdict is Verdict.BOUNDED_PASS
    assert (part.origin, part.parent) == ("narrowed", parent.id)


@pytest.mark.parametrize(
    ("quote", "source"),
    [("The result lies between them", "moving_average.c"), ("Always rounds up", "")],
)
async def test_only_accepts_quotes_that_exist(quote: str, source: str) -> None:
    model = ScriptedModel([SMALL_READINGS], plan("moving_average.c:average", quote=quote), FAITHFUL)
    run, _ = await investigate(model, "c/moving_average.c")
    assert run.properties[0].basis.source == source


async def test_checks_existing_specifications_without_a_model() -> None:
    proof = 'void proof(void) { int a; __CPROVER_assume(a > 0); __CPROVER_assert(a, "set"); }'
    run, _ = await investigate(ScriptedModel([]), **{"proof.c": proof})
    [item] = run.properties
    assert (item.origin, item.verdict) == ("existing", Verdict.BOUNDED_PASS)


async def test_writes_code_from_a_description_before_verifying_it() -> None:
    model = ScriptedModel(
        [example("c/moving_average.c").replace("(first + second) / 2", "first"), AVERAGE],
        FileName(path="average.c"),
        plan("average.c:average"),
        FAITHFUL,
    )
    run, investigation = await investigate(model, objective="Average two readings.")
    assert "average.c" in investigation.sources
    assert run.properties[0].verdict is Verdict.PROVEN
    assert (run.exclusions[0].subject, "model wrote" in run.exclusions[0].reason) == (
        "average.c",
        True,
    )


async def test_invents_no_code_for_files_it_cannot_read() -> None:
    run, investigation = await investigate(ScriptedModel([]), **{"main.go": "package main"})
    assert run.properties == []
    assert "supported language" in run.exclusions[0].reason
    assert list(investigation.sources) == ["main.go"]


async def test_an_empty_answer_is_no_specification() -> None:
    model = ScriptedModel(["", SMALL_READINGS], plan("moving_average.c:average"), FAITHFUL)
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert [a.evidence.verdict for a in item.attempts] == [Verdict.ERROR, Verdict.BOUNDED_PASS]
    assert "Write one." in model.prompts[2]


async def test_a_review_without_consent_weakens_a_pass() -> None:
    model = ScriptedModel(
        [SMALL_READINGS, SMALL_READINGS],
        plan("moving_average.c:average"),
        Review(problem="", faithful=False),
    )
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert item.verdict is Verdict.BOUNDED_PASS
    assert "It does not express the statement." in item.attempts[0].evidence.limitations[-1]


async def test_verifies_a_correction_with_the_engine_that_found_the_defect() -> None:
    vacuous = AVERAGE.replace("int mean", 'REQUIRE(first != first, "never");\n    int mean')
    safe = "int average(int first, int second) { return (int)(((long)first + second) / 2); }"
    model = ScriptedModel(
        [AVERAGE, vacuous, vacuous, safe],
        plan("moving_average.c:average"),
        Diagnosis(explanation="Large.", cause="impossible_input", advice="Exclude them."),
        Explanation(explanation="Adds in a wider type."),
    )
    run, _ = await investigate(model, "c/moving_average.c")
    [item] = run.properties
    assert [attempt.engine for attempt in item.attempts] == ["cbmc", "cbmc", "esbmc"]
    assert item.verdict is Verdict.COUNTEREXAMPLE
    assert item.fix is not None
    assert "cbmc" in item.fix.evidence.image
