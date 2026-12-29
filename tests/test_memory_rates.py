"""Validate priced group plans against independent searches over individual moves."""
from decimal import Decimal
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_constraints import Requirement
from rei0.memory_counts import Stock
from rei0.memory_distribution import Distribution
from rei0.memory_rates import Rates, _quantity
from test_memory_distribution import reachable
from test_memory_preferences_safety import PREVIEW, QUESTION, SETUP


class RateTests(unittest.TestCase):
    def test_uniform_rates_match_whole_item_search(self):
        checked = tradeoffs = 0
        prices = ((0, 0), (0, 1), (1, 0), (1, 3), (1, 1), (101, 100), (3, 1))
        for start in ((0, 4, 1), (0, 3, 2, 0), (0, 4, 3, 0), (0, 3, 2, 0, 1)):
            keys = tuple(Stock(f"box {name}", "bolts") for name in "abcde"[:len(start)])
            # Includes relays and round trips, independent of either priority.
            paths = reachable(start)
            ranges = (None, ("exactly", 0), ("at_most", 2),
                      ("at_least", 1), ("at_least", 3), ("at_least", 4))
            for windows in product(ranges, repeat=len(start)):
                rules = tuple((i, Requirement(keys[i].place, *spec))
                              for i, spec in enumerate(windows) if spec)
                feasible = {(n, amount) for n, amount, state in paths
                            if all(rule.accepts(state[i]) for i, rule in rules)}
                if not feasible:
                    continue
                minimum = min(amount for _, amount in feasible)
                tradeoffs += min(feasible)[1] > minimum
                # An empty requirements list is a request to balance evenly.
                constraints = tuple(rule for _, rule in rules) or (Requirement("box a", "at_least", 0),)
                for cap in (None, minimum):
                    options = [(n, q) for n, q in feasible if cap is None or q <= cap]
                    for trip, item in prices:
                        plan = Distribution(keys, constraints, cap, rates=Rates("cents", trip, item)).solve(start)
                        expected = min((trip * n + item * q, n, q) for n, q in options)
                        result = (min(plan.estimate["totals"]), len(plan.selected.moves), plan.amount)
                        self.assertEqual(result, expected, (start, constraints, cap, trip, item))
                        self.assertTrue(all(rule.accepts(plan.selected.after[i]) for i, rule in rules))
                        checked += 1
        self.assertEqual((checked, tradeoffs), (78148, 34))

    def test_decimal_units_are_exact_and_never_rounded(self):
        for unit, scale, target in (("seconds", 1, "seconds"), ("minutes", 60, "seconds"),
                                    ("hours", 3600, "seconds"), ("dollars", 100, "cents"),
                                    ("cents", 1, "cents")):
            for places in range(1, 5):
                for digits in range(10 ** places):
                    text = f"0.{digits:0{places}}"
                    value = Decimal(text) * scale
                    valid = value == int(value) and unit != "cents" and (unit != "dollars" or places <= 2)
                    self.assertEqual(_quantity(text + " " + unit), (target, int(value)) if valid else None,
                                     (text, unit))

    def reader(self, question=QUESTION):
        reader = Memory()
        reader.apply(SETUP, 1)
        reader.apply(question, 3)
        return reader

    def test_multiple_switches_show_the_threshold_and_exact_arithmetic(self):
        reader = self.reader()
        for i, (text, cents, preference) in enumerate((
                ("Which plan is cheaper if each item costs $2 and each trip costs $1.99?", 1397, "items"),
                ("What if each transfer costs $2?", 1400, "transfers"),
                ("What if each transfer costs $2.01?", 1402, "transfers"),
                ("What if each bolt costs $3?", 1803, "items"))):
            answer, audit = reader.apply(text, 5 + 2 * i)
            goal = audit["goal"]
            self.assertEqual(goal["preference"], preference)
            self.assertIn(f"= {cents} cents", audit["calculation"])
            self.assertIn("tie at $14.00." if i == 1 else (
                "tie at $3.00 per transfer" if i == 3 else "tie at $2.00 per transfer"), answer)
        _, audit = reader.apply(PREVIEW, 13)
        self.assertEqual([c["after"] for c in audit["hypothetical"]["changes"]], [1, 3, 0, 4])

    def test_cost_can_be_before_or_after_the_cap(self):
        cap = " if I can move at most 4 bolts"
        prices = " at $2 per transfer and $1 per item"
        for question, suffix in ((QUESTION, cap + prices), (QUESTION, prices + cap),
                                 (QUESTION.replace("red has", "red ends up with"), prices + cap)):
            reader = self.reader()
            _, audit = reader.apply(question[:-1] + suffix + "?", 5)
            self.assertEqual(audit["goal"]["limit"], 4)
            self.assertEqual(audit["goal"]["estimate"]["totals"], [1000, 1000])
            _, blocked = reader.apply(question[:-1] + suffix.replace("4 bolts", "3 bolts") + "?", 7)
            self.assertEqual(blocked["goal"]["status"], "blocked")

    def test_missing_rate_prompt_is_one_turn_and_only_for_the_requested_dimension(self):
        for extra in ("New topic.", "What is my city?", PREVIEW, "The red box now has 3 bolts.",
                      "2 minutes per transfer and 30 seconds per item.", "What if each transfer costs $1?"):
            reader = self.reader()
            answer, _ = reader.apply("Which plan is cheaper?", 5)
            self.assertIn("both rates", answer)
            self.assertIsNone(reader.plan)
            reader.apply(extra, 7)
            self.assertIsNone(reader.plan, extra)
            _, audit = reader.apply("$1 per transfer and $2 per item.", 9)
            self.assertEqual(audit["goal"]["status"], "blocked", extra)
            self.assertIsNone(reader.scenario)

    def test_can_ask_for_rates_then_repeat_cost_or_time_without_retyping(self):
        reader = self.reader()
        for i, (ask, quote, expected) in enumerate((
                ("How much would each plan cost?", "Two dollars per trip and 30 cents per bolt.", [550, 720]),
                ("Which option is faster?", "1.5 minutes per transfer and 3 seconds per item.", [195, 282]))):
            turn = 5 + i * 6
            answer, _ = reader.apply(ask, turn)
            self.assertIn("both rates", answer)
            for t, message in ((turn + 2, quote), (turn + 4, ask)):
                _, audit = reader.apply(message, t)
                self.assertEqual(audit["goal"]["estimate"]["totals"], expected)
                self.assertEqual(audit["goal"]["request_turn"], 3)

    def test_unrelated_topics_and_malformed_numbers_do_not_create_offers(self):
        for text in ("What if a transfer is delayed?", "What if each item is for sale?",
                     "What if a trip is canceled?", "1² per transfer and $1 per item.",
                     "How much would each plan cost if I move to Canada?"):
            reader = self.reader()
            self.assertIsNone(reader.apply(text, 5), text)
            self.assertIsNone(reader.plan)
