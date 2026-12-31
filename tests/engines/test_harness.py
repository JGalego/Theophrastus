"""The audit decides which restrictions reach the report, so it needs no engine to be tested."""

import pytest

from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Target
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.harness import audit

SOURCES = {
    "a.c": """int prepare(int);
int setup(int n) { return prepare(n); }
int f(int n) { return n; }
"""
}


TWO_OBJECTS = {"a.cpp": "void f(int &from, int &to) { to += from; }"}


def restrictions(
    body: str, prefix: str = "", sources: dict[str, str] = SOURCES
) -> list[tuple[str, str]]:
    task = Task(
        sources=sources,
        code=CodeMap(sources),
        target=Target(path=next(iter(sources)), symbol="f"),
        concern=Concern.CORRECTNESS,
        specification=f'{prefix}void harness(void) {{ {body} CHECK(1, "claim"); }}',
        timeout=1,
    )
    return [(assumption.kind, assumption.condition) for assumption in audit(task)]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("INPUT(int, n); f(n);", []),
        ('INPUT(int, n); REQUIRE(n > 0, "why"); f(n);', [("precondition", "n > 0")]),
        ('INPUT(int, n); BOUND(n < 9, "why"); f(n);', [("bound", "n < 9")]),
        ("INPUT(int, n); __CPROVER_assume(n > 0); f(n);", [("bound", "n > 0")]),
        ("f(4);", [("bound", "f receives 4")]),
        ("int n = 4; f(n);", [("bound", "n = 4")]),
        ("INPUT(int, n); n = 4; f(n);", [("bound", "n = 4")]),
        ("INPUT_ARRAY(int, a, 8); f(a[0]);", [("bound", "a[8] has a fixed size")]),
        ("INPUT(int, n); if (n > 0) f(n);", [("bound", "The target only runs when: (n > 0)")]),
        ("INPUT(int, n); INPUT(bool, go); if (go) f(n);", []),
        (
            "INPUT(int, n); INPUT(bool, go); go = 0; if (go) f(n);",
            [("bound", "The target only runs when: (go)")],
        ),
        ("INPUT(int, n); INPUT(int, m); for (int i = 0; i < m; i++) f(i);", []),
        (
            "INPUT(int, n); for (int i = 0; i < 3; i++) f(n);",
            [("bound", "The target runs once per iteration of a harness loop: i < 3")],
        ),
        (
            "INPUT(int, n); if (n > 3) return; f(n);",
            [("bound", "The harness may return before it reaches the target")],
        ),
        (
            "INPUT(int, n); n = setup(n); f(n);",
            [("precondition", "The target runs in a state prepared by setup")],
        ),
    ],
)
def test_reports_every_restriction(body: str, expected: list[tuple[str, str]]) -> None:
    assert restrictions(body) == expected


def test_reports_objects_that_the_harness_keeps_apart() -> None:
    apart = [("precondition", "from and to are different objects")]
    assert restrictions("INPUT(int, a); INPUT(int, b); f(a, b);", sources=TWO_OBJECTS) == apart
    assert restrictions("INPUT(int, a); f(a, a);", sources=TWO_OBJECTS) == []


def test_reports_code_the_harness_supplies() -> None:
    stub = "int prepare(int n) { return n; }\n"
    expected = [("stub", "prepare behaves as the harness defines it")]
    assert restrictions("INPUT(int, n); f(n);", stub) == expected


@pytest.mark.parametrize(
    ("body", "prefix", "complaint"),
    [
        ("INPUT(int, n);", "", "never uses `f`"),
        ("INPUT(int, n); f(n);", "int f(int n) { return 0; }\n", "Do not redefine project code"),
    ],
)
def test_rejects_harnesses_that_avoid_the_target(body: str, prefix: str, complaint: str) -> None:
    with pytest.raises(SpecificationError, match=complaint):
        restrictions(body, prefix)
