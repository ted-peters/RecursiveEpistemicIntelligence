"""Public examples exercising Adaptive chat without loading a model."""
import unittest

from rei0.local_ai import StandaloneREI


class NoModel:
    name = "offline"

    def __init__(self):
        self.attempts = []

    def complete_structured(self, *args, **kwargs):
        raise AssertionError("Expected the local calculation to handle this prompt")

    complete = complete_structured


class AdaptiveReleaseTests(unittest.TestCase):
    def check_result(self, prompt, answer, bounds):
        reply = StandaloneREI(NoModel).answer(
            [{"role": "user", "content": prompt + " Answer only YES, NO or UNKNOWN."}],
            mode="adaptive",
        )
        self.assertEqual(reply["answer"], answer)
        self.assertEqual(reply["audit"]["model_calls"], 0)
        group = reply["audit"]["evidence_reading"]["group"]
        self.assertEqual((group["target"]["minimum"], group["target"]["maximum"]), bounds)

    def test_volunteers(self):
        for count, answer, bounds in (("six", "YES", (1, 3)), ("five", "UNKNOWN", (0, 3)),
                                      ("zero", "NO", (0, 0))):
            with self.subTest(count=count):
                self.check_result(
                    "Exactly eight volunteers packed boxes together at the food bank, "
                    "with exactly three working at the front table. "
                    f"Of the eight, {count} knew that the truck was due at noon. "
                    "Did any of the three people at the front table know that the truck was due at noon?",
                    answer, bounds,
                )

    def test_replacement_staff(self):
        for limit, answer in ((4, "YES"), (3, "UNKNOWN")):
            with self.subTest(limit=limit):
                self.check_result(
                    "There were 9 ushers on the payroll at Maple Theatre. At noon on Monday, "
                    "exactly 7 of the 9 original ushers knew that the park was closed. "
                    "Maple Theatre later replaced its entire staff of 9 ushers with 9 new ushers. "
                    "At noon on Monday, exactly 5 of the 9 current ushers did not know that the park was closed. "
                    f"Among the current ushers, did at most {limit} swimmers know at noon on Monday that the park was closed?",
                    answer, (0, 4),
                )
