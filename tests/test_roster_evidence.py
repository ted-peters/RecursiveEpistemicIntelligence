"""Time-specific existential claims about named members and knowers."""
from itertools import product
import unittest

from rei0.roster_evidence import solve


DUTY = ("The theater had exactly three ushers on duty at dawn. Two of them were Bill and Sal. "
        "At dawn neither Sal nor Bill knew that the hall had closed, although the off-duty manager did.")
DUTY_Q = "Did anyone on duty as an usher at dawn know then that the hall had closed?"
ONLY = ("At the morning meeting, Vera and Kay were the only people who knew that the train was late. "
        "Vera was a pilot and Kay was a nurse. Neither was a mechanic.")
ASK = "Was there at least one person among the {} who knew at the morning meeting that the train was late?"
ALL = ("Amy, Jo, and Cal were the entire repair crew. At sunset, Amy and Jo had no idea "
       "that the engine was knocking. Cal was unaware of the knock at sunset.")
ALL_Q = "Did anyone on the repair crew know at sunset that the engine was knocking?"


class RosterEvidenceTests(unittest.TestCase):
    def test_event_name_is_an_anchor(self):
        for event in ("final equipment check", "evening safety drill", "crew briefing"):
            facts = ONLY.replace("morning meeting", event)
            question = ASK.format("pilots").replace("morning meeting", event)
            self.assertEqual(solve(facts, question)[0], "YES")
            self.assertIsNone(solve(facts, ASK.format("pilots")))

    def result(self, facts, query, answer):
        verdict, proof = solve(facts, query)
        self.assertEqual(verdict, answer)
        self.assertEqual(" ".join(proof["evidence"]), facts)
        self.assertTrue(proof["reason"])
        return proof

    def test_duty_count_and_outsider(self):
        for size in ("two", "2", "3", "seventeen"):
            with self.subTest(size=size):
                closed = size in ("two", "2")
                proof = self.result(DUTY.replace("three", size), DUTY_Q, "NO" if closed else "UNKNOWN")
                self.assertEqual(proof["excluded"], ["Bill", "Sal"])
                self.assertEqual(proof["unnamed"] == 0, closed)
                self.assertEqual(proof["group"], "usher")
        positive = DUTY.split("At dawn")[0] + "At dawn, Sal knew that the hall had closed."
        self.assertEqual(self.result(positive, DUTY_Q, "YES")["witnesses"], ["Sal"])

    def test_only_knowers_bound_the_search(self):
        self.assertEqual(self.result(ONLY, ASK.format("pilots"), "YES")["witnesses"], ["Vera"])
        self.assertEqual(self.result(ONLY, ASK.format("nurses"), "YES")["witnesses"], ["Kay"])
        proof = self.result(ONLY, ASK.format("mechanics"), "NO")
        self.assertEqual(proof["excluded"], ["Kay", "Vera"])
        one = ONLY.replace("Neither", "Vera")
        proof = self.result(one.replace("Vera was a mechanic", "Vera was not a mechanic"),
                            ASK.format("mechanics"), "UNKNOWN")
        self.assertEqual(proof["unresolved"], ["Kay"])

    def test_observations_do_not_carry_across_times(self):
        self.result(ALL, ALL_Q, "NO")
        for other in ("at nine that evening", "at noon", "at the morning meeting"):
            with self.subTest(other=other):
                facts = ALL.replace("at sunset.", other + ".")
                proof = self.result(facts, ALL_Q, "UNKNOWN")
                self.assertEqual(proof["unresolved"], ["Cal"])
                self.assertEqual(proof["time"], "at sunset")
                self.assertEqual(proof["observations"][-1]["time"], other)
                self.assertEqual(proof["topic"], "the engine was knocking")
        self.result(ALL.replace("unaware", "aware"), ALL_Q, "YES")

    def test_all_three_state_assignments(self):
        for states in product((True, False, None), repeat=3):
            lines = ["Sol, Jun and Alf were the entire repair crew."]
            for name, knew in zip(("Sol", "Jun", "Alf"), states):
                when = "noon" if knew is None else "sunset"
                verb = "did not know" if knew is False else "knew"
                lines.append(f"At {when}, {name} {verb} that the engine was knocking.")
            with self.subTest(states=states):
                expected = "YES" if True in states else "UNKNOWN" if None in states else "NO"
                proof = self.result(" ".join(lines), ALL_Q, expected)
                self.assertEqual(proof["bounds"]["minimum"], states.count(True))
                self.assertEqual(proof["bounds"]["maximum"], 3 - states.count(False))

    def test_scope_and_conflict_guards(self):
        for facts, query in (
            (DUTY.replace("three", "one"), DUTY_Q),
            (DUTY.replace("Two of", "Three of"), DUTY_Q),
            (DUTY.replace("exactly", "at most"), DUTY_Q),
            (DUTY.replace("off-duty", "on-duty"), DUTY_Q),
            (DUTY.replace("Sal nor Bill", "Sal nor Rex"), DUTY_Q),
            (DUTY, DUTY_Q.replace("usher", "actor")),
            (DUTY, DUTY_Q.replace("dawn", "noon")),
            (ONLY.replace("only ", ""), ASK.format("mechanics")),
            (ONLY.replace("a pilot", "a mechanic"), ASK.format("mechanics")),
            (ONLY.replace("a pilot", "a mechanic"), ASK.format("nurses")),
            (ONLY.replace("Kay was", "Wes was"), ASK.format("nurses")),
            (ONLY.replace("a pilot", "a pilot at noon"), ASK.format("pilots")),
            (ONLY, ASK.format("nurses").replace("morning", "afternoon")),
            (ALL.replace("the knock", "the fire"), ALL_Q),
            (ALL.replace("at sunset.", "by sunset."), ALL_Q),
            (ALL.replace("entire", "former"), ALL_Q),
            (ALL.replace("Cal was", "Tim was"), ALL_Q),
            (ALL.replace("and Cal", "and Amy"), ALL_Q),
            (ALL + " At sunset, Cal knew that the engine was knocking.", ALL_Q),
            (ALL + " A later correction changed the story.", ALL_Q),
            (ALL, ALL_Q.replace("repair", "training")),
            (ALL, ALL_Q.replace("knocking", "burning")),
        ):
            with self.subTest(facts=facts, query=query):
                self.assertIsNone(solve(facts, query))
