"""Public end-to-end checks for knowledge at the time of membership."""
from itertools import product
import unittest

from rei0.local_ai import StandaloneREI
from rei0.timed_membership import solve


QUERY = "Did anyone on the harbor team know at sunrise that the gate was locked?"
INTRO = "At sunrise, Iris and Hal were on the harbor team. Neither knew that the gate was locked."
LABELS = " Answer only YES, NO or UNKNOWN."


def no_provider():
    raise AssertionError("Local role checks should run before making a provider")


class TimedMembershipTests(unittest.TestCase):
    def chat(self, facts, expected, question=QUERY, labels=LABELS):
        text = " ".join((facts, question)) + labels
        result = StandaloneREI(no_provider).answer([dict(role="user", content=text)], mode="adaptive")
        self.assertEqual(result["answer"], expected)
        audit = result["audit"]
        self.assertEqual(audit["model_calls"], 0)
        self.assertEqual(audit["observer"]["reply_source"], "contextual_knowledge")
        self.assertEqual(audit["execution_mode"], "local_evidence")
        proof = audit["evidence_reading"]["group"]
        self.assertEqual(" ".join(proof["evidence"]), facts)
        self.assertEqual(result["verification_notice"], proof["reason"])
        return proof

    def test_open_world(self):
        for membership, suffix in (
                (None, "on the dock team"), (False, "on the dock team but not on the harbor team"),
                (True, "on both the dock team and the harbor team"),
                (True, "a member of the harbor team and the dock team")):
            facts = INTRO + " May knew it at sunrise and was " + suffix + "."
            with self.subTest(suffix):
                proof = self.chat(facts, "YES" if membership else "UNKNOWN")
                self.assertEqual(proof["checks"]["May"], dict(member=membership, knew=True))
                self.assertFalse(proof["roster_complete"])

    def test_reference_to_one_group_and_missing_complementizer(self):
        facts = ("At sunrise, Mona and Jay were on the harbor team, and neither knew the gate was locked. "
                 "Kai was not on that team. At sunrise, only Kai knew the gate was locked.")
        self.chat(facts, "NO")
        self.chat(facts.replace("only Kai", "Kai"), "UNKNOWN")
        ambiguous = facts.replace("Kai was not", "Jay was on the racing team. Kai was not")
        self.assertIsNone(solve(ambiguous, QUERY))
        plain = INTRO.replace("that ", "") + " Kai knew the gate was locked at sunrise, and he was on the harbor team then."
        self.chat(plain, "YES", "At sunrise, did anyone on the harbor team know the gate was locked?")

    def test_possible_membership_is_not_confirmed(self):
        facts = (INTRO.replace("sunrise", "the Tuesday briefing") +
                 " Kai alone knew that the gate was locked at briefing. Kai may have been on the harbor team at briefing.")
        q = QUERY.replace("sunrise", "the Tuesday briefing")
        self.chat(facts, "UNKNOWN", q)
        self.chat(facts.replace("may have been", "was"), "YES", q)
        self.chat(facts.replace("may have been", "was not"), "NO", q)
        self.chat(facts.replace("may have been on the harbor team at briefing",
                                "was on the harbor team at the Wednesday briefing"), "UNKNOWN", q)

    def test_completeness_is_evidence(self):
        facts = INTRO.replace("were on", "were the only members of") + " May knew it at sunrise."
        proof = self.chat(facts, "NO")
        self.assertTrue(proof["roster_complete"])
        self.assertIs(proof["checks"]["May"]["member"], False)
        self.chat(INTRO, "Unknown. The supplied facts leave this question open.", labels="")
        self.chat(INTRO, "unknown", labels=" Answer only yes, no or unknown.")
        self.chat("At sunrise, exactly two people were on the harbor team. " + INTRO, "NO")
        self.chat("At sunrise, two people were on the harbor team. " + INTRO, "UNKNOWN")

    def test_names_and_times_must_both_match(self):
        self.chat(INTRO + " Jo was on the harbor team at sunset and knew it at sunrise.", "UNKNOWN")
        self.chat(INTRO + " Jo knew it at sunset and was on the harbor team at sunrise.", "UNKNOWN")
        self.chat(INTRO + " Jo was on the harbor team at sunrise. Kay knew it at sunrise.", "UNKNOWN")
        self.chat(INTRO + " Jo knew it at sunrise and was on the harbor team.", "YES")
        self.chat(INTRO.replace("sunrise", "eight") + " Jo knew at 8:00 that the gate was locked "
                  "and was on the harbor team.", "Yes.", QUERY.replace("sunrise", "8"), "")
        self.chat(INTRO.replace("sunrise", "eight") + " Jo knew it at 8 pm and was on the harbor team.",
                  "UNKNOWN", QUERY.replace("sunrise", "8"))

    def test_move_does_not_rewrite_prior_membership(self):
        facts = ("At sunrise, Lin was on the harbor team and knew that the gate was locked. "
                 "She switched to the port team at noon. At sunset, four people were still on the harbor team, "
                 "and Lin was on the port team.")
        self.chat(facts, "YES")
        self.chat(facts, "UNKNOWN", QUERY.replace("sunrise", "sunset"))
        self.chat(facts, "UNKNOWN", QUERY.replace("sunrise", "noon").replace("harbor", "port"))
        facts = facts.replace("switched to the port team at noon", "left the harbor team at noon and joined the port team")
        self.chat(facts, "YES")
        self.chat(facts, "UNKNOWN", QUERY.replace("sunrise", "sunset"))

    def test_exhaustive_knowledge_requires_exclusion_at_the_same_time(self):
        facts = INTRO + " Jo was the only person who knew it at sunrise."
        for role, answer in (("on the service team", "UNKNOWN"),
                             ("on the service team but not the harbor team", "NO"),
                             ("on the service team and on the harbor team", "YES")):
            with self.subTest(role=role):
                proof = self.chat(facts + f" At sunrise, Jo was {role}.", answer)
                self.assertTrue(proof["knowers_complete"])
        self.chat(facts + " Jo was not on the harbor team at noon.", "UNKNOWN")
        self.chat(INTRO + " Only Jo knew it at sunrise. Jo was not on the harbor team.", "NO")
        self.chat(INTRO + " Jo knew it at sunrise. Jo was not on the harbor team.", "UNKNOWN")
        self.chat(facts.replace("at sunrise.", "at noon.") + " Jo was not on the harbor team.", "UNKNOWN")
        self.assertIsNone(solve(facts + " Kay knew it at sunrise.", QUERY))
        self.assertIsNone(solve(facts + " Jo knew it at noon. Jo did not know it at sunrise.", QUERY))

    def test_scope_and_contradictions(self):
        for facts, q in (
                (INTRO + " Hal knew it at sunrise.", QUERY),
                (INTRO + " Hal was not on the harbor team.", QUERY),
                (INTRO + " Jo said she knew it at sunrise.", QUERY),
                (INTRO + " Jo was on the harbor team or the dock team.", QUERY),
                (INTRO + " Jo knew that the alarm broke.", QUERY),
                (INTRO + " Jo reportedly knew it at sunrise.", QUERY),
                (INTRO + " Jo was on the dock team. She knew it.", QUERY),
                (INTRO + " Only Iris was on the harbor team.", QUERY),
                (INTRO + " At sunrise, exactly one person was on the harbor team.", QUERY),
                (INTRO.replace("Iris and Hal", "Hal and Hal"), QUERY),
                (INTRO.replace("that the gate was locked", "it"), QUERY),
                (INTRO, QUERY.replace("harbor", "city")),
                (INTRO, QUERY.replace("gate", "door")),
                (INTRO, QUERY.replace("know at sunrise", "at noon know at sunrise")),
                (INTRO, QUERY.replace("anyone", "everyone")),
                (INTRO, QUERY.replace(" at sunrise", ""))):
            with self.subTest(facts=facts, question=q):
                self.assertIsNone(solve(facts, q))

    def test_possible_assignments(self):
        # Enumerate every state for two candidates. A possible extra person can
        # witness an open question, but cannot join a known complete roster.
        variants = 0
        for closed, role1, role2, knows1, knows2 in product(
                [False, True], *([[True, False, None]] * 4)):
            roles, states = (role1, role2), (knows1, knows2)
            if closed and True not in roles:
                continue
            facts = [INTRO.replace("harbor", "dock")]
            if closed:
                names = [p for p, member in zip(("Meg", "Paz"), roles) if member]
                facts.append("Only " + " and ".join(names) + (" was" if len(names) == 1 else " were") +
                             " on the harbor team at sunrise.")
            else:
                facts.append("At sunrise, one member was on the harbor team.")
            for p, member, knew in zip(("Meg", "Paz"), roles, states):
                if not closed and member is not None:
                    facts.append(p + (" was" if member else " was not") + " on the harbor team at sunrise.")
                if knew is not None:
                    facts.append(p + (" knew" if knew else " did not know") + " it at sunrise.")
            def options(value):
                return (False, True) if value is None else (value,)
            possible = set()
            for m, n, k, j, extra in product(options(role1), options(role2), options(knows1),
                                             options(knows2), options(False if closed else None)):
                if closed and (m != bool(role1) or n != bool(role2)):
                    continue
                possible.add((m and k) or (n and j) or extra)
            expected = "UNKNOWN" if len(possible) > 1 else ("YES" if possible.pop() else "NO")
            result = solve(" ".join(facts), QUERY)
            self.assertIsNotNone(result, facts)
            self.assertEqual(result[0], expected, facts)
            variants += 1
        self.assertEqual(variants, 126)
