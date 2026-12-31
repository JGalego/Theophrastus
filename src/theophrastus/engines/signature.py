"""Reads the signatures of C and C++ functions."""

import re
from dataclasses import dataclass
from typing import Literal

from tree_sitter import Node

from theophrastus.analysis import Unit, parse, text_of

_NUMBER = re.compile(r"(std::)?(\w+_t|(un)?signed|char|short|int|long)( |$)")
type Form = Literal["value", "pointer", "reference", "other"]

_FORMS: dict[str, Form] = {
    "identifier": "value",
    "pointer_declarator": "pointer",
    "reference_declarator": "reference",
}


@dataclass(frozen=True)
class Parameter:
    kind: str
    name: str
    form: Form
    constant: bool

    @property
    def is_number(self) -> bool:
        return _NUMBER.match(self.kind) is not None


@dataclass(frozen=True)
class Signature:
    returned: str
    parameters: list[Parameter]


def signature_of(unit: Unit) -> Signature:
    [function, *_] = parse(f"{unit.signature};", unit.language).named_children
    returned, header = _type(function), function.child_by_field_name("declarator")
    if header is not None and header.type == "pointer_declarator":
        returned, header = f"const {returned} *", header.child_by_field_name("declarator")
    listed = header.child_by_field_name("parameters") if header is not None else None
    nodes = listed.named_children if listed is not None else []
    return Signature(returned, [_parameter(node) for node in nodes if text_of(node) != "void"])


def _parameter(node: Node) -> Parameter:
    place = node.child_by_field_name("declarator")
    name = text_of(place).lstrip("*& ")
    form = _FORMS.get(place.type if place is not None else "", "other")
    if not name.isidentifier() or text_of(place).startswith("**"):
        form = "other"
    return Parameter(_type(node), name, form, "const" in text_of(node).split())


def _type(declaration: Node) -> str:
    return text_of(declaration.child_by_field_name("type"))
