"""ECU test framework. Start with `Bench` for scripts, or with the command `ecu-smoke`."""

from ecu_smoke.bench import Bench
from ecu_smoke.errors import BenchError, CheckFailed, NotSetUp, SmokeError, SpecError

__all__ = ["Bench", "BenchError", "CheckFailed", "NotSetUp", "SmokeError", "SpecError"]
__version__ = "0.1.0"
