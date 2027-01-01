import pytest

from tests.conftest import Verify, example
from theophrastus.domain import Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

PUSH = """void harness(void) {
    INPUT(ring_buffer, ring);
    INPUT(uint8_t, value);
    REQUIRE(ring.count <= RING_CAPACITY && ring.head < RING_CAPACITY, "documented invariant");
    size_t before = ring.count;
    bool accepted = ring_push(&ring, value);
    CHECK(ring.count <= RING_CAPACITY, "count never exceeds the capacity");
    CHECK(accepted == (before < RING_CAPACITY), "push succeeds exactly when there is room");
}"""
AVERAGE = """void harness(void) {
    INPUT(int, first);
    INPUT(int, second);
    int mean = average(first, second);
    CHECK((first <= mean && mean <= second) || (second <= mean && mean <= first), "in between");
}"""
SEARCH = """// unwind: 2
void harness(void) {
    INPUT_ARRAY(int, values, 5);
    INPUT(int, length);
    INPUT(int, key);
    BOUND(0 <= length && length <= 5, "array length");
    int found = binary_search(values, length, key);
    CHECK(found == -1 || values[found] == key, "a result is an index of the key");
}"""

HEARTBEAT = """#include <stdlib.h>
void harness(void) {
    INPUT(size_t, received);
    INPUT(size_t, space);
    INPUT(uint8_t, high);
    INPUT(uint8_t, low);
    REQUIRE(0 < received && received <= 16384, "a record holds at most 16 KB");
    REQUIRE(2 + UINT16_MAX <= space && space <= 100000, "the response has room for any length");
    unsigned char *request = malloc(received);
    unsigned char *response = malloc(space);
    REQUIRE(request != NULL && response != NULL, "there is enough memory");
    request[0] = high;
    if (received > 1) request[1] = low;
    CHECK(heartbeat(request, received, response) <= received, "the response is not longer");
}"""


LIBRARY = """#include <stdlib.h>
#include <string.h>
void harness(void) {
    INPUT(int, year);
    CHECK(!is_leap_year(year) || year % 2 == 0, "leap years are even");
    int *years = calloc(1, sizeof(int));
    REQUIRE(years != NULL, "there is enough memory");
    CHECK(years[0] == 0, "new memory is empty");
    memcpy(years, &year, sizeof(int));
    int *more = realloc(years, 2 * sizeof(int));
    REQUIRE(more != NULL, "there is enough memory");
    more[1] = abs(more[0] / 2);
    CHECK(more[1] >= 0, "the second is positive");
    CHECK(more[0] == year, "the first moved");
    memset(more, 0, sizeof(int));
    CHECK(more[0] == 0, "the first is gone");
    free(more);
}"""


async def test_proves_loop_free_code_for_every_input(verify: Verify) -> None:
    evidence = await verify("cbmc", ("ring_buffer.c", "ring_push"), PUSH)
    assert evidence.verdict is Verdict.PROVEN
    assert [a.kind for a in evidence.assumptions] == ["precondition", "model"]
    assert evidence.coverage is not None
    assert evidence.coverage.reached == evidence.coverage.total > 0
    assert evidence.tools["cbmc"]
    assert "@sha256:" in evidence.image


async def test_replays_a_counterexample_in_compiled_code(verify: Verify) -> None:
    evidence = await verify("cbmc", ("moving_average.c", "average"), AVERAGE)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    assert "signed integer overflow" in evidence.artifacts["reproducer.log"]


async def test_finds_heartbleed(verify: Verify) -> None:
    evidence = await verify("cbmc", ("heartbleed.c", "heartbeat"), HEARTBEAT)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE, evidence.log
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    labels = {step.label.partition(":")[0] for step in evidence.counterexample.steps}
    assert labels == {"specification", "heartbleed.c"}


async def test_does_not_guess_the_type_of_a_function(verify: Verify) -> None:
    specification = HEARTBEAT.replace("#include <stdlib.h>\n", "")
    evidence = await verify("cbmc", ("heartbleed.c", "heartbeat"), specification)
    assert evidence.verdict is Verdict.ERROR
    assert evidence.log.startswith("specification:8: function 'malloc' is not declared")


async def test_knows_the_functions_of_the_standard_library(verify: Verify) -> None:
    evidence = await verify("cbmc", ("leap_year.c", "is_leap_year"), LIBRARY)
    assert evidence.verdict is Verdict.PROVEN, evidence.log


async def test_reports_a_limited_search_as_bounded(verify: Verify) -> None:
    evidence = await verify("cbmc", ("binary_search.c", "binary_search"), SEARCH)
    assert evidence.verdict is Verdict.BOUNDED_PASS
    conditions = [a.condition for a in evidence.assumptions if a.kind == "bound"]
    assert "0 <= length && length <= 5" in conditions
    assert not any("unwound" in condition for condition in conditions)


