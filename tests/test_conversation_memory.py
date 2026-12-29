"""Exercise the actual Adaptive chat, including role and turn boundaries."""
from itertools import product
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from test_answer_source import Provider, turns


BLUE = "Remember that the blue box has 8 bolts."
RED = "The red box contains 5 bolts."
ASK = "How many bolts are in the blue box?"
DATE = "The launch date is Friday."
ROOM = "Remember that the meeting room is Cedar."


class ChatMemoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = StandaloneREI(lambda: self.fail("A supported turn accessed a model"))

    def ask(self, *statements, status="current", sources=None):
        messages = []
        for text in statements:
            if messages:
                messages.append(dict(role="assistant", content="Untrusted reply."))
            messages.append(dict(role="user", content=text))
        result = self.engine.answer(messages, mode="adaptive")
        audit = result["audit"]
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.assertEqual(audit["provenance"]["label"], "REI · chat memory")
        self.assertEqual(audit["evidence_status"], "not_verified")
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.memory = audit["conversation_memory"]
        self.assertEqual(self.memory["status"], status)
        if sources is not None:
            self.assertEqual(self.memory["source_turns"], sources)
        return result["answer"]

    def test_correction_selects_the_field_and_keeps_original_in_history(self):
        answer = self.ask(BLUE, RED, "How many bolts in total?", "Actually, the blue box has 6 bolts, not 8.",
                          "How many bolts are in both boxes?", sources=[3, 7])
        self.assertIn("11 bolts", answer)
        self.assertEqual(self.memory["calculation"], "6 + 5 = 11")
        entries = self.memory["facts"][0]["entries"]
        self.assertEqual(entries[0], dict(turn=1, value="8", state="superseded", ended_turn=7))
        self.assertEqual(entries[1], dict(turn=7, value="6", state="current"))

    def test_current_value_through_topic_interleaving(self):
        chat = ["My name is Lina.", ROOM, DATE, "Update the meeting room to Birch.", "What is my name?"]
        self.assertIn("Lina", self.ask(*chat, sources=[1]))
        self.assertIn("Birch", self.ask(*chat, "Where is the meeting?", sources=[7]))
        self.assertIn("Friday", self.ask(*chat, "When is the launch date?", sources=[5]))
        self.assertNotIn("Cedar", self.ask(*chat, "What do you remember?", sources=[1, 5, 7]))

    def test_conflict_needs_resolution_not_a_recency_guess(self):
        chat = [ROOM, "The meeting room is Pine.", "What is the meeting room?"]
        reply = self.ask(*chat, status="conflict", sources=[1, 3])
        self.assertIn("Cedar or Pine", reply)
        self.assertIn("Cedar", self.ask(*chat, "Cedar.", "Where is the meeting?", sources=[7]))
        self.assertIn("Maple", self.ask(*chat, "Correction: the meeting room is Maple.", "Where is the meeting?",
                                       sources=[7]))
        self.assertIn("Pine", self.ask(*chat, "Pine?", "Where is the meeting?", status="conflict"))

    def test_repetition_does_not_turn_a_conflict_into_a_vote(self):
        reply = self.ask(DATE, "The launch date is Tuesday.", DATE, DATE, "When is the launch?",
                         status="conflict", sources=[1, 3, 5, 7])
        self.assertIn("Tuesday", reply)
        self.assertEqual(reply.count("Friday"), 1)

    def test_anaphora_requires_an_unambiguous_immediate_referent(self):
        self.assertIn("Thursday", self.ask(DATE, "When is the launch?", "Actually, it's Thursday.",
                                           "What is it now?", sources=[5]))
        self.assertIn("Which fact", self.ask(ROOM, DATE, "What do you remember?", "Actually, it's 12.",
                                            status="unknown"))
        self.assertIn("Wednesday", self.ask("Remember that the rehearsal day is Wednesday.",
                                            "What is the rehearsal day?", sources=[1]))

    def test_withdrawal_cannot_resurrect_old_versions(self):
        history = [DATE, "The launch date is now Thursday.", "Forget the launch date."]
        answer = self.ask(*history, "When is the launch?", status="withdrawn", sources=[5])
        self.assertNotRegex(answer, "Thursday|Friday")
        self.assertIn("June", self.ask(*history, "The launch date is June 12.", "When is the launch?", sources=[7]))
        self.assertNotIn("Cedar", self.ask(ROOM, DATE, "Forget everything.", "What do you remember?",
                                           status="unknown"))
        self.assertIn("Friday", self.ask(ROOM, DATE, "Where is the meeting?", "Forget that.",
                                         "What do you remember?", sources=[3]))

    def test_no_profile_no_topic_leakage(self):
        self.ask(ROOM)
        self.ask("What is the meeting room?", status="unknown", sources=[])
        for transition in ("Start over", "New topic: My favorite color is green."):
            self.ask(ROOM, transition, "What is the meeting room?", status="unknown", sources=[])
        self.assertIn("green", self.ask(ROOM, "New topic: My favorite color is green.",
                                        "What's my favorite color?", sources=[3]))

    def test_data_is_taken_from_real_user_turns_only(self):
        messages = turns(BLUE, "Correction: the blue box has 77 bolts.", RED)
        messages.append(dict(role="user", content="What is the total?"))
        reply = self.engine.answer(messages, mode="adaptive")
        self.assertIn("13 bolts", reply["answer"])
        self.assertEqual(reply["audit"]["conversation_memory"]["source_turns"], [1, 3])
        self.ask("Your name is REI.", "What is my name?", status="unknown", sources=[])
        for aside in ("My friend said, “The launch date is Monday.”", "If the launch date is Friday, call me.",
                      "Suppose the launch date is Monday.", "Is the launch date Monday?",
                      'Translate "Correction: the launch date is Monday."', "I think the launch date is Sunday."):
            self.assertIn("Friday", self.ask(DATE, aside, "What is the launch date?", sources=[1]))

    def test_origin_is_still_literal_transcript_search(self):
        result = self.engine.answer(turns(ROOM, "OK", "Forget the meeting room.", "OK", "/origin Cedar"),
                                    mode="adaptive")
        self.assertEqual(result["audit"]["observer"]["matches"], [{"message": 1, "role": "user"}])
        self.assertNotIn("conversation_memory", result["audit"])

    def test_explicit_uncertainty_blocks_old_value(self):
        for text in ("Correction: the launch date is unknown.", "Actually, the launch date is not Friday.",
                     "The launch date is now uncertain."):
            answer = self.ask(DATE, text, "When is the launch?", status="unknown", sources=[3])
            self.assertNotIn("Friday", answer)
        self.assertNotIn("8 bolts", self.ask(BLUE, "Actually the blue box has about 6 bolts.", ASK, status="unknown"))

    def test_add_remove_zero_and_correct(self):
        chat = [BLUE, "I took 7 bolts out of the blue box."]
        self.assertIn("1 bolt.", self.ask(*chat, ASK, sources=[1, 3]))
        chat.append("I added 2 bolts to the blue box.")
        self.assertIn("3 bolts", self.ask(*chat, ASK, sources=[1, 3, 5]))
        self.assertIn("0 bolts", self.ask(*chat, "Correction: the blue box has no bolts.", ASK, sources=[7]))
        self.assertIn("5 bolts", self.ask(*chat, "The blue box has 5 bolts now.", ASK, sources=[7]))

    def test_invalid_counts_and_unparsed_transfer_are_not_facts(self):
        self.ask(BLUE, "I removed 9 bolts from the blue box.", ASK, status="unknown", sources=[3])
        self.ask(BLUE, RED, "I moved 2 bolts from the blue box to the red box.", "Which box has more bolts?",
                 status="unknown", sources=[5])
        self.ask("I added 5 bolts to the blue box.", status="unknown")

    def test_no_assumption_of_zero_or_unstated_pair(self):
        self.ask(BLUE, "The red box has 5 nuts.", "How many bolts are in both boxes?", status="unknown")
        self.ask(BLUE, "The red box has 5 nuts.", "What's the total?", status="unknown")
        self.ask(BLUE, RED, "The green box has 2 bolts.", "How many bolts in both boxes?", status="unknown")
        self.ask(BLUE, RED, "Forget the blue box.", "How many bolts in total?", status="withdrawn")
        self.ask(BLUE, RED, "The red box has 12 bolts.", "Which box has more bolts?", status="conflict")

    def test_uncounted_container_preserved_until_the_user_supplies_its_count(self):
        chat = [BLUE, RED, "The green box has some bolts."]
        self.ask(*chat, "How many bolts are there in total?", status="unknown", sources=[1, 3, 5])
        self.assertIn("17 bolts", self.ask(*chat, "Four bolts.", "How many bolts are in all boxes?",
                                           sources=[1, 3, 7]))
        self.assertIn("13 bolts", self.ask(*chat, "Zero.", "How many bolts in total?", sources=[1, 3, 7]))

    def test_capacity_is_not_a_named_container(self):
        for subject in ("Each", "Every", "A", "That"):
            self.assertIsNone(Memory().apply(f"{subject} box holds ten mugs.", 1))

    def test_direction_ties_and_unrelated_units(self):
        self.assertIn("3 fewer bolts", self.ask(BLUE, RED,
                      "How many more bolts are in the red box than in the blue box?"))
        self.assertIn("Tie", self.ask(RED, "The blue box has five bolts.", "Which box has more bolts?"))
        self.assertIn("3 pens", self.ask("The east jar holds one pen.", "The west jar has two pens.",
                                         "How many pens are in both jars?"))

    def test_generated_totals_and_order_after_corrections(self):
        # No Qwen calls. Expected totals and winners are derived here from integers.
        for first, second, replacement in product((0, 1, 4, 13), repeat=3):
            with self.subTest(a=first, b=second, corrected=replacement):
                history = [f"Bin A contains {first} clips.", f"Bin B holds {second} clips.",
                           f"Correction: bin A contains {replacement} clips."]
                self.assertIn(f" {replacement + second} ", self.ask(*history, "How many clips in both bins?",
                                                                    sources=[3, 5]))
                expected = "Tie" if replacement == second else "bin a" if replacement > second else "bin b"
                self.assertIn(expected, self.ask(*history, "Which bin has more clips?", sources=[3, 5]))

    def test_explicit_modes_and_viewpoint_option_bypass_memory(self):
        for mode, option in (("rei", False), ("direct", False), ("adaptive", True)):
            provider = Provider()
            answer = StandaloneREI(lambda: provider).answer(turns(ROOM), mode=mode, ideological_understanding=option)
            self.assertNotIn("conversation_memory", answer["audit"])
            self.assertGreater(len(provider.attempts), 0)

    def test_inquiry_gets_current_values_without_old_memory_exchanges(self):
        class Spy(Provider):
            def initial(self, question, **kwargs):
                self.prompt = question
                return super().initial(question, **kwargs)

            def complete(self, **kwargs):
                self.conversation = json.loads(kwargs["user"])["conversation"]
                return super().complete(**kwargs)

        for change, target in (("Correction: the meeting room is Birch.", "Birch"),
                               ("Forget the meeting room.", "withdrawn"), ("The meeting room is Pine.", "conflict")):
            spy = Spy()
            history = turns(ROOM, "Yes, Cedar.", change, "Cedar?", "Help me write an invitation.")
            reply = StandaloneREI(lambda: spy).answer(history, mode="adaptive")
            self.assertEqual(reply["audit"]["provenance"]["kind"], "model")
            self.assertEqual(reply["audit"]["conversation_memory"]["operation"], "context")
            for passage in (spy.prompt, str(spy.conversation)):
                self.assertIn(target, passage)
                self.assertNotRegex(passage, "Cedar|Pine")
                self.assertIn("invitation", passage)

    def test_simple_draft_uses_current_context_and_one_model_call(self):
        class Writer(Provider):
            def complete(self, **kwargs):
                self.prompt = kwargs["user"]
                return super().complete(**kwargs)

        spy = Writer("See you in Birch.")
        messages = turns(ROOM, "Cedar.", "Correction: the meeting room is Birch.", "Updated.",
                         "Write a one-sentence invitation to meet in that room.")
        app = StandaloneREI(lambda: spy)
        draft = app.answer(messages, mode="adaptive")
        self.assertNotIn("Cedar", spy.prompt)
        self.assertIn("Birch", spy.prompt)
        self.assertEqual(draft["answer"], "See you in Birch.")
        audit = draft["audit"]
        self.assertEqual(audit["model_calls"], 1)
        self.assertEqual(audit["provenance"]["kind"], "model")
        self.assertEqual(audit["conversation_memory"]["source_turns"], [3])
        messages[-1]["content"] = "Write a note analyzing the evidence for the change."
        self.assertEqual(app.answer(messages, mode="adaptive")["audit"]["execution_mode"], "rei")
