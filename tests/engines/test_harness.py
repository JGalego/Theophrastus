"""The audit decides which restrictions reach the report, so it needs no engine to be tested."""

import pytest

from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Target
from theophrastus.engines.base import SpecificationError, Task
from theophrastus.engines.harness import audit

SOURCES = {
    "a.c": """#include <stddef.h>
typedef struct { int count; int items[4]; } ring;
int prepare(int);
int setup(int n) { return prepare(n); }
int f(int n) { return n; }
int first(const int *values, size_t length) { return length ? values[0] : 0; }
int fill(ring *to, int value) { return to->count + value; }
int sum(int one, int other) { return one + other; }
"""
}
TWO_OBJECTS = {"a.cpp": "void f(int &from, int &to) { to += from; }"}
NAMESPACE = {"a.cpp": "namespace bank { int fee(int amount) { return amount / 10; } }"}
BUCKET = {
    "bucket.rs": """pub struct Bucket { capacity: u32, tokens: u32 }
impl Bucket {
    pub fn available(&self) -> u32 { self.tokens }
    pub fn refill(&mut self) { self.tokens = self.capacity; }
    pub fn take(&mut self, amount: u32) -> bool { amount <= self.tokens }
}
pub fn top(x: u32) -> u32 { x / 2 }
pub fn total(values: &[u8]) -> u8 { values.len() as u8 }
"""
}
ARBITRARY = "let mut bucket = Bucket { capacity: kani::any(), tokens: kani::any() };"


def audited(
    sources: dict[str, str], symbol: str, specification: str, concern: Concern = Concern.SAFETY
) -> list[tuple[str, str]]:
    task = Task(
        sources=sources,
        code=CodeMap(sources),
        target=Target(path=next(iter(sources)), symbol=symbol),
        concern=concern,
        specification=specification,
        timeout=1,
    )
    return [(assumption.kind, assumption.condition) for assumption in audit(task)]


def restrictions(
    body: str, prefix: str = "", sources: dict[str, str] = SOURCES, symbol: str = "f"
) -> list[tuple[str, str]]:
    specification = f'{prefix}void harness(void) {{ {body} CHECK(1, "claim"); }}'
    return audited(sources, symbol, specification, Concern.CORRECTNESS)


def rust(body: str, symbol: str = "top", prefix: str = "") -> list[tuple[str, str]]:
    return audited(BUCKET, symbol, f"{prefix}fn harness() {{ {body} }}")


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
        (
            "INPUT_ARRAY(int, a, 8); f(a[0]);",
            [("bound", "a[8] has a fixed size"), ("bound", "f receives a[0]")],
        ),
        ("INPUT(int, n); if (n > 0) f(n);", [("bound", "The target only runs when: (n > 0)")]),
        ("INPUT(int, n); INPUT(bool, go); if (go) f(n);", []),
        (
            "INPUT(int, n); INPUT(bool, go); go = 0; if (go) f(n);",
            [("bound", "The target only runs when: (go)")],
        ),
        ("INPUT(int, n); if (n) f(n);", [("bound", "The target only runs when: (n)")]),
        (
            'INPUT(int, n); INPUT(bool, go); REQUIRE(go == (n > 0), "why"); if (go) f(n);',
            [("precondition", "go == (n > 0)"), ("bound", "The target only runs when: (go)")],
        ),
        ("INPUT(int, n); INPUT(bool, go); (void)(go && f(n));", []),
        (
            "INPUT(int, n); (void)(n > 0 && f(n));",
            [("bound", "The target only runs when: (n > 0)")],
        ),
        (
            'INPUT(int, n); CHECK(n < 0 || f(n) >= 0, "never negative");',
            [("bound", "The target only runs when: !(n < 0)")],
        ),
        ("INPUT(int, n); INPUT(int, m); for (int i = 0; i < m; i++) f(n);", []),
        (
            "INPUT(int, n); for (int i = 0; i < n; i++) f(n);",
            [("bound", "The target runs once per iteration of a harness loop: i < n")],
        ),
        ("INPUT(int, m); for (int i = 0; i < m; i++) f(i);", [("bound", "f receives i")]),
        (
            "INPUT(int, n); for (int i = 0; i < 3; i++) f(n);",
            [("bound", "The target runs once per iteration of a harness loop: i < 3")],
        ),
        (
            "INPUT(int, n); if (n > 3) return; f(n);",
            [("bound", "The harness may stop before it reaches the target")],
        ),
        (
            "INPUT(int, n); for (int i = 0; i < 3; i++) { if (n > 3) break; } f(n);",
            [("bound", "The harness may stop before it reaches the target")],
        ),
        (
            "INPUT(int, n); n = setup(n); f(n);",
            [
                ("bound", "n = setup(n)"),
                ("precondition", "The target runs in a state prepared by setup"),
            ],
        ),
    ],
)
def test_reports_every_restriction(body: str, expected: list[tuple[str, str]]) -> None:
    assert restrictions(body) == expected


