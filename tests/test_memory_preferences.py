"""Compare both orderings with an independent search over actual moves."""
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_distribution import _allocate
from test_memory_distribution import reachable


SETUP = ("The red box has 0 bolts. The blue box has 5 bolts. "
         "The green box has 2 bolts. The gold box has 1 bolt.")
GOAL = ("How many bolts should I move so red has at least 1, blue has at least 2, "
        "green has exactly 0 and gold has at least 4")
ITEMS = "I prefer moving fewer items."
STEPS = "I prefer fewer transfers."


class PreferenceTests(unittest.TestCase):
    def test_both_priorities_match_exhaustive_whole_item_search(self):
        checked = tradeoffs = 0
        for start in ((0, 4, 1), (0, 3, 2, 0), (0, 4, 3, 0), (0, 3, 2, 0, 1)):
            # reachable() explores every whole-item transfer, including relays
            # and reversals, up to the inventory size in total movement.
            paths = reachable(start)
            total = sum(start)
            ranges = ((0, total), (0, 0), (0, 2), (1, total), (3, total), (4, total))
            for windows in product(ranges, repeat=len(start)):
                lo, hi = zip(*windows)
                if sum(lo) > total or sum(hi) < total:
                    continue
                possible = [(n, cost) for n, cost, state in paths
                            if all(a <= v <= b for (a, b), v in zip(windows, state))]
                shortest = min(possible)
                lightest = min(possible, key=lambda row: row[::-1])
                tradeoffs += shortest != lightest
                for limit in (None, lightest[1], max(0, lightest[1] - 1)):
                    for preference in ("transfers", "items"):
                        checked += 1
                        result = _allocate(start, lo, hi, limit, preference=preference)
                        if limit is not None and limit < lightest[1]:
                            self.assertIsNone(result)
                            continue
                        expected = shortest if preference == "transfers" and limit is None else lightest
                        final, moves = result
                        self.assertEqual((len(moves), sum(m[2] for m in moves)), expected,
                                         (start, windows, preference, limit))
                        current = list(start)
                        for src, dst, n in moves:
                            self.assertTrue(src != dst and 0 < n <= current[src])
                            current[src] -= n
                            current[dst] += n
                        self.assertEqual(final, tuple(current))
                        self.assertTrue(all(a <= v <= b for (a, b), v in zip(windows, current)))
        self.assertEqual((checked, tradeoffs), (33492, 34))

    def reader(self):
        reader = Memory()
        reader.apply(SETUP, 1)
        return reader

    def test_ordinary_priority_phrases_keep_the_same_requirements(self):
        reader = self.reader()
        _, first = reader.apply(GOAL + "?", 3)
        for index, (priority, text) in enumerate((
                ("items", "I’d rather move fewer bolts."),
                ("transfers", "I want fewer transfers."),
                ("items", "Please minimise the number of items moved."),
                ("transfers", "Use as few transfers as possible."),
                ("items", "What if I care more about moving fewer items?"),
                ("transfers", "Actually, I prefer fewer steps."),
                ("items", "Prioritize the fewest bolts moved."))):
            answer, audit = reader.apply(text, 5 + 2 * index)
            goal = audit["goal"]
            self.assertEqual(goal["preference"], priority, answer)
            self.assertEqual(goal["amount"], 4 if priority == "items" else 5)
            self.assertEqual(goal["constraints"], first["goal"]["constraints"])
            self.assertEqual(goal["request_turn"], 3)
            self.assertEqual(goal["options"], first["goal"]["options"])

    def test_priority_positions_never_drop_the_cap(self):
        for suffix in (", prioritizing fewer items if I can move at most 4 bolts",
                       " if I can move at most 4 bolts, prioritizing fewer items",
                       " if I can move at most 4 bolts while minimizing items moved"):
            reader = self.reader()
            answer, audit = reader.apply(GOAL + suffix + "?", 3)
            self.assertIn("same plan", answer)
            self.assertEqual(audit["goal"]["preference"], "items")
            self.assertEqual(audit["goal"]["limit"], 4)
            self.assertEqual(audit["goal"]["options"], [
                dict(preference=p, steps=3, amount=4) for p in ("transfers", "items")])
            _, blocked = reader.apply(GOAL + suffix.replace("4 bolts", "3 bolts") + "?", 5)
            self.assertEqual(blocked["goal"]["status"], "blocked")

    def test_compare_identifies_only_changed_outcomes_and_retains_preview_choice(self):
        for command, expected in ((ITEMS, [1, 3, 0, 4]), (STEPS, [2, 2, 0, 4])):
            reader = self.reader()
            reader.apply(GOAL + "?", 3)
            _, chosen = reader.apply(command, 5)
            for i, request in enumerate(("Can you compare both outcomes?", "What's the trade-off?")):
                answer, audit = reader.apply(request, 7 + 2 * i)
                self.assertTrue(audit["goal"]["comparison"])
                self.assertIn("red box would end with 2 bolts for fewer transfers or 1 bolt", answer)
                self.assertIn("blue box would end with 2 bolts for fewer transfers or 3 bolts", answer)
                self.assertNotIn("green box would end", answer)
                self.assertNotIn("gold box would end", answer)
                self.assertEqual(audit["goal"]["transfers"], chosen["goal"]["transfers"])
            _, preview = reader.apply("Preview this plan.", 11)
            self.assertEqual([c["after"] for c in preview["hypothetical"]["changes"]], expected)

    def test_aligned_result_for_a_large_inventory_and_a_zero_cap(self):
        reader = Memory()
        reader.apply("Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips.", 1)
        answer, plan = reader.apply("How can I split the clips evenly across bins A, B and C, "
                                    "prioritizing fewer items?", 3)
        self.assertIn("same plan", answer)
        self.assertEqual(plan["goal"]["amount"], 666666)
        reader.apply("Preview this plan.", 5)
        answer, plan = reader.apply("How can I balance all three bins if I can move at most 0 clips?", 7)
        self.assertEqual(plan["goal"]["status"], "already")
        self.assertIn("No move is needed", answer)
        self.assertEqual(plan["goal"]["options"], [
            dict(preference=p, steps=0, amount=0) for p in ("transfers", "items")])

    def test_conflicting_preferences_never_create_a_partial_request(self):
        for question in (GOAL + ", prioritizing fewer transfers or fewer items?",
                         "Prioritize fewer items. " + GOAL + ", prioritizing fewer transfers?",
                         GOAL + " if I can move at most 4 bolts, prioritizing fewer items or ignoring the cap?",
                         "Move as few nuts as possible. " + GOAL + "?"):
            reader = self.reader()
            result = reader.apply(question, 3)
            self.assertIsNone(reader.plan, question)
            if result:
                self.assertNotIn("transfers", result[1].get("goal", {}))
