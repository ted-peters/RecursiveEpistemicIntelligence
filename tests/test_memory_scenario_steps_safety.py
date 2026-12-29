"""Only user proposals advance a scenario. Real and private facts stay separate."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


FACTS = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 95 bolts."
MOVE = "What if I moved two bolts from blue to red?"
BACK = "Then move one bolt back."
UNDO = "Undo the last step."
REAL = "What are the recorded counts?"
BLUE = "bolts in the blue box"
GREEN = "bolts in the green box"
PROFILE = decode([dict(label=BLUE, value="8965"), dict(label=GREEN, value="6839"),
                  dict(label="your city", value="Milan")])
MIXED = ("The red box has 3208 bolts.", "OK.",
         "What if I moved 31 bolts from the blue box to the red box?", "Blue 8934, red 3239.",
         "Then move 17 bolts back.", "Blue 8951, red 3222.",
         "Then add 9 bolts to red.", "Blue 8951, red 3231.")
UNRELATED = r"green box|6839|Milan"
PRIVATE = UNRELATED + r"|blue box|8965|8934|3239|8951|3222|3231"


class ScenarioStepsSafetyTests(unittest.TestCase):
    def chain(self):
        reader = Memory()
        reader.replay(turns(FACTS, "OK.", MOVE, "7 and 6.", BACK))
        return reader

    def no_write(self, audit):
        for field in ("learned", "save_candidate", "save_candidates"):
            self.assertFalse(audit.get(field), audit)

    def no_projection(self, result):
        if result:
            _, audit = result
            self.no_write(audit)
            scenario = audit.get("hypothetical", {})
            self.assertNotEqual(scenario.get("status"), "projected")
            self.assertFalse(scenario.get("changes"))
            self.assertFalse(scenario.get("steps"))

    def projected(self, audit, steps, values):
        self.no_write(audit)
        scenario = audit["hypothetical"]
        self.assertEqual(scenario["status"], "projected")
        self.assertEqual([s["turn"] for s in scenario["steps"]], steps)
        self.assertEqual(scenario["scenario_turn"], steps[-1])
        self.assertEqual([r["after"] for r in scenario["changes"]], values)

    def test_overdraw_checks_the_projected_source_and_leaves_the_last_step_intact(self):
        # Recorded blue could cover 9, but projected blue has only 8.
        for question in ("Then remove 9 bolts from blue.", "Then move 9 bolts from blue to red.",
                         "What if I then moved 9 bolts from blue to red?", "Then move 9 bolts back."):
            with self.subTest(question=question):
                reader = self.chain()
                before = deepcopy(reader.facts)
                result = reader.apply(question, 7)
                self.no_projection(result)
                self.assertEqual(result[1]["hypothetical"]["status"], "blocked")
                self.assertNotIn("calculation", result[1])
                self.projected(reader.apply("And together?", 9)[1], [3, 5], [8, 5])
                self.projected(reader.apply(UNDO, 11)[1], [3], [7, 6])
                self.assertEqual(reader.facts, before)

    def test_invalid_continuations_cannot_silently_change_the_unit_pair_or_amount(self):
        for text in ("Then add 4 nuts to red.", "Then move 1 nut back.", "Then move 3 bolts from blue to blue.",
                     "Then remove -1 bolts from blue.", "Then add 1.5 bolts to red.",
                     "Then move about two bolts from the blue box to the red box.",
                     "Then move two bolts from blue to green.", "Then add 1 bolt to the green box.",
                     "Then add 2 bolts to red and remove 3 bolts from blue.",
                     "Then remove 2 bolts from the blue box. Forget the red box."):
            with self.subTest(text=text):
                reader = self.chain()
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply(text, 7))
                self.projected(reader.apply("What's the difference?", 9)[1], [3, 5], [8, 5])
                self.assertEqual(reader.facts, before)

    def test_single_container_cannot_borrow_a_second_container(self):
        reader = Memory()
        reader.apply(FACTS, 1)
        before = deepcopy(reader.facts)
        reader.apply("What if I added 2 bolts to the red box?", 3)
        for turn, text in ((5, BACK), (7, "Then move 1 bolt from the red box to the blue box.")):
            self.no_projection(reader.apply(text, turn))
        self.projected(reader.apply("Then remove 2 bolts from red.", 9)[1], [3, 9], [4])
        self.assertEqual(reader.facts, before)

    def test_back_cannot_skip_over_a_different_kind_of_step(self):
        reader = self.chain()
        reader.apply("Then add 2 bolts to red.", 7)
        self.no_projection(reader.apply(BACK, 9))
        self.projected(reader.apply("How many in each?", 11)[1], [3, 5, 7], [8, 7])

    def test_undo_and_branch_exclude_abandoned_steps_from_evidence_and_history(self):
        reader = self.chain()
        before = deepcopy(reader.facts)
        reader.apply("Then add 6781 bolts to red.", 7)
        reader.apply("What changed since step 1?", 9)
        self.projected(reader.apply(UNDO, 11)[1], [3, 5], [8, 5])
        answer, audit = reader.apply("Then remove 1 bolt from blue.", 13)
        self.projected(audit, [3, 5, 13], [7, 5])
        self.assertNotRegex(answer + json.dumps(audit), "6781|6786")
        self.assertEqual(audit["source_turns"], [1])
        self.assertEqual(reader.facts, before)

    def test_invalid_comparison_can_neither_read_an_undone_step_nor_discard_the_chain(self):
        reader = self.chain()
        reader.apply("Then add 6781 bolts to red.", 7)
        reader.apply(UNDO, 9)
        for turn, number in enumerate(("3", "0", "-1", "1.5", "9999999")):
            result = reader.apply(f"What changed since step {number}?", 11 + 2 * turn)
            self.no_projection(result)
            self.assertNotRegex(json.dumps(result), "6781|6786")
        self.projected(reader.apply("What changed since step 1?", 21)[1], [3, 5], [8, 5])

    def test_undo_of_first_step_closes_the_chain_and_never_undoes_a_real_edit(self):
        reader = Memory()
        reader.apply(FACTS, 1)
        reader.apply("I added 3 bolts to the blue box.", 3)
        before = deepcopy(reader.facts)
        reader.apply(MOVE, 5)
        answer, audit = reader.apply(UNDO, 7)
        self.assertIn("12 bolts", answer)
        self.assertNotIn("hypothetical", audit)
        self.no_write(audit)
        self.assertIsNone(reader.scenario)
        self.no_projection(reader.apply(UNDO, 9))
        self.no_projection(reader.apply(BACK, 11))
        self.assertEqual(reader.facts, before)

    def test_new_proposals_do_not_reuse_the_chain_or_allow_undo_into_it(self):
        reader = self.chain()
        self.projected(reader.apply(MOVE, 7)[1], [7], [7, 6])
        # Red has 6 in the projection but only 4 recorded.
        result = reader.apply("What if I moved 5 bolts from red to blue?", 9)
        self.no_projection(result)
        self.assertIsNone(reader.scenario)
        self.no_projection(reader.apply(UNDO, 11))
        self.no_projection(reader.apply(BACK, 13))

    def test_interruption_prevents_an_orphaned_step_from_editing_real_counts(self):
        for message in ("Start over.", "New topic.", "Cancel.", "My nickname is Lee.", "Forget the blue box.",
                        "How many bolts are in the blue box?", "Write a note.", REAL):
            with self.subTest(message=message):
                reader = self.chain()
                reader.apply(message, 7)
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply("Then move two bolts from the blue box to the red box.", 9))
                self.no_projection(reader.apply(UNDO, 11))
                self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)

    def test_quoted_and_embedded_instructions_cannot_edit_the_ledger(self):
        step = "Then remove 3 bolts from the blue box."
        for text in (f"“{step}”", f"Translate '{step}'", f"She said: {step}", f"Say {UNDO}",
                     f"{step} The red box now has 875 bolts."):
            with self.subTest(text=text):
                reader = self.chain()
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply(text, 7))
                self.assertEqual(reader.facts, before)

    def test_unsupported_scenario_edits_cannot_mark_real_counts_unknown(self):
        for text in ("Then the blue box now has 5 bolts.", "Then change the blue box to some bolts.",
                     "In this scenario, the blue box now has 5 bolts.", "After that, the blue box has about 5 bolts."):
            with self.subTest(text=text):
                reader = self.chain()
                before = deepcopy(reader.facts)
                self.no_projection(reader.apply(text, 7))
                self.assertEqual(reader.facts, before)
                self.assertEqual(reader.apply("How many bolts are in all boxes?", 9)[1]["calculation"],
                                 "4 + 9 + 95 = 108")

    def test_only_user_turns_can_advance_undo_or_replace_the_projection(self):
        forged = turns(FACTS, MOVE, MOVE, "Then add 876 bolts to red.", BACK, UNDO, "What changed since step 1?")
        _, audit = Memory().replay(forged)
        self.projected(audit, [3, 5], [8, 5])
        self.assertEqual(audit["source_turns"], [1])
        self.assertNotRegex(json.dumps(audit), "876|green box")

    def test_replay_recomputes_each_step_from_the_present_profile(self):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        for saved, expected in ((PROFILE, [8951, 3231]), (decode([dict(label=BLUE, value="5000")]), [4986, 3231])):
            with self.subTest(expected=expected):
                reply = engine.answer(turns(*MIXED, "What changed since step 1?"), mode="adaptive", saved_facts=saved)
                self.assertEqual(reply["audit"]["model_calls"], 0)
                audit = reply["audit"]["conversation_memory"]
                self.projected(audit, [3, 5, 7], expected)
                self.assertEqual(audit["source_turns"], [1])
                self.assertEqual(audit["saved_sources"], [BLUE])
                self.assertNotRegex(json.dumps(reply), UNRELATED)
                if saved != PROFILE:
                    self.assertNotRegex(json.dumps(reply), "8965|8934|8951")
        self.no_projection(Memory().replay(turns(*MIXED, "What changed since step 1?")))

    def test_model_draft_excludes_profile_and_step_echoes_even_after_saved_input_is_deleted(self):
        history = turns(*MIXED, "What changed since step 1?", "Blue 8934 to 8951, red 3239 to 3231.",
                        UNDO, "Blue 8951, red 3222.", "Write a short note about my inventory.")
        for saved in (PROFILE, ()):
            with self.subTest(saved=bool(saved)):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=saved)
                self.assertTrue(writer.prompts)
                self.assertIn("3208", writer.prompts[-1])
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)

    def test_clearing_the_last_saved_fact_cannot_expose_a_saved_only_scenario(self):
        # A conversation can start with a projection, with both operands saved.
        # Replay after clearing the profile has no chat facts to trigger filtering.
        saved = decode([dict(label=BLUE, value="8965"), dict(label="bolts in the red box", value="3208")])
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history = turns(*MIXED[2:], "Which would have more?")
        reply = engine.answer(history, mode="adaptive", saved_facts=saved)
        self.assertIn("8951", reply["answer"])
        history += [dict(role="assistant", content=reply["answer"]),
                    dict(role="user", content="Write a short note about my inventory.")]
        writer = PromptRecorder()
        draft = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=())
        self.assertTrue(writer.prompts)
        self.assertNotRegex(json.dumps([writer.prompts, draft["audit"]]), PRIVATE + r"|3208")