@pytest.mark.parametrize(
    ("body", "prefix", "bound"),
    [
        ("INPUT(int, n); f(n % 3);", "", "f receives n % 3"),
        ("INPUT(int, n); f(n > 2 ? 2 : n);", "", "f receives n > 2 ? 2 : n"),
        ("INPUT(int, n); f((unsigned char)n);", "", "f receives (unsigned char)n"),
        ("INPUT(int, n); int m = n & 1; f(m);", "", "m = n & 1"),
        ("INPUT(int, n); if (n > 2) n = n - n; f(n);", "", "n = n - n"),
        ("INPUT(int, n); n++; f(n);", "", "n++"),
        ("INPUT(int, n); int *p = &n; *p = 3; f(n);", "", "f receives n"),
        ("INPUT(int, n); { int n = 3; f(n); }", "", "n = 3"),
        ("static INPUT(int, n); f(n);", "", "f receives n"),
        ("f(n);", "INPUT(int, n);\n", "f receives n"),
        ("INPUT(int, n); INPUT(int, m); for (int i = 0; i < m; i++) { f(n); n = 0; }", "", "n = 0"),
    ],
)
def test_counts_only_an_untouched_input_as_unrestricted(body: str, prefix: str, bound: str) -> None:
    assert restrictions(body, prefix) == [("bound", bound)]


@pytest.mark.parametrize(
    ("body", "symbol"),
    [
        ("INPUT(int, n); int copy = n; f(n);", "f"),
        ("INPUT(int, n); f(n); n = 0;", "f"),
        ("INPUT(ring, r); INPUT(int, v); int before = r.count; fill(&r, v);", "fill"),
        ("INPUT(ring, r); INPUT(int, v); ring old = r; fill(&r, v);", "fill"),
        ("INPUT(ring, r); INPUT(int, v); INPUT(int, k); r.count = k; fill(&r, v);", "fill"),
    ],
)
def test_lets_a_harness_read_an_input_and_write_another_into_it(body: str, symbol: str) -> None:
    assert restrictions(body, symbol=symbol) == []


@pytest.mark.parametrize(
    ("body", "bound"),
    [
        ("INPUT(ring, r); INPUT(int, v); r.count = 0; fill(&r, v);", "r.count = 0"),
        ("INPUT(ring, r); INPUT(int, v); r.count = v; fill(&r, v);", "fill receives v"),
        (
            "INPUT(ring, r); INPUT(int, v); int *q = r.items; q[0] = 0; fill(&r, v);",
            "fill receives &r",
        ),
        ("INPUT(ring, r); INPUT(int, v); f(r.items[0]); fill(&r, v);", "fill receives &r"),
    ],
)
def test_reports_what_a_harness_writes_into_an_input(body: str, bound: str) -> None:
    assert ("bound", bound) in restrictions(body, symbol="fill")


