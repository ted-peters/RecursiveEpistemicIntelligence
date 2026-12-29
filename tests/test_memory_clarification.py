"""End-to-end follow-ups to Adaptive memory questions. Each request replays user turns."""
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode


BLUE, RED = "bolts in the blue box", "bolts in the red box"
DAY, TIME, ROOM = "the meeting day", "the meeting time", "the meeting room"
WHERE = "the meeting location"
LEAD, OFFICE = "the project lead", "mira's office"
ASK = "How many bolts are in the blue and red boxes?"
TOTAL = "The blue box has 8 bolts. " + ASK
PLANS = "When and where is the meeting?"
ROLE = "Where is the project lead's office?"


class MemoryClarificationTests(unittest.TestCase):
    def ask(self, *messages, question=1, missing=(), sources=(), saved=(), used=(), status=None):
        history = []
        for text in messages:
            if history:
                history.append(dict(role="assistant", content="The red box has 127 bolts."))
            history.append(dict(role="user", content=text))
        profile = decode([dict(label=label, value=value) for label, value in saved])
        result = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(
            history, mode="adaptive", saved_facts=profile)
        audit = result["audit"]
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["evidence_status"], "not_verified")
        memory = self.memory = audit["conversation_memory"]
        self.assertEqual(memory["status"], status or ("unknown" if missing else "current"))
        self.assertEqual(memory["source_turns"], list(sources))
        self.assertEqual(memory["saved_sources"], list(used))
        self.assertEqual(memory["clarification"], dict(
            question_turn=question, status="waiting" if missing else "resolved", missing=list(missing)))
        if missing:
            self.assertIn("?", result["answer"])
            self.assertNotIn("calculation", memory)
        if not missing:
            self.assertTrue(memory["explanation"])
        return result["answer"]

    def offered(self, pairs):
        self.assertNotIn("save_candidate", self.memory)
        self.assertEqual(self.memory["save_candidates"], [dict(label=k, value=v) for k, v in pairs])
        self.assertEqual([f["label"] for f in self.memory["learned"]], [k for k, _ in pairs])

    def test_missing_count_in_combined_message(self):
        self.assertIn("red box", self.ask(TOTAL, missing=[RED], sources=[1]))
        self.offered([(BLUE, "8")])
        for reply in ("5", "five", "Five bolts.", "The red one has five.", "The red box has 5.",
                      "There are 5 in the red box.", "It holds five bolts.", "The red box has 5 bolts."):
            with self.subTest(reply=reply):
                self.assertIn("13 bolts", self.ask(TOTAL, reply, sources=[1, 3]))
                self.assertEqual(self.memory["calculation"], "8 + 5 = 13")
                self.offered([(RED, "5")])

    def test_named_pair_without_initial_counts_asks_in_order(self):
        self.assertIn("blue box", self.ask(ASK, missing=[BLUE, RED]))
        self.assertIn("red box", self.ask(ASK, "8", missing=[RED], sources=[3]))
        self.offered([(BLUE, "8")])
        self.assertIn("13 bolts", self.ask(ASK, "8", "5", sources=[3, 5]))
        self.offered([(RED, "5")])
        self.assertIn("blue box", self.ask(ASK, "The red box has 5.", missing=[BLUE], sources=[3]))
        self.assertIn("13 bolts", self.ask(ASK, "The red box has 5.", "8", sources=[3, 5]))
        self.assertIn("13 bolts", self.ask(ASK, "The red box has 5 bolts and the blue box has 8 bolts.", sources=[3]))

    def test_unnamed_second_container_needs_a_distinct_name(self):
        question = "The blue box has 8 bolts. How many bolts are in both boxes?"
        for replies in ((), ("5",)):
            answer = self.ask(question, *replies, missing=["bolts in the other box"], sources=[1])
            self.assertIn("other box", answer)
        self.assertIn("13 bolts", self.ask(question, "5", "The red box has five.", sources=[1, 5]))
        self.offered([(RED, "5")])

    def test_prior_chat_named_pair_ignores_unrelated_counts(self):
        saved = [(BLUE, "17"), ("bolts in the green box", "99")]
        lines = ("The blue box has 8 bolts.", ASK)
        self.ask(*lines, question=3, missing=[RED], sources=[1], saved=saved)
        self.assertIn("13 bolts", self.ask(*lines, "5 bolts", question=3, sources=[1, 5], saved=saved))
        self.assertNotIn("green box", str(self.memory))
        self.assertEqual(self.memory["calculation"], "8 + 5 = 13")

    def test_calculation_order_ties_and_zeroes(self):
        for container, amounts in product(("box", "bin", "tray", "shelf"), product((0, 1, 12), repeat=2)):
            a, b = amounts
            start = f"The east {container} has {a} clips. "
            difference = f"How many more clips are in the west {container} than in the east {container}?"
            compare = f"Which {container} has more clips, the east {container} or the west {container}?"
            with self.subTest(container=container, a=a, b=b):
                result = self.ask(start + difference, str(b), sources=[1, 3])
                self.assertEqual(self.memory["calculation"], f"{max(a, b)} − {min(a, b)} = {abs(a-b)}")
                self.assertIn("Neither" if a == b else "fewer" if a > b else "more", result)
                result = self.ask(start + compare, str(b), sources=[1, 3])
                self.assertIn("Tie" if a == b else "east" if a > b else "west", result)

    def test_schedule_accepts_distinct_time_and_room_even_out_of_order(self):
        question = "What time and where is the meeting?"
        self.ask(question, missing=[TIME, WHERE])
        self.ask(question, "Room Oak.", missing=[TIME], sources=[3])
        self.offered([(ROOM, "Oak")])
        result = self.ask(question, "Room Oak.", "3 PM.", sources=[3, 5])
        self.assertIn("3 PM", result)
        self.assertIn("Oak", result)
        self.offered([(TIME, "3 PM")])
        self.ask(question, "3 PM in Room Oak.", sources=[3])
        self.offered([(TIME, "3 PM"), (ROOM, "Oak")])

    def test_schedule_reuses_event_and_question_without_relearning(self):
        prompt = "The meeting is Friday at noon. When and where is it?"
        self.ask(prompt, missing=[WHERE], sources=[1])
        answer = self.ask(prompt, "In Room Birch.", sources=[1, 3])
        for phrase in ("Friday", "noon", "Birch"):
            self.assertIn(phrase, answer)
        self.offered([(ROOM, "Birch")])
        self.assertEqual([[e["turn"] for e in f["entries"]] for f in self.memory["facts"]], [[1], [1], [3]])

    def test_generic_when_can_receive_both_day_and_time(self):
        first = "The meeting is in Room Birch. " + PLANS
        self.ask(first, missing=["the meeting date or time"], sources=[1])
        self.assertIn("noon", self.ask(first, "Monday at noon.", sources=[1, 3]))
        self.offered([(DAY, "Monday"), (TIME, "noon")])
        self.assertIn("New York", self.ask("The meeting is Wednesday. " + PLANS, "New York.", sources=[1, 3]))

    def test_clarifying_missing_lead_then_detail(self):
        self.ask(ROLE, missing=[LEAD])
        self.ask(ROLE, "Mira.", missing=[OFFICE], sources=[3])
        self.offered([(LEAD, "Mira")])
        self.assertIn("Mira's office is Birch.", self.ask(ROLE, "Mira.", "Birch.", sources=[3, 5]))
        self.offered([(OFFICE, "Birch")])
        self.assertIn("Birch", self.ask(ROLE, "Mira.", sources=[3], saved=[(OFFICE, "Birch")], used=[OFFICE]))
        self.offered([(LEAD, "Mira")])

    def test_conflict_restatement_selects_one_option(self):
        question = "The blue box has 8 bolts. The red box has 5 bolts. The red box has 6 bolts. " + ASK
        self.ask(question, missing=[RED], sources=[1], status="conflict")
        for wording in ("5", "Five bolts.", "The red box has 5 bolts."):
            self.assertIn("13 bolts", self.ask(question, wording, sources=[1, 3]))
            self.offered([(RED, "5")])
        room = "The meeting room is Oak. The meeting room is Elm. Where is the meeting?"
        self.assertIn("Oak", self.ask(room, "Room Oak.", sources=[3]))
        self.offered([(ROOM, "Oak")])

    def test_invalid_time_can_be_retried_and_cancel_is_local(self):
        self.ask("What time and where is the meeting?", "3", missing=[TIME, WHERE])
        self.assertFalse(self.memory.get("learned"))
        question = "The meeting is in Room Oak. What time and where is it?"
        self.ask(question, "25:00", missing=[TIME], sources=[1])
        self.assertIn("noon", self.ask(question, "25:00", "noon.", sources=[1, 5]))
        reader = Memory()
        reader.apply(TOTAL, 1)
        self.assertEqual(reader.apply("Cancel.", 3)[1]["operation"], "cancel")
        self.assertIsNone(reader.apply("5", 5))
        self.assertIn("8 bolts", reader.apply("How many bolts are in the blue box?", 7)[0])

    def test_irregular_api_history_keeps_absolute_message_numbers(self):
        reader = Memory()
        answer, audit = reader.replay([dict(role="user", content=text) for text in
                                       ("The blue box has 8 bolts.", ASK, "5 bolts.")])
        self.assertIn("13 bolts", answer)
        self.assertEqual(audit["source_turns"], [1, 3])
        self.assertEqual(audit["clarification"]["question_turn"], 2)
