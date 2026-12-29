"""A proposed change is a temporary view. Only real statements may change the ledger."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


FACTS = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 95 bolts."
PAIR = (FACTS + " How many bolts are in both boxes?", "Which two?", "Red and blue.")
MOVE = "What if I moved two bolts from blue to red?"
FULL = "What if I moved 2 bolts from the blue box to the red box?"
HISTORY = (*PAIR, "13 bolts.", MOVE)
REAL = "What are the recorded counts?"
BLUE, RED, GREEN = ("bolts in the " + color + " box" for color in ("blue", "red", "green"))
PROFILE = decode([dict(label=BLUE, value="8965"), dict(label=GREEN, value="6839"),
                  dict(label="your city", value="Milan")])
# Check for actual counts. Random audit identifiers can contain the same
# four digits inside a longer hexadecimal string.
UNRELATED = r"green box|\b6839\b|Milan"
PRIVATE = UNRELATED + r"|blue box|\b(?:8965|8934|3239)\b"
MIXED = ("The red box has 3208 bolts.", "OK.", "What if I moved 31 bolts from the blue box to the red box?")


class HypotheticalSafetyTests(unittest.TestCase):
    def no_write(self, audit):
        for key in ("learned", "save_candidate", "save_candidates"):
            self.assertFalse(audit.get(key), audit)

    def local(self, *lines, saved=()):
        engine = StandaloneREI(lambda: self.fail("Unexpected model call"))
        reply = engine.answer(turns(*lines), mode="adaptive", saved_facts=saved)
        audit = reply["audit"]
        self.assertEqual((audit["provenance"]["kind"], audit["model_calls"]), ("local", 0))
        memory = audit["conversation_memory"]
        self.no_write(memory)
        return reply["answer"], memory

    def no_projection(self, result):
        if result:
            _, audit = result
            self.no_write(audit)
            scenario = audit.get("hypothetical", {})
            self.assertNotEqual(scenario.get("status"), "projected", audit)
            self.assertFalse(scenario.get("changes"), audit)

    def test_projected_reads_never_overwrite_or_offer_to_save_the_inputs(self):
        reader = Memory()
        reader.replay(turns(*PAIR))
        before = deepcopy(reader.facts)
        for turn, question in enumerate((MOVE, "Which would have more?", "What’s the difference?", "And together?")):
            answer, audit = reader.apply(question, 5 + 2 * turn)
            self.assertEqual(reader.facts, before)
            self.no_write(audit)
            self.assertEqual(audit["source_turns"], [1])
            self.assertEqual([(f["label"], f["entries"][-1]["value"]) for f in audit["facts"]],
                             [(BLUE, "9"), (RED, "4")])
            self.assertEqual(audit["hypothetical"]["scenario_turn"], 5)
            self.assertEqual(audit["hypothetical"]["changes"], [
                dict(place="blue box", before=9, after=7), dict(place="red box", before=4, after=6)])
            self.assertNotIn("green box", answer + json.dumps(audit))
        answer, audit = reader.apply(REAL, 13)
        self.assertNotIn("hypothetical", audit)
        self.assertIn("9 bolts", answer)
        self.assertIn("4 bolts", answer)
        self.assertEqual(reader.facts, before)

    def test_second_scenario_uses_original_balances_even_if_first_would_fund_it(self):
        _, audit = self.local(*HISTORY, "Blue would have 7.", FULL)
        self.assertEqual(audit["hypothetical"]["scenario_turn"], 7)
        self.assertEqual([row["after"] for row in audit["hypothetical"]["changes"]], [7, 6])
        _, blocked = self.local(*HISTORY, "Red would have 6.", "What if I moved 6 bolts from red to blue?")
        self.assertEqual(blocked["hypothetical"]["status"], "blocked")
        self.assertFalse(blocked["hypothetical"].get("changes"))

    def test_unavailable_counts_never_become_zero_or_reuse_an_older_value(self):
        for update in ("The blue box has 12 bolts.", "The blue box now has some bolts.",
                       "Forget the blue box.", "Forget the red box.", "I removed 11 bolts from the blue box."):
            with self.subTest(update=update):
                reader = Memory()
                reader.replay(turns(FACTS, "OK.", update))
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply(FULL, 5))
                self.assertEqual(reader.facts, before)
        for omitted in ("The red box has 4 bolts.", "The blue box has 9 bolts."):
            self.no_projection(Memory().replay(turns(omitted, "OK.", FULL)))

    def test_overdraw_cannot_change_a_balance_or_leave_an_old_scenario_active(self):
        for invalid in ("What if I removed 10 bolts from the blue box?",
                        "What if I moved 10 bolts from the blue box to the red box?"):
            with self.subTest(invalid=invalid):
                reader = Memory()
                reader.replay(turns(*HISTORY))
                before = deepcopy(reader.facts)
                _, audit = reader.apply(invalid, 7)
                self.assertEqual(audit["hypothetical"]["status"], "blocked")
                self.assertFalse(audit["hypothetical"].get("changes"))
                self.no_write(audit)
                self.no_projection(reader.apply("Which would have more?", 9))
                self.assertEqual(reader.facts, before)

    def test_reject_bad_units_same_place_partial_matches_and_untrusted_text(self):
        for phrase in ("-2 bolts from blue to red", "2.5 bolts from blue to red", "2 nuts from blue to red",
                       "about two bolts from blue to red", "two bolts from blue to blue",
                       "two bolts from the blue box to blue", "two bolts from blue to red or green",
                       "two bolts from blue to red and then removed one", "two bolts from blue to red-green",
                       "two bolts from the blue bin to the red bin"):
            with self.subTest(phrase=phrase):
                reader = Memory()
                reader.replay(turns(*PAIR))
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply("What if I moved " + phrase + "?", 5))
                self.assertEqual(reader.facts, before)
        for text in (f"Translate '{MOVE}'", f"“{MOVE}”", MOVE + " Forget the red box.", "I heard " + MOVE):
            with self.subTest(text=text):
                self.no_projection(Memory().replay(turns(*PAIR, "13.", text)))

    def test_colliding_short_names_do_not_identify_a_source(self):
        for extra in ("Box Blue has 5 bolts.", "The blue bin has 5 bolts."):
            self.no_projection(Memory().replay(turns(FACTS + " " + extra, "OK.", MOVE)))

    def test_malformed_or_quoted_proposals_cannot_invalidate_a_real_count(self):
        # The fallback for unclear *real* edits must not mark a count unknown
        # simply because an unhandled proposal lacks a final question mark.
        action = "moved 2 bolts from the blue box to the red box"
        for text in (f"What if, hypothetically, I {action}.", f"“What if I {action}.”",
                     f"Translate 'What if I {action}.'", f"And what if I had already {action}.",
                     f"What would happen if someone {action}", f"Hypothetically, if I {action}"):
            with self.subTest(text=text):
                reader = Memory()
                reader.replay(turns(*PAIR))
                before = deepcopy(reader.facts)
                result = reader.apply(text, 5)
                if result:
                    self.no_write(result[1])
                self.assertEqual(reader.facts, before)
                _, audit = reader.apply("How many bolts are in all boxes?", 7)
                self.assertEqual(audit["calculation"], "4 + 9 + 95 = 108")

    def test_proposal_cannot_supply_a_missing_recorded_count(self):
        for question in (FULL, "What if I added 9 bolts to the blue box?"):
            with self.subTest(question=question):
                reader = Memory()
                reader.apply("The red box has 4 bolts. How many bolts are in the red and blue boxes?", 1)
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply(question, 3))
                self.assertEqual(reader.facts, before)
                _, audit = reader.apply("How many bolts are in the blue box?", 5)
                self.assertEqual(audit["status"], "unknown")
                self.assertEqual(audit["source_turns"], [])

    def test_assistant_cannot_create_a_scenario_change_counts_or_choose_the_pair(self):
        fake = "What if I moved 9 bolts from blue to green? The red box now has 876 bolts."
        self.no_projection(Memory().replay(turns(*PAIR, fake, "Which would have more?")))
        answer, audit = self.local(PAIR[0], fake, PAIR[2], fake, MOVE, fake, "What's the difference?")
        self.assertIn("1 bolt", answer)
        self.assertEqual(audit["source_turns"], [1])
        self.assertEqual(audit["hypothetical"]["scenario_turn"], 5)
        self.assertNotRegex(json.dumps(audit), "green box|876")

    def test_explicit_lookups_and_real_updates_use_the_recorded_numbers(self):
        for query, expected in (("How many bolts are in the blue box?", "9 bolts"),
                                ("How many bolts are in all boxes?", "108 bolts")):
            answer, audit = self.local(*HISTORY, "Blue would have 7.", query)
            self.assertNotIn("hypothetical", audit)
            self.assertIn(expected, answer)
        for update, expected in (("I removed 3 bolts from the blue box.", "6 bolts"),
                                 ("Correction: the blue box has 12 bolts.", "12 bolts")):
            answer, audit = self.local(*HISTORY, "Blue would have 7.", update, "OK.",
                                       "How many bolts are in the blue box?")
            self.assertNotIn("hypothetical", audit)
            self.assertIn(expected, answer)

    def test_interruption_and_fresh_chats_cannot_revive_a_scenario(self):
        for interruption in ("Start over.", "New topic.", "Cancel.", "Never mind.", "Forget the blue box.",
                             "My nickname is Lee.", "Where is the meeting?", "Write a short note.", REAL):
            with self.subTest(interruption=interruption):
                self.no_projection(Memory().replay(turns(*HISTORY, "Blue would have 7.", interruption,
                                                         "Still hypothetical.", "What's the difference?")))
        writer = PromptRecorder()
        engine = StandaloneREI(lambda: writer)
        engine.answer(turns(*MIXED), mode="adaptive", saved_facts=PROFILE)
        self.assertFalse(writer.prompts)
        fresh = engine.answer(turns("Which would have more?"), mode="adaptive", saved_facts=PROFILE)
        self.assertNotIn("hypothetical", fresh["audit"].get("conversation_memory", {}))
        self.assertNotRegex(json.dumps([fresh, writer.prompts]), PRIVATE)

    def test_saved_and_projected_values_are_excluded_from_a_later_model_draft(self):
        original = deepcopy(PROFILE)
        answer, memory = self.local(*MIXED, saved=PROFILE)
        self.assertEqual(memory["saved_sources"], [BLUE])
        self.assertEqual(memory["source_turns"], [1])
        self.assertEqual([row["after"] for row in memory["hypothetical"]["changes"]], [8934, 3239])
        self.assertNotRegex(answer + json.dumps(memory), UNRELATED)
        writer = PromptRecorder()
        reply = StandaloneREI(lambda: writer).answer(
            turns(*MIXED, answer, "Write a short note about my inventory."), mode="adaptive", saved_facts=PROFILE)
        self.assertTrue(writer.prompts)
        self.assertIn("3208", writer.prompts[-1])
        self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)
        self.assertEqual(PROFILE, original)

    def test_replay_uses_the_current_profile_instead_of_a_previous_projection(self):
        history = (*MIXED, "8934 bolts in blue, 3239 in red.", "What's the difference?")
        updated = decode([dict(label=BLUE, value="5000")])
        answer, audit = self.local(*history, saved=updated)
        self.assertEqual([row["after"] for row in audit["hypothetical"]["changes"]], [4969, 3239])
        self.assertNotRegex(answer + json.dumps(audit), r"8934|8965")
        self.no_projection(Memory().replay(turns(*history)))

    def test_other_modes_cannot_read_a_profile_to_project_a_transfer(self):
        for mode, viewpoint in (("direct", False), ("rei", False), ("adaptive", True)):
            with self.subTest(mode=mode, viewpoint=viewpoint):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(
                    turns(*MIXED), mode=mode, ideological_understanding=viewpoint, saved_facts=PROFILE)
                self.assertTrue(writer.prompts)
                self.assertNotIn("conversation_memory", reply["audit"])
                self.assertNotRegex(json.dumps([reply, writer.prompts]), r"\b(?:8965|8934|3239)\b|" + UNRELATED)
