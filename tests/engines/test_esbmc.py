import pytest

from tests.conftest import Verify, example
from theophrastus.domain import Concern, Verdict

pytestmark = [pytest.mark.engine, pytest.mark.anyio]

PUSH = ("bounded_stack.cpp", "BoundedStack::push")
FIXED = {
    "bounded_stack.cpp": example("cpp/bounded_stack.cpp").replace(
        "size_ > kCapacity", "size_ >= kCapacity"
    )
}
EVERY_HISTORY = """void harness() {
    BoundedStack stack;
    INPUT(unsigned, operations);
    for (unsigned i = 0; i < operations; i++) {
        INPUT(bool, add);
        INPUT(int, value);
        if (add) stack.push(value); else stack.pop(value);
        CHECK(stack.size() <= BoundedStack::kCapacity, "size never exceeds the capacity");
    }
}"""
FIVE_PUSHES = """void harness() {
    BoundedStack stack;
    INPUT(unsigned, pushes);
    INPUT_ARRAY(int, values, 5);
    BOUND(pushes <= 5, "number of pushes");
    for (unsigned i = 0; i < pushes; i++) stack.push(values[i]);
    CHECK(stack.size() <= BoundedStack::kCapacity, "size never exceeds the capacity");
}"""
TRANSFER = """void harness() {
    INPUT(uint32_t, first);
    INPUT(uint32_t, second);
    INPUT(uint32_t, amount);
    INPUT(bool, same);
    REQUIRE(first <= 1000000 && second <= 1000000, "the bank limits every account");
    Account accounts[] = {{first}, {second}};
    transfer(accounts[0], accounts[same ? 0 : 1], amount);
    CHECK(accounts[0].balance + accounts[1].balance == first + second, "no money appears");
}"""
TWO_THREADS = """#include <pthread.h>
static void *worker(void *) { deposit(1); return nullptr; }
void harness() {
    pthread_t first, second;
    pthread_create(&first, nullptr, worker, nullptr);
    pthread_create(&second, nullptr, worker, nullptr);
    pthread_join(first, nullptr);
    pthread_join(second, nullptr);
    CHECK(balance == 2, "no deposit is lost");
}"""
ACCOUNT = {"account.cpp": "int balance = 0;\nvoid deposit(int amount) { balance += amount; }\n"}


async def test_proves_an_unbounded_loop_by_induction(verify: Verify) -> None:
    evidence = await verify("esbmc", PUSH, EVERY_HISTORY, replace=FIXED)
    assert evidence.verdict is Verdict.PROVEN


async def test_proves_histories_longer_than_the_first_bound(verify: Verify) -> None:
    limit = 'INPUT(unsigned, operations);\n    REQUIRE(operations >= 20, "long histories");'
    long = EVERY_HISTORY.replace("INPUT(unsigned, operations);", limit)
    evidence = await verify("esbmc", PUSH, long, replace=FIXED)
    assert evidence.verdict is Verdict.PROVEN


async def test_replays_an_out_of_bounds_write(verify: Verify) -> None:
    evidence = await verify("esbmc", PUSH, FIVE_PUSHES)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    assert "out of bounds" in evidence.artifacts["reproducer.log"]


async def test_shows_structures_in_a_counterexample(verify: Verify) -> None:
    evidence = await verify("esbmc", ("transfer.cpp", "transfer"), TRANSFER)
    assert evidence.verdict is Verdict.COUNTEREXAMPLE, evidence.log
    assert evidence.counterexample is not None
    assert evidence.counterexample.replayed
    assert evidence.counterexample.steps


async def test_reports_a_limited_history_as_bounded(verify: Verify) -> None:
    evidence = await verify("esbmc", PUSH, FIVE_PUSHES, replace=FIXED)
    assert evidence.verdict is Verdict.BOUNDED_PASS


async def test_withdraws_a_vacuous_pass(verify: Verify) -> None:
    contradiction = FIVE_PUSHES.replace("pushes <= 5", "pushes < 0")
    evidence = await verify("esbmc", PUSH, contradiction, replace=FIXED)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason


async def test_notices_checks_that_the_engine_drops(verify: Verify) -> None:
    contradiction = """void harness() {
    BoundedStack stack;
    CHECK(stack.size() == 0, "starts empty");
    const unsigned pushes = 6;
    BOUND(pushes <= 5, "number of pushes");
    for (unsigned i = 0; i < pushes; i++) stack.push(0);
    CHECK(stack.size() == 6, "holds every value");
}"""
    evidence = await verify("esbmc", PUSH, contradiction, replace=FIXED)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert "vacuous" in evidence.reason


@pytest.mark.parametrize(
    ("claims", "verdict"),
    [
        ('CHECK(1, "a"); if (stack.size() == 9) CHECK(1, "b");', Verdict.INCONCLUSIVE),
        ('CHECK(1, "a"); if (stack.size() == 1) CHECK(1, "b");', Verdict.BOUNDED_PASS),
        ('CHECK(endless() == 0, "a");', Verdict.INCONCLUSIVE),
    ],
)
async def test_tells_apart_the_claims_on_a_line(
    verify: Verify, claims: str, verdict: Verdict
) -> None:
    specification = f"""int endless() {{ for (;;) {{}} }}
void harness() {{ BoundedStack stack; stack.push(0); {claims} }}"""
    evidence = await verify("esbmc", PUSH, specification, replace=FIXED)
    assert evidence.verdict is verdict


async def test_finds_a_lost_update_between_threads(verify: Verify) -> None:
    target = ("account.cpp", "deposit")
    evidence = await verify(
        "esbmc", target, TWO_THREADS, concern=Concern.CONCURRENCY, replace=ACCOUNT
    )
    assert evidence.verdict is Verdict.COUNTEREXAMPLE
