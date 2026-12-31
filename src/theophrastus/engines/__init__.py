"""The verification engines Theophrastus can use."""

from theophrastus.engines.base import Engine
from theophrastus.engines.cbmc import Cbmc
from theophrastus.engines.esbmc import Esbmc
from theophrastus.engines.kani import Kani
from theophrastus.engines.lean import Lean
from theophrastus.engines.sby import Sby
from theophrastus.engines.verus import Verus
from theophrastus.sandbox import Sandbox

ENGINES: tuple[type[Engine], ...] = (Cbmc, Esbmc, Kani, Verus, Sby, Lean)


def create_engines(sandbox: Sandbox) -> dict[str, Engine]:
    return {engine.name: engine(sandbox) for engine in ENGINES}
