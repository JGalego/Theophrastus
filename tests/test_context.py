"""Checks what the agent shows a model and which quotes it accepts as the user's words."""

import pytest

from tests.test_domain import settled
from tests.test_report import run_of
from theophrastus.agent.context import Context, previous_run
from theophrastus.domain import Verdict

SOURCES = {
    "average.c": "/* Returns the mean of both readings,\n * rounded towards zero. */\n"
    "int average(int first, int second);",
    "README.md": "From the project.",
}


def context(**documents: str) -> Context:
    return Context(8192, SOURCES, documents, "It must never overflow for any readings.")


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("the mean of both readings, rounded towards zero", "average.c"),
        ("Never overflow for any readings", "The objective"),
        ("From the project.", "README.md"),
        ("rounded towards", ""),
        ("Always rounds up.", ""),
    ],
)
def test_takes_a_quote_as_the_intent_only_where_it_occurs(quote: str, source: str) -> None:
    assert context().locate(quote) == source


def test_a_document_of_the_user_replaces_a_project_file_of_the_same_name() -> None:
    references = context(**{"README.md": "From the user."}).references()
    assert "From the user." in references
    assert "From the project." not in references


def test_a_follow_up_hears_only_of_settled_results() -> None:
    unsettled = settled((Verdict.PROVEN, []))
    unsettled.title, unsettled.status = "Unsettled", "pending"
    text = previous_run(run_of(settled((Verdict.BOUNDED_PASS, [])), unsettled))
    assert "- In between: bounded_pass" in text
    assert "Unsettled" not in text
