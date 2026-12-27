"""Participant descriptions must preserve the original count and its scope."""
import unittest

from rei0.linked_knowledge import solve
from rei0.local_ai import StandaloneREI


class NoModel:
    def __init__(self):
        self.attempts = []

    def complete_structured(self, **request):
        raise AssertionError("The participant proof should be local")


class ParticipantTests(unittest.TestCase):
    def test_public_audit(self):
        facts = ("Eight people shared a cab, including three nurses. "
                 "Exactly six of the eight people knew that the bridge was closed.")
        query = "Did any of the nurses in the cab know that the bridge was closed?"
        result = StandaloneREI(NoModel).answer(
            [{"role": "user", "content": f"{facts} {query} Answer only YES, NO or UNKNOWN."}],
            mode="adaptive")
        self.assertEqual(result["answer"], "YES")
        audit = result["audit"]
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        proof = audit["evidence_reading"]["group"]
        self.assertEqual(proof["references"], {
            "activity": "shared a cab", "population": "of the eight people",
            "question": "of the nurses in the cab", "resolved": "nurses"})
        self.assertEqual(proof["target"]["minimum"], 1)
        self.assertEqual(proof["target"]["maximum_size"], 8)

    def test_invariant_across_wordings_and_thresholds(self):
        for event, reference, subset in (
                ("watched the parade", "spectators", "guides watching the parade"),
                ("walked to the beach", "walkers", "guides who walked to the beach"),
                ("entered a raffle", "raffle entrants", "guides who entered"),
                ("attended a lecture", "attendees", "guides at the lecture"),
                ("boarded a ferry", "people on the ferry", "guides aboard the ferry"),
                ("took part in the relay", "participants", "guides among the participants"),
                ("rode the tram", "riders", "guides who were on the tram"),
                ("registered for a class", "registrants", "guides who registered"),
                ("ran the marathon", "runners", "guide runners"),
                ("took a test", "test takers", "guides in that group")):
            for count in range(9):
                # At least two of three guides know iff fewer than two can be unaware.
                expected = "YES" if count >= 7 else "NO" if count < 2 else "UNKNOWN"
                with self.subTest(event=event, count=count):
                    facts = (f"Eight people {event}. Three of them were guides. "
                             f"Of those eight {reference}, exactly {count} knew the route.")
                    answer = solve(facts, f"Did at least two of the {subset} know the route?")
                    self.assertIsNotNone(answer)
                    self.assertEqual(answer[0], expected)

    def test_compound_and_pair_require_the_right_group(self):
        facts = ("Seven volunteers packed lunches. Two of them were students and the rest were not. "
                 "Exactly seven of the seven volunteers knew the news.")
        query = "Did both student volunteers know the news?"
        self.assertEqual(solve(facts, query)[0], "YES")
        self.assertIsNone(solve(facts.replace("Two", "Three"), query))
        self.assertIsNone(solve(facts.replace(". Two of them were students and the rest were not",
                                             ", including two students"), query))
        self.assertIsNone(solve(facts, query.replace("student", "teacher")))

    def test_do_not_expand_or_change_the_role(self):
        for unit, event, other in (
                ("people", "watched the race", "race participants"),
                ("people", "watched the race", "runners"),
                ("people", "entered the hall", "entrants"),
                ("people", "entered the race", "finishers"),
                ("people", "registered for the race", "race participants"),
                ("people", "ran the election", "runners"),
                ("people", "flew the plane", "passengers"),
                ("people", "watched a recording", "spectators"),
                ("people", "shared a green cab", "people in the blue cab"),
                ("students", "watched the race", "race spectators"),
                ("children", "attended the concert", "people at the concert")):
            with self.subTest(event=event, other=other):
                first = f"Four {unit} {event}. All four "
                self.assertIsNone(solve(first + f"{unit} knew the code.", f"Did all {other} know the code?"))
                self.assertIsNone(solve(first + f"{other} knew the code.", f"Did all {unit} know the code?"))

    def test_preserve_number_topic_time_and_modifiers(self):
        facts = ("At noon, eight people entered the spring raffle, including six guides. "
                 "Exactly two of the eight entrants did not know the price.")
        question = "Did at least four guides who entered the spring raffle know at noon the price?"
        self.assertEqual(solve(facts, question)[0], "YES")
        for altered in ("seven entrants", "eight autumn raffle entrants", "eight winners", "entrants"):
            self.assertIsNone(solve(facts.replace("eight entrants", altered), question))
        for old, new in (("spring", "autumn"), ("noon", "midnight"), ("price", "date")):
            self.assertIsNone(solve(facts, question.replace(old, new)))

    def test_fronted_activity_keeps_the_event_object(self):
        facts = ("Of the twelve people who rode a train, exactly five were interns. "
                 "Exactly eight of the twelve passengers knew the destination.")
        question = "Did any of the interns on the train know the destination?"
        self.assertEqual(solve(facts, question)[0], "YES")
        self.assertIsNone(solve(facts, question.replace("train", "bus")))
        self.assertIsNone(solve(facts.replace("rode", "watched"), question))
        self.assertIsNone(solve(facts.replace("rode", "wanted to ride"), question))

    def test_independent_groups(self):
        facts = ("Six people watched the morning match and six others watched the evening match. "
                 "In each group, exactly three were nurses. "
                 "Exactly {} of the six morning match spectators knew the result.")
        question = "Did at least two nurses among the {} match spectators know the result?"
        for count in range(7):
            for event in ("morning", "evening"):
                with self.subTest(count=count, event=event):
                    answer, audit = solve(facts.format(count), question.format(event))
                    expected = "YES" if count >= 5 else "NO" if count < 2 else "UNKNOWN"
                    self.assertEqual(answer, expected if event == "morning" else "UNKNOWN")
                    self.assertEqual(audit["same_event"], event == "morning")
                    self.assertEqual(audit["observed_bounds"]["minimum"], count)
                    if event == "evening":
                        self.assertEqual(audit["target"], {"size": 3, "minimum": 0, "maximum": 3})

    def test_parallel_requires_unambiguous_binding(self):
        facts = ("Eight people sang in the red choir. Eight other people sang in the blue choir. "
                 "Exactly three people in each group were teachers. "
                 "None of the eight singers in the blue choir knew the tune.")
        question = "Did any teachers among the singers in the blue choir know the tune?"
        self.assertEqual(solve(facts, question)[0], "NO")
        self.assertEqual(solve(facts, question.replace("blue", "red"))[0], "UNKNOWN")
        for other in ("", " in the green choir"):
            self.assertIsNone(solve(facts, question.replace(" in the blue choir", other)))
            self.assertIsNone(solve(facts.replace("singers in the blue choir", "singers" + other), question))
        for old, new in (("other people", "people"), ("three", "nine"), ("each", "one"),
                         ("eight singers", "seven singers"), ("sang in the red", "sang in the blue")):
            self.assertIsNone(solve(facts.replace(old, new), question))
