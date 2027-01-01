"""The forms in which a model answers."""

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, WithJsonSchema, create_model
from pydantic.fields import FieldInfo

from theophrastus.domain import Concern, Priority

type Text = Annotated[str, WithJsonSchema({"type": "string", "maxLength": 500})]
"""A few sentences. The limit stops a small model that repeats itself, but never rejects a text."""


class Selection(BaseModel):
    """The units worth reading in full."""

    units: list[str] = Field(description="Identifiers from the list, most important first")


class Choice(BaseModel):
    unit: str = Field(description="Identifier of the function or module")

    @classmethod
    def among(cls, units: list[str]) -> type[Self]:
        return create_model("Choice", __base__=cls, unit=_one_of(units, cls.model_fields["unit"]))


def _one_of(names: list[str], field: FieldInfo) -> Any:  # noqa: ANN401
    """Limits a field to known names. A server that ignores it can still answer otherwise."""
    return Annotated[
        str, Field(description=field.description, json_schema_extra={"enum": [*names]})
    ]


class PlannedProperty(BaseModel):
    title: Text = Field(description="At most eight words")
    statement: Text = Field(description="One precise sentence that is either true or false")
    unit: str = Field(description="Identifier of the one function or module it is about")
    concern: Concern
    engine: str = Field(description="Name of the most suitable engine")
    priority: Priority
    priority_reason: Text = Field(description="One sentence on what a violation would cost")
    requested: bool = Field(description="True only if the objective asks for this property")
    quote: Text = Field(description="Exact words that state the intent, or empty if inferred")


class PlannedQuestion(BaseModel):
    question: Text
    assumption: Text = Field(description="What will be assumed until the question is answered")


class PlannedExclusion(BaseModel):
    subject: Text
    reason: Text


class Plan(BaseModel):
    understanding: Text = Field(description="Two or three sentences on what the code does")
    properties: list[PlannedProperty]
    questions: list[PlannedQuestion]
    exclusions: list[PlannedExclusion]

    @classmethod
    def limited(cls, properties: int, units: list[str], engines: list[str]) -> type[Self]:
        """Asks for a few properties of known units, but still accepts an answer that differs."""
        fields = PlannedProperty.model_fields
        planned = create_model(
            "PlannedProperty",
            __base__=PlannedProperty,
            unit=_one_of(units, fields["unit"]),
            engine=_one_of(engines, fields["engine"]),
        )
        limit = Field(json_schema_extra={"maxItems": properties})
        return create_model("Plan", __base__=cls, properties=(list[planned], limit))  # type: ignore[valid-type]


class Review(BaseModel):
    problem: Text = Field(description="What the specification fails to check, or empty")
    faithful: bool = Field(description="True if the checks express the statement")


class Diagnosis(BaseModel):
    explanation: Text = Field(description="Two or three sentences that refer to the values")
    cause: Literal["defect_in_code", "impossible_input", "wrong_specification"]
    advice: Text = Field(description="What to change in the specification, or empty for a defect")


class NarrowerProperty(BaseModel):
    title: Text = Field(description="At most eight words")
    statement: Text = Field(description="One precise sentence that is easier to verify")


class Narrowing(BaseModel):
    properties: list[NarrowerProperty] = Field(json_schema_extra={"maxItems": 3})


class Explanation(BaseModel):
    explanation: Text = Field(description="One or two sentences on what the change does")


class FileName(BaseModel):
    path: str = Field(description="File name ending in .c, .cpp, .rs, .v or .lean")
