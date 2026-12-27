"""Learn a deterministic timer's rounding and delay from measured durations."""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass


SETTINGS = range(1, 61)
PROFILE_FORMAT = "rei.timer-observations.v1"


def _check_setting(minutes: int) -> None:
    if type(minutes) is not int or minutes not in SETTINGS:
        raise ValueError("timer setting must be a whole number from 1 to 60 minutes")


@dataclass(frozen=True)
class _Rule:
    step: int
    round_up: bool
    delay: int

    def elapsed(self, minutes: int) -> int:
        adjusted = minutes + self.step - 1 if self.round_up else minutes
        ticks = max(1, adjusted // self.step)
        return ticks * self.step + self.delay


class TimerLearner:
    """Keep the candidate rules that agree with every observation of one timer."""

    def __init__(self):
        self._rules = [
            _Rule(step, round_up, delay)
            for step in range(1, 9)
            for round_up in ((True,) if step == 1 else (True, False))
            for delay in range(3)
        ]
        self._observations: list[tuple[int, int]] = []

    @property
    def candidate_count(self) -> int:
        return len(self._rules)

    @property
    def observations(self) -> tuple[tuple[int, int], ...]:
        return tuple(self._observations)

    def observe(self, minutes: int, elapsed: int) -> None:
        _check_setting(minutes)
        if type(elapsed) is not int or elapsed < 1:
            raise ValueError("measured duration must be a positive whole number")
        self._observations.append((minutes, elapsed))
        self._rules = [rule for rule in self._rules if rule.elapsed(minutes) == elapsed]

    def predict(self, minutes: int) -> int | None:
        """Give an elapsed duration only when all surviving rules agree."""
        _check_setting(minutes)
        possible = {rule.elapsed(minutes) for rule in self._rules}
        return possible.pop() if len(possible) == 1 else None

    def next_probe(self, allowed: Iterable[int]) -> int | None:
        """Minimize the largest group of rules left by any one measurement."""
        if self.candidate_count < 2:
            return None
        best_setting = None
        best_worst_case = self.candidate_count
        for minutes in sorted(set(allowed)):
            _check_setting(minutes)
            groups = Counter(rule.elapsed(minutes) for rule in self._rules)
            worst_case = max(groups.values())
            if worst_case < best_worst_case:
                best_setting, best_worst_case = minutes, worst_case
        return best_setting

    def calibrate(self, measure: Callable[[int], int], allowed: Iterable[int],
                  budget: int) -> None:
        if type(budget) is not int or budget < 0:
            raise ValueError("probe budget must be a nonnegative whole number")
        settings = tuple(allowed)
        for _ in range(budget):
            minutes = self.next_probe(settings)
            if minutes is None:
                break
            self.observe(minutes, measure(minutes))

    def profile(self) -> dict:
        return {"format": PROFILE_FORMAT, "observations": [list(row) for row in self._observations]}

    @classmethod
    def from_profile(cls, data: dict) -> "TimerLearner":
        if not isinstance(data, dict) or data.get("format") != PROFILE_FORMAT:
            raise ValueError("unrecognized timer profile format")
        rows = data.get("observations")
        if not isinstance(rows, list):
            raise ValueError("expected a list of timer observations")
        learner = cls()
        for row in rows:
            if not isinstance(row, list) or len(row) != 2:
                raise ValueError("each observation needs a setting and a measured duration")
            learner.observe(*row)
        return learner