@pytest.mark.parametrize(
    "buffer",
    ["malloc(n)", "malloc(n * sizeof(int))", "malloc(sizeof(int) * n)", "(int *)malloc(n)"],
)
def test_takes_a_buffer_whose_length_is_an_input_as_unrestricted(buffer: str) -> None:
    body = f"INPUT(size_t, n); INPUT(int, v); int *p = {buffer}; p[0] = v; first(p, n);"
    assert restrictions(body, "#include <stdlib.h>\n", symbol="first") == []


@pytest.mark.parametrize(
    ("body", "bound"),
    [
        ("INPUT(size_t, n); int *p = malloc(16); first(p, n);", "p = malloc(16)"),
        ("INPUT(size_t, n); int *p = malloc(n + 1); first(p, n);", "p = malloc(n + 1)"),
        (
            "INPUT(size_t, n); int *p = calloc(n, sizeof(int)); first(p, n);",
            "p = calloc(n, sizeof(int))",
        ),
        ("INPUT(size_t, n); int *p = malloc(n); p[0] = 0; first(p, n);", "p[0] = 0"),
        ("INPUT(size_t, n); int *p = malloc(n); memset(p, 0, n); first(p, n);", "first receives p"),
        ("INPUT(size_t, n); int *p = malloc(n); first(p + 1, n);", "first receives p + 1"),
        (
            "INPUT(size_t, n); INPUT(int, v); int *p = malloc(n); p[0] = v; p[1] = v; first(p, n);",
            "first receives p",
        ),
    ],
)
def test_reports_any_other_buffer_as_a_bound(body: str, bound: str) -> None:
    assert restrictions(body, "#include <stdlib.h>\n", symbol="first") == [("bound", bound)]


def test_exempts_only_the_size_that_the_target_declares() -> None:
    sources = {"a.c": "int f(int values[64]) { return values[0]; }"}
    fixed = [("bound", "a[4] has a fixed size")]
    assert restrictions("INPUT_ARRAY(int, a, 4); f(a);", sources=sources) == fixed
    assert restrictions("INPUT_ARRAY(int, a, 64); f(a);", sources=sources) == []


def test_reports_objects_that_the_harness_keeps_apart() -> None:
    apart = [("precondition", "from and to are different objects")]
    assert restrictions("INPUT(int, a); INPUT(int, b); f(a, b);", sources=TWO_OBJECTS) == apart
    either = "INPUT(int, a); INPUT(int, b); INPUT(bool, same); if (same) f(a, a); else f(a, b);"
    assert restrictions(either, sources=TWO_OBJECTS) == []


def test_reports_an_input_that_the_target_always_receives_twice() -> None:
    twice = [("bound", "f receives a twice")]
    assert restrictions("INPUT(int, a); f(a, a);", sources=TWO_OBJECTS) == twice
    assert restrictions("INPUT(int, n); sum(n, n);", symbol="sum") == [
        ("bound", "sum receives n twice")
    ]


@pytest.mark.parametrize(
    ("body", "prefix", "expected"),
    [
        ("wrap(0);", "static int wrap(int x) { return f(x); }\n", "f receives x"),
        ("INPUT(int, n); while (n > 2) {} f(n);", "", "The loop at line 1 may not end"),
        ("INPUT(int, n); do {} while (n > 2); f(n);", "", "The loop at line 1 may not end"),
        (
            "INPUT(int, n); for (int i = 0; i < 3; i++) i = 0; f(n);",
            "",
            "The loop at line 1 may not end",
        ),
    ],
)
def test_reports_control_flow_that_keeps_inputs_from_the_target(
    body: str, prefix: str, expected: str
) -> None:
    assert ("bound", expected) in restrictions(body, prefix)


def test_lets_a_harness_count_in_a_loop() -> None:
    body = "INPUT(int, n); int even = 0; for (int i = 0; i < 3; i++) even += i % 2; f(n);"
    assert restrictions(body) == []


