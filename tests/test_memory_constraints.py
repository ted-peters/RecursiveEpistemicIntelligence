"""Whole-item bounds, minimal revisions and cross-turn checks in Adaptive REI."""
from itertools import combinations_with_replacement, product
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_constraints import Requirement
from rei0.memory_counts import Stock
from rei0.memory_goals import Goal
from rei0.saved_memory import decode


SETUP = "The red box has 4 bolts. The blue box has 9 bolts."
ASK = "How many bolts should I move so "
REVISE = "Use the suggested limits."
PREVIEW = "Preview this plan."
KEYS = Stock("red box", "bolts"), Stock("blue box", "bolts")


def enumerate_splits(goal, before):
    """Independent scoring over every legal final count, including no change."""
    winners, best = [], None
    for red in range(sum(before) + 1):
        after = (red, sum(before) - red)
        if goal.source is not None and after[goal.source] > before[goal.source]:
            continue
        moved = abs(red - before[0])
        if goal.limit is not None and moved > goal.limit:
            continue
        edits, distance = [], 0
        for i, rule in enumerate(goal.constraints):
            actual = after[0] if rule.place == "red box" else after[1]
            error = actual - rule.value
            if ((rule.relation == "exactly" and error != 0)
                    or (rule.relation == "at_most" and error > 0)
                    or (rule.relation == "at_least" and error < 0)):
                edits.append((i, actual))
                distance += abs(error)
        cost = len(edits), distance, moved
        if best is None or cost < best:
            winners, best = [], cost
        if cost == best:
            winners.append((tuple(edits), after))
    return winners


