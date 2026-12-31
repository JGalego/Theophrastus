"""The start of a specification comes from the signature alone."""

import pytest

from theophrastus.analysis import CodeMap
from theophrastus.engines.c_family import outline
from theophrastus.engines.sby.specification import outline as outline_verilog


@pytest.mark.parametrize(
    ("signature", "expected"),
    [
        (
            "size_t heartbeat(const unsigned char *request, size_t received)",
            [
                "INPUT_ARRAY(unsigned char, request, 4);",
                "INPUT(size_t, received);",
                'BOUND(0 <= received && received <= 4, "request has 4 elements");',
                "size_t result = heartbeat(request, received);",
            ],
        ),
        (
            "void push(ring_buffer *ring, uint8_t value)",
            [
                "INPUT(ring_buffer, ring);",
                "ring_buffer old_ring = ring;",
                "INPUT(uint8_t, value);",
                "push(&ring, value);",
            ],
        ),
        (
            "bool same(const void *first, struct point second)",
            [
                "INPUT_ARRAY(unsigned char, first, 4);",
                "INPUT(struct point, second);",
                "bool result = same(first, second);",
            ],
        ),
        ("static const char *name(void)", ["const char * result = name();"]),
    ],
)
def test_declares_inputs_and_calls_the_target(signature: str, expected: list[str]) -> None:
    [unit] = CodeMap({"a.c": f"{signature} {{}}"}).units
    lines = [line.strip() for line in outline(unit).splitlines()]
    assert lines == [
        "void harness(void) {",
        *expected,
        'CHECK(/* the property */, "the property in words");',
        "}",
    ]


@pytest.mark.parametrize(
    "source",
    ["void each(void (*act)(int)) {}", "int sum(int values[8]) {}", "int first(char **names) {}"],
)
def test_leaves_unusual_signatures_to_the_author(source: str) -> None:
    [unit] = CodeMap({"a.c": source}).units
    assert not outline(unit)


def test_leaves_methods_to_the_author() -> None:
    [unit] = CodeMap({"a.cpp": "struct Stack { bool push(int value) { return true; } };"}).units
    assert not outline(unit)


@pytest.mark.parametrize(
    ("ports", "body", "expected"),
    [
        (
            "input clk, input rst, output reg a",
            "always @(posedge clk) a <= rst;",
            """reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // starts in reset
    if (started) assert (/* the property */);
end""",
        ),
        (
            "input clock, input first, input reset_n, output reg a",
            "always @(negedge clock) a <= 0;",
            """reg started = 0;
always @(negedge clock) begin
    started <= 1;
    if (!started) assume (!reset_n); // starts in reset
    if (started) assert (/* the property */);
end""",
        ),
        ("input a, output b", "assign b = a;", "always @* assert (/* the property */);"),
    ],
)
def test_starts_a_design_in_reset(ports: str, body: str, expected: str) -> None:
    [unit] = CodeMap({"a.v": f"module a ({ports}); {body} endmodule"}).units
    assert outline_verilog(unit) == expected
