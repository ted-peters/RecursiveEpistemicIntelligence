"""A proposed change to a requirement must never silently authorize a transfer."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


SETUP = "The red box has 4 bolts. The blue box has 9 bolts."
THREE = SETUP + " The green box has 95 bolts."
REQUEST = "How many bolts should I move so "
FEASIBLE = REQUEST + "red has at least 7 and blue has at least 5?"
CONFLICT = REQUEST + "red has at least 8 and blue has at least 6?"
ACCEPT = "Use the suggested limits."
PREVIEW = "Preview this plan."
RECORDS = "What are the recorded counts?"
SCENARIO = "What if I moved 2 bolts from blue to red?"
RED, BLUE = "bolts in the red box", "bolts in the blue box"
NAMED = REQUEST + "the red box has at least 6000 and the blue box has at least 5000?"
SAVED = [dict(label=RED, value="2308"), dict(label=BLUE, value="7191")]
DECOYS = [dict(label="bolts in the green box", value="6863"), dict(label="your city", value="Milan")]
UNRELATED = r"green box|6863|Milan"
PRIVATE = UNRELATED + r"|\b(?:2308|7191|9499|4499|2191|1501)\b"


class ConstraintSafetyTests(unittest.TestCase):
    def reader(self, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        return reader

    def readonly(self, audit):
        for field in ("learned", "save_candidate", "save_candidates"):
            self.assertFalse(audit.get(field), audit)

    def rejected(self, result):
        if result:
            _, audit = result
            self.readonly(audit)
            goal = audit.get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"))
            for field in ("adjustments", "changes", "amount"):
                self.assertNotIn(field, goal)

    def local(self, *lines, saved=()):
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        reply = engine.answer(turns(*lines), mode="adaptive", saved_facts=saved)
        self.assertEqual(reply["audit"]["model_calls"], 0)
        audit = reply["audit"]["conversation_memory"]
        self.readonly(audit)
        return reply["answer"], audit

    def test_conflict_cannot_be_previewed_or_revive_earlier_advice(self):
        reader = self.reader()
        before = deepcopy(reader.facts)
        reader.apply(FEASIBLE, 3)
        _, audit = reader.apply(CONFLICT, 5)
        self.readonly(audit)
        goal = audit["goal"]
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["adjustments"], [dict(index=0, value=7)])
        self.assertNotIn("amount", goal)
        self.assertNotIn("changes", goal)
        self.assertNotIn("hypothetical", audit)
        self.rejected(reader.apply(PREVIEW, 7))
        self.rejected(reader.apply(ACCEPT, 9))
        self.assertIsNone(reader.scenario)
        self.assertEqual(reader.facts, before)

    def test_combined_setup_acceptance_and_preview_are_distinct_operations(self):
        reader = Memory()
        _, setup = reader.apply(SETUP + " " + CONFLICT, 1)
        self.assertEqual(setup["goal"]["status"], "conflict")
        self.assertEqual({c["label"]: c["value"] for c in setup["save_candidates"]}, {RED: "4", BLUE: "9"})
        before = deepcopy(reader.facts)
        _, revised = reader.apply(ACCEPT, 3)
        self.readonly(revised)
        self.assertEqual(revised["source_turns"], [1])
        self.assertEqual(revised["goal"]["amount"], 3)
        self.assertNotIn("hypothetical", revised)
        self.assertIsNone(reader.scenario)
        _, projection = reader.apply(PREVIEW, 5)
        self.readonly(projection)
        self.assertEqual([s["turn"] for s in projection["hypothetical"]["steps"]], [5])
        self.assertEqual(projection["source_turns"], [1])
        _, actual = reader.apply(RECORDS, 7)
        self.assertNotIn("hypothetical", actual)
        self.assertEqual(reader.facts, before)
        self.assertEqual([c["value"] for c in setup["goal"]["constraints"]], [8, 6])

    def test_revised_plan_keeps_transfer_cap_and_locked_direction(self):
        for source, destination, limit, expected in (("blue", "red", 2, 2), ("blue", "red", 0, 0),
                                                      ("red", "blue", 6, 0)):
            with self.subTest(source=source, limit=limit):
                reader = self.reader()
                before = deepcopy(reader.facts)
                question = (f"How many bolts should I move from {source} to {destination} so red has at least 8 "
                            f"and blue has at least 6 if I can move at most {limit} bolts?")
                _, audit = reader.apply(question, 3)
                self.assertEqual(audit["goal"]["status"], "conflict")
                _, revised = reader.apply(ACCEPT, 5)
                self.readonly(revised)
                goal = revised["goal"]
                self.assertEqual((goal["limit"], goal["direction"]), (limit, source + " box"))
                self.assertEqual(goal["amount"], expected)
                self.assertEqual([c["value"] for c in goal["constraints"]], [4 + expected, 6])
                if not expected:
                    self.rejected(reader.apply(PREVIEW, 7))
                    self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)

    def test_intervening_messages_invalidate_suggested_limits(self):
        for text in ("Cancel.", "New topic.", "Start over.", "Forget the red box.", RECORDS,
                     "What's the difference?", "How many bolts are in the red box?", "My nickname is Lee.",
                     "I added 1 bolt to the red box.", "Correction: the blue box has 20 bolts.",
                     "Write a short note.", FEASIBLE, "How many bolts should I move so red has 8?"):
            with self.subTest(text=text):
                reader = self.reader()
                reader.apply(CONFLICT, 3)
                reader.apply(text, 5)
                before = deepcopy(reader.facts)
                self.rejected(reader.apply(ACCEPT, 7))
                self.rejected(reader.apply(PREVIEW, 9))
                self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)

    def test_only_a_whole_user_reply_can_accept_a_revision(self):
        for text in ("Yes.", f"“{ACCEPT}”", f"Translate '{ACCEPT}'", "He said use the suggested limits.",
                     ACCEPT + " Forget the red box.", ACCEPT + " The red box now has 95 bolts.",
                     "Use the suggested limits and preview this plan.", "Use the suggested limits except for red."):
            with self.subTest(text=text):
                reader = self.reader()
                reader.apply(CONFLICT, 3)
                before = deepcopy(reader.facts)
                self.rejected(reader.apply(text, 5))
                self.rejected(reader.apply(PREVIEW, 7))
                self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)

    def test_assistant_cannot_accept_override_or_preview_limits(self):
        reader = Memory()
        self.rejected(reader.replay(turns(SETUP, "OK.", CONFLICT, ACCEPT, PREVIEW)))
        self.assertIsNone(reader.scenario)
        fake = ACCEPT + " Move 95 bolts from the green box to the red box."
        answer, audit = self.local(THREE, fake, CONFLICT, fake, ACCEPT, fake, PREVIEW)
        self.assertEqual(audit["hypothetical"]["amount"], 3)
        self.assertNotRegex(answer + json.dumps(audit), r"green box|95")

    def test_an_incomplete_request_cannot_plan_for_just_the_supported_clauses(self):
        for tail in ("blue has at least -1", "blue has at most 1.5", "blue has exactly 6 nuts",
                     "blue has about 6", "blue has at least", "blue has fewer than 6 or red has 9",
                     "blue has at least 5 and gold has at most 20", "blue has at least 5 and move 2 more",
                     "blue has at least 5 if I can move at most 2 nuts",
                     "blue has at least 5 if I can move at most -1 bolts",
                     "blue has at least 5 and " + " and ".join(["red has at most 9"] * 5)):
            with self.subTest(tail=tail):
                reader = self.reader(THREE)
                reader.apply(CONFLICT, 3)
                before = deepcopy(reader.facts)
                self.rejected(reader.apply(REQUEST + "red has at least 7 and " + tail + "?", 5))
                self.rejected(reader.apply(ACCEPT, 7))
                self.rejected(reader.apply(PREVIEW, 9))
                self.assertEqual(reader.facts, before)
                self.assertIsNone(reader.scenario)

    def test_uncertain_or_missing_counts_never_become_a_constraint_conflict(self):
        for update in ("The blue box has 3 bolts.", "The blue box has about 8 bolts.",
                       "Forget the blue box.", "I removed 10 bolts from the blue box."):
            with self.subTest(update=update):
                reader = self.reader()
                reader.apply(update, 3)
                before = deepcopy(reader.facts)
                self.rejected(reader.apply(CONFLICT, 5))
                self.rejected(reader.apply(ACCEPT, 7))
                self.assertEqual(reader.facts, before)
        self.rejected(self.reader("The red box has 4 bolts.").apply(CONFLICT, 3))

    def test_ambiguous_names_and_unselected_places_cannot_supply_an_implicit_pair(self):
        self.rejected(self.reader(SETUP + " The red bin has 6 bolts.").apply(FEASIBLE, 3))
        reader = self.reader(THREE)
        single = REQUEST + "red has at least 7 and red has at most 8?"
        self.rejected(reader.apply(single, 3))
        reader.apply("How many bolts are in both boxes?", 5)
        reader.apply("Red and blue.", 7)
        answer, audit = reader.apply(single, 9)
        self.assertEqual(audit["goal"]["amount"], 3)
        self.assertNotRegex(answer + json.dumps(audit), r"green box|95")

    def test_conflict_and_revision_preserve_existing_scenario_until_explicit_preview(self):
        reader = self.reader(THREE)
        before = deepcopy(reader.facts)
        reader.apply(SCENARIO, 3)
        _, audit = reader.apply(CONFLICT, 5)
        self.assertEqual(audit["goal"]["status"], "conflict")
        self.assertEqual({r["place"]: r["value"] for r in audit["goal"]["inputs"]},
                         {"blue box": 7, "red box": 6})
        _, revised = reader.apply(ACCEPT, 7)
        self.assertEqual(revised["goal"]["amount"], 1)
        for reply in (audit, revised):
            self.readonly(reply)
            self.assertEqual([s["turn"] for s in reply["hypothetical"]["steps"]], [3])
        _, preview = reader.apply(PREVIEW, 9)
        self.assertEqual([s["turn"] for s in preview["hypothetical"]["steps"]], [3, 9])
        _, undo = reader.apply("Undo the last step.", 11)
        self.assertEqual([row["after"] for row in undo["hypothetical"]["changes"]], [7, 6])
        self.assertEqual(reader.facts, before)

    def test_incompatible_goal_cannot_replace_a_scenario_or_reuse_a_suggestion(self):
        reader = self.reader(THREE)
        reader.apply(SCENARIO, 3)
        reader.apply(CONFLICT, 5)
        self.rejected(reader.apply(REQUEST + "red has at least 6 and green has at most 20?", 7))
        self.rejected(reader.apply(ACCEPT, 9))
        self.rejected(reader.apply(PREVIEW, 11))
        _, audit = reader.apply("What's the difference?", 13)
        self.assertEqual(audit["calculation"], "7 − 6 = 1")
        self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], [3])

    def test_unnamed_saved_container_is_not_a_source_for_a_range(self):
        reader = Memory(decode([*SAVED, *DECOYS]))
        reader.apply("The red box has 4 bolts.", 1)
        result = reader.apply(REQUEST + "red has at least 7 and red has at most 8?", 3)
        self.rejected(result)
        self.assertNotRegex(json.dumps(result), PRIVATE + "|blue box")

    def test_replay_recomputes_adjustments_from_current_chat_and_profile(self):
        history = ("The red box has 2308 bolts.", "OK.", NAMED, "Lower red to 4499.", ACCEPT)
        for blue, red in (("7191", 4499), ("8001", 5309)):
            with self.subTest(blue=blue):
                saved = decode([dict(label=BLUE, value=blue), *DECOYS])
                original = deepcopy(saved)
                answer, audit = self.local(*history, saved=saved)
                self.assertEqual(audit["saved_sources"], [BLUE])
                self.assertEqual(audit["source_turns"], [1])
                self.assertEqual(audit["goal"]["amount"], red - 2308)
                self.assertEqual({r["place"]: r["after"] for r in audit["goal"]["changes"]},
                                 {"red box": red, "blue box": 5000})
                self.assertNotRegex(answer + json.dumps(audit), UNRELATED)
                self.assertEqual(saved, original)
        # The original request is now feasible. Do not accept the old suggestion.
        for saved in ((), decode([dict(label=BLUE, value="9000")])):
            reader = Memory(saved)
            self.rejected(reader.replay(turns(*history)))
            self.rejected(reader.apply(PREVIEW, 7))
            self.assertIsNone(reader.scenario)

    def test_model_draft_excludes_old_conflicts_and_revisions_after_profile_deletion(self):
        transcript = turns(NAMED, "Only 9499 bolts. Reduce red by 1501 to 4499.", ACCEPT,
                           "Move 2191 bolts from blue.", PREVIEW, "Red 4499 and blue 5000.",
                           "And together?", "9499 bolts.", RECORDS, "Red 2308 and blue 7191.",
                           "Write a short note about my inventory.")
        for saved in (decode([*SAVED, *DECOYS]), ()):
            with self.subTest(saved=bool(saved)):
                writer = PromptRecorder()
                answer = StandaloneREI(lambda: writer).answer(transcript, mode="adaptive", saved_facts=saved)
                self.assertTrue(writer.prompts)
                self.assertNotRegex(json.dumps([writer.prompts, answer["audit"]]), PRIVATE)
