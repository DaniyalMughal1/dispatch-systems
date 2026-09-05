"""B. Adversarial synthetic days -- deliberately difficult but contract-valid operating days
that combine 3-6 factors. SYNTHETIC. Populated by `days.py`."""

from ..scenario import ScenarioBuilder
from . import days

SCENARIOS: list[ScenarioBuilder] = [*days.SCENARIOS]