def test_reports_a_target_that_only_a_helper_calls() -> None:
    helper = "static void twice(int n) { f(n); f(n); }\n"
    assert ("bound", "The target runs in a helper of the harness") in restrictions(
        "INPUT(int, n); twice(n);", helper
    )


def test_reports_code_the_harness_supplies() -> None:
    stub = "int prepare(int n) { return n; }\n"
    expected = [("stub", "prepare behaves as the harness defines it")]
    assert restrictions("INPUT(int, n); f(n);", stub) == expected


def test_reports_what_the_code_under_test_assumes_itself() -> None:
    sources = {
        "a.c": """int clamp(int n) {
#ifdef __CPROVER__
    __CPROVER_assume(n < 10);
#endif
    return n;
}
int f(int n) { return clamp(n); }
void proof(void) { int n; f(n); }
"""
    }
    assumed = [("bound", "n < 10")]
    assert restrictions("INPUT(int, n); f(n);", sources=sources) == assumed
    assert audited(sources, "proof", "") == assumed


@pytest.mark.parametrize(
    ("body", "prefix", "complaint"),
    [
        ("INPUT(int, n);", "", "never calls `f`"),
        ("INPUT(int, n); f(n);", "int f(int n) { return 0; }\n", "Do not redefine project code"),
        ("INPUT(int, n); f(n);", "void harness(int n) { f(n); }\n", "Define one function"),
        ("INPUT(int, n); f(n);", "#define f(x) (0)\n", "only directive"),
        ("INPUT(int, n); f(n);", "#undef CHECK\n", "only directive"),
        ("INPUT(int, n); A(n < 3); f(n);", "%:define A __CPROVER_assume\n", "only directive"),
        ("INPUT(int, n); f(n);", '#pragma CPROVER check disable "bounds"\n', "only directive"),
        ("INPUT(int, n); f(n);", '#include "mocks/io.c"\n', "only directive"),
        ("INPUT(int, n); if (n > 2) goto end; f(n); end: ;", "", "Do not use `goto`"),
        ("INPUT(int, n); if (n > 2) exit(0); f(n);", "", "Do not use `exit`"),
        ("INPUT(int, n); only(n < 3); f(n);", "void only(int c) { if (!c) abort(); }\n", "`abort`"),
        ("int (*g)(int) = f; g(0);", "", "Call `f` in plain code"),
        (
            "INPUT(int, n); void (*a)(_Bool) = __CPROVER_assume; a(n < 3); f(n);",
            "",
            "Do not rename",
        ),
        ("INPUT(int, n); [[assume(n < 3)]]; f(n);", "", "Do not rename"),
        ('INPUT(int, n); f(n); CHECK(n == n, "a\\nPASSED");', "", "without a backslash"),
        ('INPUT(int, n); f(n); CHECK(n == n, "a" "b");', "", "without a backslash"),
    ],
)
def test_rejects_harnesses_that_could_hide_a_restriction(
    body: str, prefix: str, complaint: str
) -> None:
    with pytest.raises(SpecificationError, match=complaint):
        restrictions(body, prefix)


def test_rejects_a_function_that_takes_the_place_of_the_target() -> None:
    shadow = "static int fee(int amount) { return 0; }\n"
    with pytest.raises(SpecificationError, match="Do not redefine project code: fee"):
        restrictions("INPUT(int, a); fee(a);", shadow, NAMESPACE, "bank::fee")
    assert restrictions("INPUT(int, a); bank::fee(a);", "", NAMESPACE, "bank::fee") == []


