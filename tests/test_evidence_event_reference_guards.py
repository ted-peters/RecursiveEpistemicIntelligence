"""A repeated headcount alone cannot link different events or participant roles."""
import unittest

from rei0.linked_knowledge import solve


RAFFLE = ("Ten people entered the raffle, including six bakers. "
          "Exactly four of the ten entrants did not know that the prize was a bike.")
QUESTION = "Did at least two of the bakers who entered know that the prize was a bike?"


class EventReferenceGuardTests(unittest.TestCase):
    def test_entrant_lower_bound(self):
        result = solve(RAFFLE, QUESTION)
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "YES")

    def test_unresolved_event_or_subgroup(self):
        for facts, question in (
                (RAFFLE, QUESTION.replace("bakers", "tailors")),
                (RAFFLE, QUESTION.replace("who entered", "who entered the contest")),
                (RAFFLE.replace("ten entrants", "ten entrants in the contest"), QUESTION),
                (RAFFLE.replace("six bakers", "six bakers and four judges"),
                 QUESTION.replace("bakers who entered", "bakers who were also judges")),
                (RAFFLE.replace("the raffle,", "the raffle on Monday,"),
                 QUESTION.replace("know that", "know on Tuesday that"))):
            with self.subTest(facts=facts, question=question):
                self.assertIsNone(solve(facts, question))

    def test_attendance_requires_the_same_role_and_place(self):
        for event, reference, target in (
                ("attended the concert", "performers", "bakers"),
                ("performed in the concert", "audience members", "bakers"),
                ("attended the concert in the east hall", "attendees", "bakers in the west hall"),
                ("signed up for the concert", "attendees", "bakers"),
                ("signed up for the concert", "people", "bakers who attended")):
            facts = (f"Ten people {event}, including six bakers. "
                     f"Exactly four of the ten {reference} did not know the schedule.")
            question = f"Did at least two of the {target} know the schedule?"
            with self.subTest(facts=facts, question=question):
                self.assertIsNone(solve(facts, question))