class ConstraintTests(unittest.TestCase):
    def test_every_pair_of_rules_matches_exhaustive_transfer_and_revision_search(self):
        rules = [Requirement(k.place, op, v) for k, op, v in product(
            KEYS, ("at_least", "at_most", "exactly"), (0, 1, 3, 5, 11))]
        for before, requirements, source, cap in product(
                product((0, 2, 5), repeat=2), combinations_with_replacement(rules, 2),
                (None, 0, 1), (None, 0, 2)):
            goal = Goal(KEYS, "constraints", source=source, limit=cap, constraints=requirements)
            winners = enumerate_splits(goal, before)
            plan = goal.solve(before)
            edits = plan.adjustments
            self.assertEqual(plan.status == "conflict", bool(winners[0][0]), (goal, before))
            if edits:
                self.assertEqual(plan.amount, 0)
                plan = plan.revised_goal().solve(before)
            self.assertEqual(plan.status, "exact" if plan.amount else "already")
            red = before[0] + (plan.amount if plan.source == 1 else -plan.amount)
            self.assertIn((edits, (red, sum(before) - red)), winners, (goal, before))

    def ask(self, question, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        answer, audit = reader.apply(question, 3)
        return answer, audit["goal"]

    def test_wordings_place_bounds_on_the_final_counts(self):
        for question in (ASK + "red has at least 7 and blue has at least 5?",
                         ASK + "red has no fewer than seven bolts and blue keeps at least five?",
                         ASK + "red needs at least 7 bolts, and blue at least 5?",
                         "How many bolts do I need to transfer to give red at least 7 and leave at least 5 in blue?",
                         "How many bolts should I move to keep at least 7 in red and at least 5 in blue?",
                         "Can I keep at least seven bolts in the red box and at least five in the blue box?"):
            with self.subTest(question=question):
                answer, goal = self.ask(question)
                self.assertEqual(goal["status"], "exact")
                self.assertEqual(goal["constraints"], [
                    dict(place="red box", relation="at_least", value=7),
                    dict(place="blue box", relation="at_least", value=5)])
                self.assertEqual(goal["amount"], 3)
                self.assertIn("Move 3 bolts from the blue box to the red box.", answer)

    def test_range_includes_both_endpoints_and_preserves_order(self):
        for wording in ("red has between 7 and 8 bolts", "red has at least 7 but at most 8",
                        "red has at least 7 and no more than 8"):
            _, goal = self.ask(ASK + wording + " and blue has between 5 and 6?")
            self.assertEqual([c["value"] for c in goal["constraints"]], [7, 8, 5, 6])
            self.assertEqual(goal["amount"], 3)
            self.assertEqual([row["after"] for row in goal["changes"]], [7, 6])
        _, goal = self.ask(ASK + "red has between 8 and 7?")
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["adjustments"], [dict(index=0, value=7)])

    def test_conflict_explains_one_item_shortage_and_the_specific_revision(self):
        answer, goal = self.ask(ASK + "red has at least 8 and blue has at least 6?")
        self.assertIn("14 bolts", answer)
        self.assertIn("13", answer)
        self.assertIn("red box minimum from 8 to 7", answer)
        self.assertEqual(goal["adjustments"], [dict(index=0, value=7)])
        self.assertNotIn("amount", goal)
        self.assertNotIn("changes", goal)

    def test_excessive_minimum_does_not_suggest_negative_stock(self):
        for place in ("red", "blue"):
            answer, goal = self.ask(ASK + place + " has at least 44?")
            self.assertEqual(goal["adjustments"], [dict(index=0, value=13)])
            self.assertIn(f"{place} box needs at least 44", answer)
            self.assertNotRegex(answer, r"[−-]\d")

    def test_direction_limit_and_inventory_shortage_have_distinct_causes(self):
        for phrase, reason in (
                ("from red to blue so red has at least 7", "direction"),
                ("so red has at least 7 if I can move at most 2 bolts", "transfer limit of 2"),
                ("so blue has at most 6 and red has at most 5", "maximums"),
                ("so blue has 9 and red has 5", "add up to 14")):
            with self.subTest(phrase=phrase):
                answer, goal = self.ask("How many bolts should I move " + phrase + "?")
                self.assertEqual(goal["status"], "conflict")
                self.assertIn(reason, answer)

    def test_minimal_edits_prefer_preserving_more_bounds(self):
        _, goal = self.ask(ASK + "red has at least 9 and red has at most 6 and blue has at least 6?")
        self.assertEqual(goal["adjustments"], [dict(index=0, value=6)])
        _, goal = self.ask(ASK + "red has at least 8 and blue has at least 8 and "
                                 "red has at most 5 and blue has at most 5?")
        self.assertEqual(len(goal["adjustments"]), 2)

    def test_combined_turns_keep_large_numbers_and_units_exact(self):
        answer, goal = self.ask("How many clips should I move so bin A has at most 1 clip and bin B has "
                                "at least 999998 clips?", "Bin A has 999999 clips. Bin B has 0 clips.")
        self.assertEqual(goal["amount"], 999998)
        self.assertIn("bin a would have 1 clip", answer)
        self.assertEqual(goal["source"], "bin a")

    def test_revised_plan_and_preview_remain_separate_through_the_local_api(self):
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        history = []

        def ask(text):
            history.append(dict(role="user", content=text))
            result = engine.answer(history, mode="adaptive")
            self.assertEqual(result["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=result["answer"]))
            return result["audit"]["conversation_memory"]

        ask(SETUP)
        goal = ask(ASK + "red has at least 8 and blue has at least 6?")["goal"]
        self.assertEqual(goal["status"], "conflict")
        revised = ask(REVISE)
        self.assertNotIn("hypothetical", revised)
        self.assertEqual([rule["value"] for rule in revised["goal"]["constraints"]], [7, 6])
        self.assertEqual(ask(PREVIEW)["hypothetical"]["scenario_turn"], 7)
        self.assertEqual(ask("What's the difference?")["calculation"], "7 − 6 = 1")
        answer = ask(ASK + "red has exactly 8 and blue has no more than 5?")
        self.assertEqual(answer["goal"]["amount"], 1)
        self.assertEqual(answer["goal"]["scenario_turn"], 7)
        self.assertEqual([s["turn"] for s in ask(PREVIEW)["hypothetical"]["steps"]], [7, 13])
        self.assertEqual(ask("Undo the last step.")["hypothetical"]["scenario_turn"], 7)
        self.assertEqual(ask("What's the actual difference?")["calculation"], "9 − 4 = 5")

    def test_shorthand_conflict_cannot_reappear_in_model_context_after_deletion(self):
        question = "How can I keep at least 8 bolts in red and at least 6 in blue?"
        profile = decode([dict(label=k.label, value=v) for k, v in zip(KEYS, ("4", "9"))])
        answer, audit = Memory(profile).apply(question, 1)
        self.assertEqual(audit["goal"]["status"], "conflict")
        draft = dict(role="user", content="Write a short note about the inventory.")
        reader = Memory()
        reader.replay([dict(role="user", content=question), dict(role="assistant", content=answer), draft])
        self.assertTrue(reader.needs_context_filter)
        self.assertEqual(reader.inquiry_context()[0], [draft])