async def test_reports_a_recursion_that_exceeds_the_limit_as_bounded(verify: Verify) -> None:
    code = "unsigned depth(unsigned n) { return n == 0 ? 0 : 1 + depth(n - 1); }"
    specification = """void harness(void) {
    INPUT(unsigned, n);
    CHECK(depth(n) == n, "counts down to zero");
}"""
    evidence = await verify("cbmc", ("a.c", "depth"), specification, replace={"a.c": code})
    assert evidence.verdict is Verdict.BOUNDED_PASS, evidence.reason
    conditions = [assumption.condition for assumption in evidence.assumptions]
    assert "The recursion at a.c:1 goes at most 256 calls deep" in conditions


async def test_verifies_a_file_in_a_folder_with_a_space_in_its_name(verify: Verify) -> None:
    sources = {
        f"my folder/{name}": example(f"c/{name}") for name in ("ring_buffer.c", "ring_buffer.h")
    }
    evidence = await verify("cbmc", ("my folder/ring_buffer.c", "ring_push"), PUSH, replace=sources)
    assert evidence.verdict is Verdict.PROVEN, evidence.log


async def test_withdraws_a_vacuous_pass(verify: Verify) -> None:
    contradiction = PUSH.replace("ring.head < RING_CAPACITY", "ring.count > RING_CAPACITY")
    evidence = await verify("cbmc", ("ring_buffer.c", "ring_push"), contradiction)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason


@pytest.mark.parametrize(
    ("claims", "verdict"),
    [
        ('CHECK(1, "a"); if (mean > 9) CHECK(mean > 8, "b");', Verdict.BOUNDED_PASS),
        ('CHECK(1, "a"); if (mean > 9 && mean < 9) CHECK(0, "b");', Verdict.INCONCLUSIVE),
        ('CHECK(mean == mean,\n "over two lines");', Verdict.BOUNDED_PASS),
    ],
)
async def test_tells_apart_the_claims_on_a_line(
    verify: Verify, claims: str, verdict: Verdict
) -> None:
    specification = (
        f"void harness(void) {{ INPUT(int, a); int mean = average(a / 2, 0); {claims} }}"
    )
    evidence = await verify("cbmc", ("moving_average.c", "average"), specification)
    assert evidence.verdict is verdict


async def test_says_that_a_loop_limit_can_make_a_pass_vacuous(verify: Verify) -> None:
    code = "int count(void) { int n = 0; while (n < 300) n++; return n; }"
    specification = 'void harness(void) { CHECK(count() == 300, "it counts to 300"); }'
    evidence = await verify("cbmc", ("a.c", "count"), specification, replace={"a.c": code})
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "more iterations than the limit" in evidence.reason


@pytest.mark.parametrize(
    ("size", "verdict"), [(4, Verdict.COUNTEREXAMPLE), (8, Verdict.BOUNDED_PASS)]
)
async def test_blames_the_sources_for_how_they_call_a_stub(
    verify: Verify, size: int, verdict: Verdict
) -> None:
    code = f"""void copy(char *to, const char *from);
int f(char *text) {{ char buffer[{size}]; copy(buffer, text); return *buffer; }}"""
    specification = """void copy(char *to, const char *from) { while ((*to++ = *from++)) {} }
void harness(void) {
    INPUT_ARRAY(char, text, 8);
    BOUND(text[7] == 0, "short text");
    CHECK(f(text) == text[0], "the first character");
}"""
    evidence = await verify("cbmc", ("a.c", "f"), specification, replace={"a.c": code})
    assert evidence.verdict is verdict
    assert any(assumption.kind == "stub" for assumption in evidence.assumptions)


@pytest.mark.parametrize("copy", ["text[4] = 0;", 'strcpy(text, "long");'])
async def test_blames_the_harness_for_its_own_mistakes(verify: Verify, copy: str) -> None:
    specification = f"""#include <string.h>
void harness(void) {{
    INPUT_ARRAY(char, text, 4);
    {copy}
    CHECK(average(0, 0) == 0, "zero");
}}"""
    evidence = await verify("cbmc", ("moving_average.c", "average"), specification)
    assert evidence.verdict is Verdict.ERROR
    assert "The specification itself is faulty" in evidence.reason


async def test_reports_a_faulty_harness_as_an_error(verify: Verify) -> None:
    broken = 'void harness(void) { CHECK(average(missing, 1), "claim"); }'
    evidence = await verify("cbmc", ("moving_average.c", "average"), broken)
    assert evidence.verdict is Verdict.ERROR
    assert "missing" in evidence.log
