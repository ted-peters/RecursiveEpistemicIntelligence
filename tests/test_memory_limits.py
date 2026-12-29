"""Independent checks for resource limits on distribution plans."""
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_constraints import Requirement
from rei0.memory_counts import Stock
from rei0.memory_distribution import Distribution
from rei0.memory_limits import Limits
from rei0.memory_rates import Rates
from test_memory_distribution import reachable
from test_memory_preferences_safety import PREVIEW, QUESTION, SETUP
from test_memory_limits_safety import CHECK, DURATIONS, PRICES


class LimitTests(unittest.TestCase):
    def test_both_limits_against_search_over_all_small_moves(self):
        """Find feasible moves and minimal increases without relying on the two endpoints."""
        checked = conflicts = alternatives = 0
        for start in ((0, 4, 1), (0, 3, 2, 0), (0, 4, 3, 0), (0, 3, 2, 0, 1)):
            keys = tuple(Stock(f"box {name}", "bolts") for name in "abcde"[:len(start)])
            paths = reachable(start)
            windows = (None, ("exactly", 0), ("at_most", 2),
                       ("at_least", 1), ("at_least", 3), ("at_least", 4))
            for specs in product(windows, repeat=len(start)):
                rules = tuple((i, Requirement(keys[i].place, *spec))
                              for i, spec in enumerate(specs) if spec)
                possible = {(n, q) for n, q, state in paths if all(r.accepts(state[i]) for i, r in rules)}
                if not possible:
                    continue
                requirements = tuple(rule for _, rule in rules) or (Requirement("box a", "at_least", 0),)
                minimum = min(q for _, q in possible)
                # Each test compares a cost favoring smaller loads with a
                # duration favoring fewer trips. Include ties, zeros and caps.
                cost = Rates("cents", 1, 5)
                time = Rates("seconds", 8, 1)
                best_cost = min(n + 5 * q for n, q in possible)
                best_time = min(8 * n + q for n, q in possible)
                for cap, budget, deadline, objective in (
                        (None, best_cost, best_time, "cost"),
                        (None, max(0, best_cost - 1), max(0, best_time - 1), "time"),
                        (None, best_cost + 12, best_time + 12, "time"),
                        (None, best_cost + 12, best_time + 12, "cost"),
                        (minimum, best_cost, best_time, "transfers"),
                        (minimum, 0, 0, "items")):
                    options = [(n, q) for n, q in possible if cap is None or q <= cap]
                    actual = Distribution(keys, requirements, cap, limits=Limits(
                        cost, time, budget, deadline, objective)).solve(start)
                    overhead = {(n, q): (max(0, n + 5 * q - budget), max(0, 8 * n + q - deadline))
                                for n, q in options}
                    feasible = [p for p in options if overhead[p] == (0, 0)]
                    self.assertEqual(actual.conflict, not feasible)
                    if feasible:
                        def score(route):
                            n, q = route
                            metric = {"transfers": n, "items": q, "time": 8 * n + q, "cost": n + 5 * q}
                            return metric[objective], n, q
                        self.assertEqual((len(actual.selected.moves), actual.amount), min(feasible, key=score))
                        self.assertEqual(actual.report["adjustments"], [])
                    else:
                        conflicts += 1
                        changes = set(overhead.values())
                        minimal = {(b, d) for b, d in changes if not any(
                            x <= b and y <= d and (x, y) != (b, d) for x, y in changes)}
                        repairs = actual.report["adjustments"]
                        self.assertEqual({(r["budget"], r["deadline"]) for r in repairs}, minimal)
                        self.assertEqual(len(repairs), len(minimal))
                        for repair in repairs:
                            route = actual.shortest if repair["preference"] == "transfers" else actual.lightest
                            self.assertEqual(overhead[len(route.moves), route.amount],
                                             (repair["budget"], repair["deadline"]))
                        alternatives += len(minimal) > 1
                    checked += 1
        self.assertEqual(checked, 33492)
        self.assertGreater(conflicts, 0)
        self.assertGreater(alternatives, 0)

    def reader(self, plan=QUESTION):
        reader = Memory()
        reader.apply(SETUP, 1)
        reader.apply(plan, 3)
        return reader

    def test_complete_question_with_long_rates_before_and_after_the_goal(self):
        scope = CHECK.removeprefix("Check ").removesuffix(".")
        for text in (QUESTION[:-1] + " with " + scope + "?",
                     "With " + scope + ", " + QUESTION.lower()):
            reader = Memory()
            reader.apply(SETUP, 1)
            _, result = reader.apply(text, 3)
            self.assertEqual(result["goal"]["status"], "conflict")
            self.assertEqual(result["goal"]["request_turn"], 3)
            self.assertIsNone(reader.scenario)
            self.assertEqual(len(result["goal"]["limits"]["adjustments"]), 2)
        reader = Memory()
        _, result = reader.apply(SETUP + " " + QUESTION[:-1] + " with " + scope + "?", 1)
        self.assertEqual(result["goal"]["request_turn"], 1)
        self.assertEqual(result["goal"]["status"], "conflict")
        self.assertEqual(len(result["save_candidates"]), 4)

    def test_natural_question_and_relative_changes_with_exact_boundaries(self):
        reader = self.reader()
        ask, _ = reader.apply("Can I do it for $11 in 7 minutes?", 5)
        self.assertIn("cost and time rates", ask)
        _, first = reader.apply(PRICES + ", " + DURATIONS, 7)
        self.assertEqual(first["goal"]["status"], "conflict")
        for index, (text, budget, duration, status) in enumerate((
                ("Raise the budget by $1.", 1200, 420, "exact"),
                ("Set the budget at $10.", 1000, 420, "conflict"),
                ("Extend the deadline by 1 minute to 8 minutes.", 1000, 480, "conflict"),
                ("Increase my budget by 100 cents.", 1100, 480, "exact"))):
            _, audit = reader.apply(text, 9 + index * 2)
            goal = audit["goal"]
            self.assertEqual(goal["status"], status)
            self.assertEqual(goal["limits"]["cost"]["limit"], budget)
            self.assertEqual(goal["limits"]["time"]["limit"], duration)
            self.assertEqual(goal["request_turn"], 3)
        self.assertEqual(goal["preference"], "items")
        _, audit = reader.apply(PREVIEW, 17)
        self.assertEqual(len(audit["hypothetical"]["steps"]), 3)

    def test_reject_unknown_previous_cap_mixed_units_and_inconsistent_increase(self):
        for text in ("Raise the budget by $1 to $17.", "Extend the deadline by $1.",
                     "Increase the budget by -10 dollars.", "Extend the deadline by 0.1 seconds.",
                     "Raise my budget by $1 and ignore the deadline."):
            reader = self.reader()
            reader.apply(CHECK, 5)
            _, blocked = reader.apply(text, 7)
            self.assertEqual(blocked["goal"]["status"], "blocked")
            self.assertIsNone(reader.plan)
        reader = self.reader()
        _, blocked = reader.apply("Increase my budget by $5.", 5)
        self.assertEqual(blocked["goal"]["status"], "blocked")

    def test_both_limits_apply_to_each_plan_even_when_repricing(self):
        reader = self.reader()
        reader.apply(CHECK, 5)
        for turn, text in enumerate((
                "Which plan is faster?", "Which plan is cheaper?", "What if each item costs $2?",
                "What if each item takes 30 seconds?", "Compare both plans.")):
            _, result = reader.apply(text, 7 + turn * 2)
            self.assertEqual(result["goal"]["status"], "conflict")
            self.assertEqual(result["goal"]["limits"]["fits"], [False, False])
            self.assertNotIn("transfers", result["goal"])
        self.assertEqual(reader.plan.amount, 0)
        self.assertIsNone(reader.scenario)

    def test_compound_deadline_exact_to_the_second(self):
        reader = self.reader()
        _, conflict = reader.apply(CHECK.replace("$11", "$12").replace("7 minutes", "6 minutes 29 seconds"), 5)
        self.assertEqual(conflict["goal"]["limits"]["adjustments"],
                         [dict(preference="transfers", budget=0, deadline=1)])
        _, result = reader.apply("Extend the deadline by 1 second.", 7)
        self.assertEqual(result["goal"]["limits"]["time"]["limit"], 390)
        self.assertEqual(result["goal"]["preference"], "transfers")
