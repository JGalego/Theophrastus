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
    INPUT(Account, first);
    INPUT(Account, second);
    INPUT(uint32_t, amount);
    INPUT(bool, same);
    REQUIRE(first.balance <= 1000000 && second.balance <= 1000000, "the bank limits accounts");
    uint32_t before = first.balance + second.balance;
    if (same) transfer(first, first, amount); else transfer(first, second, amount);
    CHECK(first.balance + second.balance == before, "no money appears");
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


async def test_keeps_a_pass_for_histories_longer_than_the_first_bound(verify: Verify) -> None:
    limit = 'INPUT(unsigned, operations);\n    REQUIRE(operations >= 20, "long histories");'
    long = EVERY_HISTORY.replace("INPUT(unsigned, operations);", limit)
    evidence = await verify("esbmc", PUSH, long, replace=FIXED)
    assert evidence.verdict is Verdict.BOUNDED_PASS
    # The requirement is about the harness and not about a caller, so it limits the verdict.
    assert [a.condition for a in evidence.assumptions if a.kind == "bound"] == [
        "The target runs once per iteration of a harness loop: i < operations"
    ]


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
    assert "first" in evidence.counterexample.steps[0].values


async def test_proves_a_transfer_between_accounts_that_may_be_one(verify: Verify) -> None:
    source = example("cpp/transfer.cpp")
    fixed = source.replace("from.balance = remaining;", "from.balance -= amount;").replace(
        "to.balance = increased;", "to.balance += amount;"
    )
    evidence = await verify(
        "esbmc", ("transfer.cpp", "transfer"), TRANSFER, replace={"transfer.cpp": fixed}
    )
    assert evidence.verdict is Verdict.PROVEN, evidence.reason


async def test_verifies_a_file_in_a_folder_with_a_space_in_its_name(verify: Verify) -> None:
    path = "my folder/bounded_stack.cpp"
    header = "my folder/bounded_stack.hpp"
    sources = {path: FIXED["bounded_stack.cpp"], header: example("cpp/bounded_stack.hpp")}
    evidence = await verify("esbmc", (path, "BoundedStack::push"), EVERY_HISTORY, replace=sources)
    assert evidence.verdict is Verdict.PROVEN, evidence.reason


async def test_notices_a_harness_that_runs_something_else_under_the_name_of_the_target(
    verify: Verify,
) -> None:
    other = "struct Counter { int pushes = 0; bool push(int) { return ++pushes > 0; } };\n"
    specification = """void harness() {
    Counter counter;
    INPUT(int, value);
    CHECK(counter.push(value), "a push is counted");
}"""
    sources = {"bounded_stack.cpp": FIXED["bounded_stack.cpp"] + other}
    evidence = await verify("esbmc", PUSH, specification, replace=sources)
    assert evidence.verdict is Verdict.INCONCLUSIVE
    assert evidence.reason.endswith("reaches BoundedStack::push.")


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