@pytest.mark.parametrize(
    ("body", "symbol", "expected"),
    [
        ('let x: u32 = kani::any(); check!(top(x) <= x, "claim");', "top", []),
        ("let x = kani::any::<u32>(); top(x);", "top", []),
        (f"{ARBITRARY} let amount: u32 = kani::any(); bucket.take(amount);", "Bucket::take", []),
        (
            f"{ARBITRARY} let before = bucket.available(); bucket.take(before);",
            "Bucket::take",
            [("bound", "before = bucket.available()")],
        ),
        (
            f"{ARBITRARY} bucket.refill(); let amount: u32 = kani::any(); bucket.take(amount);",
            "Bucket::take",
            [
                ("bound", "take receives bucket"),
                ("precondition", "The target runs in a state prepared by refill"),
            ],
        ),
        (
            "let mut bucket = Bucket { capacity: 9, tokens: kani::any() }; bucket.take(1);",
            "Bucket::take",
            [
                ("bound", "bucket = Bucket { capacity: 9, tokens: kani::any() }"),
                ("bound", "take receives 1"),
            ],
        ),
        ("let x: u32 = kani::any(); ::kani::assume(x < 3); top(x);", "top", [("bound", "x < 3")]),
        ("let x: u8 = kani::any(); top(x as u32);", "top", [("bound", "top receives x as u32")]),
        ("let x: u32 = kani::any(); let x = x % 3; top(x);", "top", [("bound", "x = x % 3")]),
        ("let mut x: u32 = kani::any(); x /= 2; top(x);", "top", [("bound", "x /= 2")]),
        (
            "let values: Vec<u8> = vec![kani::any(); 3]; total(&values);",
            "total",
            [("bound", "values = vec![kani::any(); 3]")],
        ),
        (
            "let values = kani::vec::exact_vec::<u8, 3>(); total(&values);",
            "total",
            [("bound", "values = kani::vec::exact_vec::<u8, 3>()")],
        ),
        (
            "let values: [u8; 3] = kani::any(); total(&values);",
            "total",
            [("bound", "[u8; 3] has a fixed size")],
        ),
        (
            'let x: u32 = kani::any(); check!(x > 4 || top(x) < 3, "claim");',
            "top",
            [("bound", "The target only runs when: !(x > 4)")],
        ),
        (
            "let x: u32 = kani::any(); let go: bool = kani::any(); if go { top(x); }",
            "top",
            [],
        ),
        (
            "let x: u32 = kani::any(); let go: bool = kani::any(); kani::assume(go == (x > 4)); "
            "if go { top(x); }",
            "top",
            [("bound", "go == (x > 4)"), ("bound", "The target only runs when: go")],
        ),
        (
            "let x: u32 = kani::any(); let mut i = 0; while i < 3 { i += 1; } top(x);",
            "top",
            [("bound", "The loop at line 1 may not end")],
        ),
    ],
)
def test_audits_a_harness_in_rust(body: str, symbol: str, expected: list[tuple[str, str]]) -> None:
    assert rust(body, symbol) == expected


@pytest.mark.parametrize(
    ("body", "prefix", "complaint"),
    [
        ("assert!(top(4) == 2);", "", "Call `top` in plain code"),
        ("let top: u32 = kani::any();", "", "Call `top` in plain code"),
        ("let x: u32 = kani::any(); assume(x < 3); top(x);", "use kani::assume;\n", "rename"),
        (
            "let x: u32 = kani::any(); only!(x < 3); top(x);",
            "macro_rules! only { ($c:expr) => { kani::assume($c) }; }\n",
            "Do not use `macro_rules!`",
        ),
        (
            "let x: u32 = kani::any(); if x > 2 { std::process::exit(0); } top(x);",
            "",
            "Do not use `exit`",
        ),
        (
            "let x: u32 = kani::any(); top(x);",
            "mod kani { pub fn any<T: Default>() -> T { T::default() } }\n",
            "Do not use `kani`",
        ),
        ("let x: u32 = kani::any(); top(x);", "fn top(x: u32) -> u32 { 0 }\n", "Do not redefine"),
        ('let x: u32 = kani::any(); check!(top(x) <= x, "a\nb");', "", "on one line"),
    ],
)
def test_rejects_a_rust_harness_that_could_hide_a_restriction(
    body: str, prefix: str, complaint: str
) -> None:
    with pytest.raises(SpecificationError, match=complaint):
        rust(body, prefix=prefix)
