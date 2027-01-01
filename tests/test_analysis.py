import pytest

from tests.conftest import example
from theophrastus.analysis import CodeMap
from theophrastus.domain import Language, Target


def code_map(*paths: str) -> CodeMap:
    return CodeMap({path.rsplit("/", 1)[-1]: example(path) for path in paths})


@pytest.mark.parametrize(
    ("path", "language", "names"),
    [
        ("c/ring_buffer.c", Language.C, {"ring_init", "ring_push", "ring_pop"}),
        ("cpp/bounded_stack.hpp", Language.CPP, {"BoundedStack::size"}),
        ("cpp/bounded_stack.cpp", Language.CPP, {"BoundedStack::push", "BoundedStack::pop"}),
        ("verilog/arbiter.v", Language.VERILOG, {"arbiter"}),
        ("lean/Wraparound.lean", Language.LEAN, {"Wraparound.lean"}),
        (
            "rust/token_bucket.rs",
            Language.RUST,
            {f"TokenBucket::{name}" for name in ("new", "refill", "take", "available")},
        ),
    ],
)
def test_finds_every_unit(path: str, language: Language, names: set[str]) -> None:
    units = code_map(path).units
    assert {unit.name for unit in units} == names
    assert {unit.language for unit in units} == {language}


def test_describes_a_unit() -> None:
    unit = code_map("rust/checksum.rs").units[0]
    assert unit.signature == "pub fn checksum(bytes: &[u8]) -> u8"
    assert "Returns the sum" in unit.comment
    assert unit.traits == {"loops", "arithmetic"}


def test_does_not_mistake_a_split_statement_for_a_function() -> None:
    text = """int f(int a) {
    if (a > 1) {
#if TRIM
        a = 0;
    }
#endif
    else if (a > 0) {
        a = 2;
    }
    return a;
}"""
    assert [unit.name for unit in CodeMap({"a.c": text}).units] == ["f"]


def test_resolves_targets_by_short_name_unless_ambiguous() -> None:
    code = CodeMap({"a.c": "void f(void) {}", "b.c": "void f(void) {} void g(void) {}"})
    assert code.find(Target(path="", symbol="g")) is not None
    assert code.find(Target(path="a.c", symbol="f")) is not None
    assert code.find(Target(path="", symbol="f")) is None
    assert code.find(Target(path="", symbol="missing")) is None


def test_resolves_an_overloaded_target_in_its_file() -> None:
    code = CodeMap({"a.cpp": "void f(int) {}\nvoid f(long) {}", "b.cpp": "void f(char) {}"})
    unit = code.find(Target(path="a.cpp", symbol="f"))
    assert unit is not None
    assert unit.line == 1
    assert code.find(Target(path="", symbol="f")) is None


def test_follows_calls_across_files() -> None:
    code = CodeMap({"a.c": "int f(void) { return g(); }", "b.c": "int g(void) { return h(); }"})
    unit = code.find(Target(path="a.c", symbol="f"))
    assert unit is not None
    assert [dependency.name for dependency in code.dependencies(unit)] == ["g"]


@pytest.mark.parametrize(
    ("others", "expected"),
    [
        ({"mocks/io.c": "int read(void) { return 0; }"}, ["src/io.c"]),
        ({"src/parser.c": "int read(void) { return 1; }\n"}, ["src/parser.c"]),
        ({"mocks/io.c": "int read(void) { return 0; }", "src/io.c": ""}, ["mocks/io.c"]),
        (
            {
                "mocks/io.c": "int read(void) { return 0; }",
                "src/io.c": "",
                "lib/io.c": "int read(void) { return 2; }",
            },
            ["lib/io.c", "mocks/io.c"],
        ),
    ],
)
def test_means_the_nearest_of_several_definitions(
    others: dict[str, str], expected: list[str]
) -> None:
    files = {"src/io.c": "int port;\nint read(void) { return port; }"} | others
    files["src/parser.c"] = files.get("src/parser.c", "") + "int parse(void) { return read(); }"
    code = CodeMap(files)
    unit = code.find(Target(path="src/parser.c", symbol="parse"))
    assert unit is not None
    assert sorted(dependency.path for dependency in code.dependencies(unit)) == expected


def test_keeps_methods_of_different_classes_apart() -> None:
    code = CodeMap(
        {
            "a.cpp": "struct A { int size() { return 1; } };\nint f(B &b) { return b.size(); }",
            "b.cpp": "struct B { int size() { return 2; } };",
        }
    )
    unit = code.find(Target(path="a.cpp", symbol="f"))
    assert unit is not None
    assert [dependency.name for dependency in code.dependencies(unit)] == ["A::size", "B::size"]


@pytest.mark.parametrize(
    ("path", "text", "engine"),
    [
        ("a.c", 'void proof(void) { __CPROVER_assert(1, ""); }', "cbmc"),
        ("a.cpp", 'void proof() { __ESBMC_assert(1, ""); }', "esbmc"),
        ("a.rs", "#[kani::proof]\nfn proof() {}", "kani"),
        ("a.rs", "#[verus_spec(ensures true)]\nfn f() {}", "verus"),
        ("a.sv", "module m(input c); always @(posedge c) assert (1); endmodule", "sby"),
        ("a.c", "void plain(void) {}", ""),
    ],
)
def test_recognises_existing_specifications(path: str, text: str, engine: str) -> None:
    assert [unit.engine for unit in CodeMap({path: text}).units] == [engine]
