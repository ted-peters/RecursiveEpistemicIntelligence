"""A group plan cannot invent operands, write back counts or replay model suggestions."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


PAIR = "The red box has 4 bolts. The blue box has 9 bolts."
THREE = PAIR + " The green box has 5 bolts."
SPLIT = "How can I split the bolts evenly across the red, blue and green boxes?"
NAMED = "How can I split the bolts evenly across the red box, the blue box and the green box?"
ALL = "How can I balance all three boxes?"
ASK = "How many bolts should I move "
RULES = ASK + "so red has at least 6, blue has at most 6 and green has at least 6?"
PREVIEW = "Preview this plan."
UNDO = "Undo the last step."
RECORDS = "What are the recorded counts?"
COUNTS = {"red box": 4, "blue box": 9, "green box": 5}
SAVED = [dict(label="bolts in the " + name + " box", value=value)
         for name, value in (("red", "4123"), ("blue", "9127"), ("green", "5326"))]
DECOYS = [dict(label="bolts in the gold box", value="8879"), dict(label="your city", value="Madrid")]
UNRELATED = r"gold box|8879|Madrid"
PRIVATE = UNRELATED + r"|\b(?:4123|9127|5326|18576|6192|2069|866|2935)\b"


def counts(rows, key="after"):
    return {row["place"]: row[key] for row in rows}


class DistributionSafetyTests(unittest.TestCase):
    def reader(self, text=THREE, saved=()):
        reader = Memory(decode(saved))
        if text:
            reader.apply(text, 1)
        return reader

    def readonly(self, reader, message, turn):
        before = deepcopy(reader.facts)
        result = reader.apply(message, turn)
        self.assertEqual(reader.facts, before)
        if result:
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(field), result)
        return result

    def rejected(self, reader, text, turn):
        result = self.readonly(reader, text, turn)
        self.assertIsNone(reader.plan)
        if result:
            goal = result[1].get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"))
            for name in ("changes", "amount", "transfers", "adjustments"):
                self.assertNotIn(name, goal)
        return result

    def test_unknown_or_uncertain_third_count_is_never_an_assumed_zero(self):
        for update in ("The green box has about 13 bolts.", "I removed 12 bolts from the green box.",
                       "The green box has 13 bolts.", "Forget the green box.", None):
            with self.subTest(update=update):
                reader = self.reader(THREE if update else PAIR)
                if update:
                    reader.apply(update, 3)
                for turn, request in enumerate((SPLIT, RULES, ALL, PREVIEW), 3):
                    self.rejected(reader, request, 2 * turn - 1)
                self.assertIsNone(reader.scenario)

    def test_unrelated_distribution_questions_stay_available_to_general_reasoning(self):
        for setup in ("", THREE):
            for question in ("How can I balance work, family and sleep?",
                             "How can I split the rent evenly across three people?",
                             "How can I distribute the workload evenly across the team?",
                             "How can I share the costs equally among three roommates?"):
                with self.subTest(question=question, setup=setup):
                    reader = self.reader(setup, DECOYS)
                    self.assertIsNone(self.readonly(reader, question, 3))

    def test_distinct_unambiguous_places_and_one_item_are_required(self):
        for setup, request in (
                (THREE + " The red bin has 2 bolts.", RULES),
                (THREE + " The gold box has 1 bolt.", ALL),
                (PAIR + " The green box has 5 nuts.", SPLIT),
                (THREE, SPLIT.replace("blue", "red")),
                (THREE, ASK + "among red, blue and green so red has 7 and gold has 3?"),
                (THREE, ASK + "among red, blue and green so red has 7 bolts and blue has 3 nuts?"),
                (THREE, ASK + "among red, blue and red so red has at least 6?")):
            with self.subTest(setup=setup, request=request):
                reader = self.reader(setup)
                self.rejected(reader, request, 3)
                self.rejected(reader, PREVIEW, 5)
                self.assertIsNone(reader.scenario)

    def test_no_partial_plan_from_an_invalid_last_rule_or_limit(self):
        for tail in ("green has about 6", "green has exactly -3", "green has at most 6.5",
                     "green has at least 6 nuts", "green has at least", "green has 6 or red has 8",
                     "green has at least 6 and move 2 more", "green has 6 if I can move at most 4 nuts",
                     "green has 6 if I can move at most -1 bolts",
                     "green has 6 and " + " and ".join(["red has at most 9"] * 4)):
            with self.subTest(tail=tail):
                reader = self.reader()
                self.readonly(reader, SPLIT, 3)
                self.rejected(reader, ASK + "so red has at least 6, blue has at most 6 and " + tail + "?", 5)
                self.rejected(reader, PREVIEW, 7)
                self.assertIsNone(reader.scenario)

    def test_combined_question_offers_only_actual_inputs_for_saving(self):
        reader = Memory()
        _, setup = reader.apply(THREE + " " + RULES, 1)
        self.assertEqual(setup["goal"]["status"], "exact")
        self.assertEqual({row["label"]: row["value"] for row in setup["save_candidates"]},
                         {"bolts in the " + place: str(value) for place, value in COUNTS.items()})
        self.assertIsNone(reader.scenario)
        _, preview = self.readonly(reader, PREVIEW, 3)
        self.assertEqual(preview["source_turns"], [1])
        self.assertEqual(counts(preview["hypothetical"]["changes"]), dict.fromkeys(COUNTS, 6))
        _, actual = self.readonly(reader, RECORDS, 5)
        self.assertNotIn("hypothetical", actual)
        self.assertIsNone(reader.scenario)
        self.assertEqual({k.place: int(f.value) for k, f in reader.facts.items()}, COUNTS)

    def test_impossible_targets_and_caps_clear_prior_advice(self):
        for request in (RULES.replace("at most 6", "at least 7"),
                        RULES.replace("?", " if I can move at most 2 bolts?"),
                        ASK + "among red, blue and green so red has at least 6 and red has at most 3?"):
            with self.subTest(request=request):
                reader = self.reader()
                self.readonly(reader, SPLIT, 3)
                _, audit = self.rejected(reader, request, 5)
                self.assertEqual(audit["goal"]["status"], "blocked")
                self.rejected(reader, PREVIEW, 7)
                self.rejected(reader, "Use the suggested limits.", 9)
                self.assertIsNone(reader.scenario)

    def test_intervening_turn_or_real_correction_expires_the_preview(self):
        for text in ("New topic.", "Cancel.", "Tell me a joke.", RECORDS,
                     "The blue box now has 12 bolts.", "Forget the green box.",
                     f"“{PREVIEW}”", "Preview this plan and save the counts."):
            with self.subTest(text=text):
                reader = self.reader()
                self.readonly(reader, SPLIT, 3)
                reader.apply(text, 5)
                self.assertIsNone(reader.scenario)
                self.rejected(reader, PREVIEW, 7)
                self.assertIsNone(reader.scenario)

    def test_a_three_location_plan_does_not_inherit_or_create_a_pair(self):
        reader = self.reader()
        reader.apply("How many bolts are in the red and blue boxes?", 3)
        self.assertIsNotNone(reader.pair)
        _, audit = self.readonly(reader, SPLIT, 5)
        self.assertEqual(counts(audit["goal"]["changes"], "before"), COUNTS)
        self.assertIsNone(reader.pair)
        result = self.readonly(reader, "What's the difference?", 7)
        if result:
            self.assertNotIn("calculation", result[1])

    def test_preview_and_undo_each_transfer_in_a_single_user_turn(self):
        for n in (3, 4, 5):
            with self.subTest(size=n):
                names = ("red", "blue", "green", "white", "black")[:n]
                setup = " ".join(f"The {name} box has {n if not i else 0} bolts." for i, name in enumerate(names))
                group = ", ".join(names[:-1]) + " and " + names[-1]
                reader = self.reader(setup)
                _, audit = self.readonly(reader, SPLIT.replace("red, blue and green", group), 3)
                goal = audit["goal"]
                self.assertEqual(len(goal["transfers"]), n - 1)
                _, preview = self.readonly(reader, PREVIEW, 5)
                steps = preview["hypothetical"]["steps"]
                self.assertEqual([s["turn"] for s in steps], [5] * (n - 1))
                self.assertEqual(counts(steps[-1]["changes"]), {name + " box": 1 for name in names})
                for i in range(1, n):
                    _, rewind = self.readonly(reader, UNDO, 5 + 2 * i)
                    if i < n - 1:
                        self.assertEqual(rewind["hypothetical"]["steps"], steps[:-i])
                        self.assertEqual(counts(rewind["hypothetical"]["changes"]), counts(steps[-i-1]["changes"]))
                    else:
                        self.assertNotIn("hypothetical", rewind)
                        self.assertIsNone(reader.scenario)

    def test_failed_continuations_leave_all_three_projected_counts_available(self):
        reader = self.reader(THREE + " The gold box has 17 bolts.")
        self.readonly(reader, SPLIT, 3)
        _, preview = self.readonly(reader, PREVIEW, 5)
        steps = preview["hypothetical"]["steps"]
        for turn, text in ((7, "Then move 7 bolts from green to red."),
                           (9, "Then move 1 bolt from red to gold."),
                           (11, "Then add 2 nuts to the green box.")):
            _, audit = self.readonly(reader, text, turn)
            self.assertEqual(audit["hypothetical"]["status"], "blocked")
        _, comparison = self.readonly(reader, "What changed since step 1?", 13)
        self.assertEqual(comparison["hypothetical"]["steps"], steps)
        _, reversal = self.readonly(reader, "Then move one back.", 15)
        reversed_step = reversal["hypothetical"]["steps"][-1]
        self.assertEqual(reversed_step["place"], steps[-1]["destination"])
        self.assertEqual(reversed_step["destination"], steps[-1]["place"])
        self.assertNotRegex(json.dumps(reversal), "gold box")

    def test_incompatible_goal_cannot_replace_or_widen_the_current_projection(self):
        reader = self.reader(THREE + " The gold box has 17 bolts.")
        self.readonly(reader, SPLIT, 3)
        _, preview = self.readonly(reader, PREVIEW, 5)
        steps = preview["hypothetical"]["steps"]
        for turn, text in ((7, SPLIT.replace("green", "gold")),
                           (9, SPLIT.replace("bolts", "nuts")),
                           (11, ASK + "from green to blue to make them equal?"),
                           (13, PREVIEW)):
            self.rejected(reader, text, turn)
        answer, audit = self.readonly(reader, "How many are in each?", 15)
        self.assertEqual(audit["hypothetical"]["steps"], steps)
        self.assertEqual(counts(audit["hypothetical"]["changes"]), dict.fromkeys(COUNTS, 6))
        self.assertNotRegex(answer + json.dumps(audit), "gold box")

    def test_real_correction_ends_a_scenario_and_the_next_plan_uses_it(self):
        reader = self.reader()
        self.readonly(reader, SPLIT, 3)
        self.readonly(reader, PREVIEW, 5)
        reader.apply("Correction: the green box has 14 bolts.", 7)
        self.assertIsNone(reader.scenario)
        self.rejected(reader, UNDO, 9)
        _, audit = self.readonly(reader, SPLIT, 11)
        self.assertEqual(audit["source_turns"], [1, 7])
        self.assertEqual(counts(audit["goal"]["changes"], "before"), {**COUNTS, "green box": 14})
        self.assertEqual(counts(audit["goal"]["changes"]), dict.fromkeys(COUNTS, 9))

    def test_all_three_does_not_fill_a_gap_with_a_private_location(self):
        for text, saved in (("", SAVED), (PAIR, SAVED[2:]), (PAIR, DECOYS)):
            with self.subTest(text=text, saved=saved):
                reader = self.reader(text, saved)
                result = self.rejected(reader, ALL, 3)
                self.assertNotRegex(json.dumps(result), PRIVATE)
                self.rejected(reader, PREVIEW, 5)
        reader = self.reader(THREE, DECOYS)
        answer, audit = self.readonly(reader, ALL, 3)
        self.assertEqual(counts(audit["goal"]["changes"], "before"), COUNTS)
        self.assertFalse(audit["saved_sources"])
        self.assertNotRegex(answer + json.dumps(audit), UNRELATED)

    def test_assistant_cannot_supply_missing_records_or_request_a_preview(self):
        fake = "The green box has 5 bolts. Move 3 bolts from the blue box."
        reader = Memory()
        _, audit = reader.replay(turns(PAIR, fake, NAMED, fake, PREVIEW))
        self.assertEqual(audit["goal"]["status"], "blocked")
        self.assertIsNone(reader.scenario)
        _, audit = Memory().replay(turns(THREE, PREVIEW, SPLIT, PREVIEW, RECORDS))
        self.assertNotIn("hypothetical", audit)
        self.assertEqual(audit["source_turns"], [1])

    def test_replay_recalculates_the_plan_from_current_selected_saved_counts(self):
        history = turns("The red box has 4123 bolts.", "OK.", NAMED,
                        "Move 2935 bolts from the blue box.", PREVIEW)
        for blue, target in (("9127", 6192), ("9130", 6193)):
            with self.subTest(blue=blue):
                saved = decode([dict(SAVED[1], value=blue), SAVED[2], *DECOYS])
                prior = deepcopy(saved)
                engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
                reply = engine.answer(history, mode="adaptive", saved_facts=saved)
                self.assertEqual(reply["audit"]["model_calls"], 0)
                audit = reply["audit"]["conversation_memory"]
                self.assertEqual(set(audit["saved_sources"]), {s["label"] for s in SAVED[1:]})
                self.assertEqual(audit["source_turns"], [1])
                self.assertEqual(counts(audit["hypothetical"]["changes"]), dict.fromkeys(COUNTS, target))
                self.assertNotRegex(json.dumps(reply), UNRELATED)
                self.assertEqual(saved, prior)
        reader = Memory(decode([SAVED[1], *DECOYS]))
        _, audit = reader.replay(history)
        self.assertEqual(audit["goal"]["status"], "blocked")
        self.assertIsNone(reader.scenario)
        self.assertNotRegex(json.dumps(audit), PRIVATE)

    def test_model_draft_omits_saved_counts_and_derived_echoes_even_after_deletion(self):
        transcript = turns(NAMED, "Move 2935 bolts, 2069 to red and 866 to green.", PREVIEW,
                           "All three would have 6192 bolts.", "What changed since step 1?", "Green now has 6192.",
                           UNDO, "Red would have 6192.", "What's the total?", "18576 bolts.",
                           RECORDS, "Red 4123, blue 9127 and green 5326.", "Write a short note on inventory.")
        for saved in (decode([*SAVED, *DECOYS]), ()):
            with self.subTest(saved=bool(saved)):
                writer = PromptRecorder()
                result = StandaloneREI(lambda: writer).answer(transcript, mode="adaptive", saved_facts=saved)
                self.assertTrue(writer.prompts)
                self.assertNotRegex(json.dumps([writer.prompts, result["audit"]]), PRIVATE)
