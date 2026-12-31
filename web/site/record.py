"""Records what Kani says about the Rust example, because Kani cannot run in the playground.

Run it with `uv run python web/site/record.py` after a change to the example or to Kani.
"""

import asyncio
import json
from pathlib import Path

from theophrastus.analysis import CodeMap
from theophrastus.domain import Concern, Target
from theophrastus.engines import create_engines
from theophrastus.engines.base import Task
from theophrastus.sandbox import Sandbox
from theophrastus.settings import Settings

EXAMPLES = Path(__file__).parent / "src/playground/examples"
RECORDING = EXAMPLES / "order_book.json"
SOURCE = Path(__file__).parents[2] / "examples/rust/order_book.rs"
CORRECTION = (
    "u64::from(shares) * u64::from(price) / 100",
    "(u64::from(shares) * u64::from(price)).div_ceil(100)",
)


async def record() -> dict[str, object]:
    source = SOURCE.read_text(encoding="utf-8")
    return {
        "correction": CORRECTION,
        "violated": await _evidence(source),
        "proven": await _evidence(source.replace(*CORRECTION)),
    }


async def _evidence(source: str) -> dict[str, object]:
    sources = {SOURCE.name: source}
    task = Task(
        sources=sources,
        code=CodeMap(sources),
        target=Target(path=SOURCE.name, symbol="cost"),
        concern=Concern.CORRECTNESS,
        specification=(EXAMPLES / "order_book.spec.rs").read_text(encoding="utf-8").strip(),
        timeout=90,
    )
    evidence = await create_engines(Sandbox(Settings()))["kani"].verify(task)
    return evidence.model_dump(mode="json")


if __name__ == "__main__":
    recording = json.dumps(asyncio.run(record()), indent=2, ensure_ascii=False)
    RECORDING.write_text(f"{recording}\n", encoding="utf-8")
