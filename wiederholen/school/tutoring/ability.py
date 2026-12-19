import math
from collections import Counter
from collections.abc import Iterable
from typing import Final

# How fast the chance of a right answer falls with the difficulty, per level
DISCRIMINATION: Final = 1.5
# The share of right answers that guessing alone gives
GUESSING: Final = 0.2
PRIOR_SD: Final = 1.0
_GRID_STEP: Final = 0.01


def estimate_ability(
    results: Iterable[tuple[float, bool]], lowest: float, highest: float
) -> float:
    """The most likely ability for results of (difficulty, is_correct).

    The ability is on the difficulty scale and stays between lowest and highest.
    """
    counts = Counter(results)
    prior_mean = (lowest + highest) / 2
    steps = round((highest - lowest) / _GRID_STEP)
    best_ability, best_log_posterior = lowest, -math.inf
    for step in range(steps + 1):
        ability = lowest + step * _GRID_STEP
        log_posterior = -(((ability - prior_mean) / PRIOR_SD) ** 2) / 2
        for (difficulty, is_correct), count in counts.items():
            chance = GUESSING + (1 - GUESSING) / (
                1 + math.exp(-DISCRIMINATION * (ability - difficulty))
            )
            log_posterior += count * math.log(chance if is_correct else 1 - chance)
        if log_posterior > best_log_posterior:
            best_ability, best_log_posterior = ability, log_posterior
    return best_ability
