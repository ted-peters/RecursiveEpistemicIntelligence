"""Vary the time, population and observation separately in dated group questions."""
import json
from itertools import product
import unittest

from rei0.timed_groups import solve


class TimedGroupTests(unittest.TestCase):
    def test_snapshot_not_inherited(self):
        story = ("At ten, none of the hospital orderlies knew that the lab was closed. "
                 "At eleven, three of those same orderlies knew it. The roster did not change.")
        q = "Did any of the hospital orderlies know at ten that the lab was closed?"
        self.assertEqual(solve(story, q)[0], "NO")
        self.assertEqual(solve(story, q.replace("ten", "eleven"))[0], "YES")
        self.assertEqual(solve(story.replace("none", "exactly two").replace("three", "none"), q)[0], "YES")
        self.assertIsNone(solve(story, q.replace("ten", "twelve")))
        self.assertIsNone(solve(story, q.replace("lab", "gym")))
        self.assertIsNone(solve(story, q.replace("hospital", "clinic")))
        for alternate in (story.replace("eleven", "10:00"), story.replace("eleven", "ten"),
                          story.replace("same orderlies", "same nurses"),
                          story.replace("knew it", "knew that the gym was closed"),
                          story.replace("did not change", "changed twice"),
                          "Allegedly, " + story, story + " One report was withdrawn."):
            self.assertIsNone(solve(alternate, q), alternate)

    def test_overlap_is_directional(self):
        story = ("When the debate ended, none of the budget panel members knew that the hall had emptied. "
                 "Every member of the parks panel also served on the budget panel.")
        q = "At the end of the debate, did anyone on the parks panel know that the hall had emptied?"
        self.assertEqual(solve(story, q)[0], "NO")
        answer, audit = solve(story.replace("Every member", "All but two members"), q)
        self.assertEqual(answer, "UNKNOWN")
        self.assertEqual(audit["outside_parent"], 2)
        self.assertEqual(audit["group"], "parks panel")
        self.assertEqual(audit["time"], "at the end of the debate")
        self.assertIsNone(solve(story, q.replace("end", "start")))
        self.assertIsNone(solve(story.replace("budget panel members", "parks panel members"),
                                q.replace("parks", "budget")))
        self.assertIsNone(solve(story.replace("also served", "might have served"), q))

    def test_shift_membership_alone_does_not_establish_occupation(self):
        story = ("At sunrise, all but two of the eight cooks knew that the event was canceled. "
                 "Of those eight, exactly two worked the night shift. "
                 "A nurse who worked that shift knew about the cancellation.")
        q = "Did any of the night-shift cooks know at sunrise that the event was canceled?"
        answer, audit = solve(story, q)
        self.assertEqual(answer, "UNKNOWN")
        self.assertEqual(audit["unconfirmed_role"], "nurse")
        self.assertEqual(audit["target"], dict(size=2, minimum=0, maximum=2))
        self.assertEqual(solve(story.replace("exactly two", "exactly three"), q)[0], "YES")
        self.assertIsNone(solve(story, q.replace("night", "day")))
        self.assertIsNone(solve(story, q.replace("sunrise", "sunset")))
        for alternate in (story.replace("those eight", "those six"), story.replace("nurse", "cook"),
                          story.replace("night shift", "day shift"), story.replace("exactly two", "exactly nine")):
            self.assertIsNone(solve(alternate, q))

    def test_side_counts_against_individual_assignments(self):
        # Vary the question independently of the observed side of a partition.
        for n in range(3, 7):
            people = list(product((0, 1), repeat=n))
            for k in range(1, n):
                for total in range(n + 1):
                    for known in range(n - k + 1):
                        possible = [p for p in people if sum(p) == total and sum(p[k:]) >= known]
                        story = (f"At noon, exactly {total} of the {n} clerks knew that the store was closed. "
                                 f"{k} clerks worked at the gate and the other {n-k} worked at the kiosk. "
                                 f"At least {known} kiosk clerks knew at noon that the store was closed.")
                        for location, side in (("gate", slice(k)), ("kiosk", slice(k, n))):
                            q = f"Did any of the {location} clerks know at noon that the store was closed?"
                            result = solve(story, q)
                            if not possible:
                                self.assertIsNone(result)
                                continue
                            feasible = {sum(p[side]) for p in possible}
                            decision = "NO" if not max(feasible) else "YES" if min(feasible) else "UNKNOWN"
                            self.assertEqual(result[0], decision)
                            target = result[1]["target"]
                            self.assertEqual((target["minimum"], target["maximum"]), (min(feasible), max(feasible)))

    def test_incomplete_or_incompatible_partition(self):
        story = ("At the closing bell, exactly two of the six ushers knew that the act was over. "
                 "Four ushers worked at the lobby and the other two worked at the exit. "
                 "Both exit ushers knew at the bell that the act was over.")
        q = "Did any of the lobby ushers know at the closing bell that the act was over?"
        answer, proof = solve(story, q)
        self.assertEqual(answer, "NO")
        self.assertEqual(" ".join(json.loads(json.dumps(proof))["evidence"]), story)
        for alternate in (story.replace("the other two", "two"), story.replace("Four", "Five"),
                          story.replace("at the bell", "at the opening bell"),
                          story.replace("Both exit ushers", "Both lobby ushers"),
                          story.replace("Both exit ushers", "Both exit guards"),
                          story.replace("the act", "the dance", 1)):
            self.assertIsNone(solve(alternate, q), alternate)
