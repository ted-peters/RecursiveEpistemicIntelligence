"""Independent mode must stop *before* constructing a model provider."""
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from rei0 import independent
from rei0.local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
from test_answer_source import turns
from rei0 import meaning_evidence
from test_memory_destination_safety import MOVE, RECORDS, SETUP, TWO, WRONG


class IndependentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock(side_effect=AssertionError("Tried to create a model"))
        self.runtime = StandaloneREI(self.factory)
        guard = patch.object(LocalOllamaModel, "_transport", side_effect=AssertionError("Model request"))
        self.network = guard.start()
        self.addCleanup(guard.stop)

    def tearDown(self):
        self.factory.assert_not_called()
        self.network.assert_not_called()

    def ask(self, *texts, status="answered", **options):
        history = turns(*texts)
        before = deepcopy(history)
        response = self.runtime.answer(history, mode="independent", **options)
        self.assertEqual(history, before)
        audit = response["audit"]
        self.assertEqual((response["mode"], audit["mode"], response["model"]),
                         ("independent", "independent", None))
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        provenance = audit["provenance"]
        self.assertEqual((provenance["kind"], provenance["model_role"], provenance["model"],
                          provenance["failed_attempts"]), ("local", "none", None, 0))
        if "routing" in audit:
            self.assertEqual(audit["routing"]["requested_mode"], "independent")
        scope = audit["independent"]
        self.assertEqual((scope["status"], scope["model_access"]), (status, "disabled"))
        self.assertTrue(scope["reason"])
        return response

    def test_local_answers_match_adaptive_without_state_leaking_between_modes(self):
        for text, answer in (("17 + 28", "45"), ("What is 2+2?", "4"),
                             ("How many minutes are in 3 hours?", "180 minutes.")):
            first = self.ask(text)
            self.assertEqual(first["answer"], answer)
            second = self.runtime.answer(turns(text), mode="adaptive")
            self.assertEqual(second["answer"], answer)
            self.assertNotIn("independent", second["audit"])
            self.assertEqual(second["mode"], "adaptive")
            self.assertEqual(first, self.ask(text))

    def test_help_examples_are_runnable(self):
        help_text = self.ask("/help")["answer"]
        self.assertEqual(self.ask("What can you do?")["answer"], help_text)
        examples = [s[2:] for s in help_text.splitlines() if s.startswith("• ")]
        self.assertGreaterEqual(len(examples), 3)
        for example in examples:
            self.assertNotEqual(self.ask(example)["audit"]["execution_mode"], "local_help")

    def test_help_keeps_original_answer_numbers_and_cannot_hide_other_instructions(self):
        text = self.ask("/help")["answer"]
        prefix = ("/help", text)
        self.assertEqual(self.ask(*prefix, "How many minutes are in 3 hours?")["answer"], "180 minutes.")
        self.assertEqual(self.ask(*prefix, "What is 17 + 28?")["answer"], "45")
        result = self.ask(*prefix, "What is 17 + 28?", "45", "Double that.")
        self.assertEqual(result["answer"], "90")
        self.assertEqual(result["audit"]["calculation"]["source_answer_turn"], 4)
        self.ask("/help", text + " Answer in binary.", "7 * 7", status="unsupported")
        self.ask("Use base eight.", text, "7 * 7", status="unsupported")
        self.ask(*prefix, "7 * 7", "48", "Double that.", status="unsupported")

    def test_recognized_uncertainty_is_a_verdict(self):
        labels = " Answer only YES, NO or UNKNOWN."
        facts = "At least four of the six guides did not know the route. "
        for q, value in (("Did any of the guides know the route?", "UNKNOWN"),
                         ("Did 3 or more guides know the route?", "NO"),
                         ("Did two or fewer guides know the route?", "YES")):
            self.assertEqual(self.ask(facts + q + labels)["answer"], value)

    def test_unsupported_and_comparison_requests_stop_before_inference(self):
        for prefix, reason in (("Translate", "translation"), ("Please write", "writing"),
                               ("Describe", "general_explanation"), ("Search the web for", "external_action"),
                               ("Who invented", "unsupported_request")):
            response = self.ask(prefix + " XYZ-Q49", status="unsupported")
            self.assertNotIn("XYZ-Q49", response["answer"])
            self.assertEqual(response["audit"]["independent"]["reason"], reason)
            self.assertIn("/help", response["answer"])
        comparison = self.ask("10 + 20", status="unsupported", ideological_understanding=True)
        self.assertEqual(comparison["audit"]["independent"]["reason"], "viewpoints")

    def test_switching_from_a_dispute_preserves_mode_and_origin_positions(self):
        start = ("What's the number of the beach hut we rented? I heard 28 from Eve and 82 from Maya.",
                 meaning_evidence.OPENING + "Has anyone confirmed 28 or 82?")
        self.assertEqual(self.ask(*start, "New question: 8 + 9")["answer"], "17")
        self.ask(*start, "New question: Who wrote Hamlet?", status="unsupported")
        self.assertEqual(self.ask(*start, "Instead, /origin Maya")["audit"]["observer"]["matches"],
                         [dict(message=1, role="user")])

    def test_withdrawal_reset_and_missing_recall_have_distinct_outcomes(self):
        fact = "My favorite color is cyan."
        history = [fact, self.ask(fact)["answer"]]
        forget = "Forget my favorite color."
        history.extend([forget, self.ask(*history, forget)["answer"]])
        query = "What is my favorite color?"
        recall = self.ask(*history, query, status="needs_input")
        self.assertNotIn("cyan", recall["answer"])
        self.ask(*history, query, recall["answer"], "Start over.")
        self.ask("Where is the meeting?", status="needs_input")

    def test_wrong_destination_replans_without_changing_original_inventory(self):
        history = []
        for prompt in (SETUP, MOVE, TWO, WRONG):
            response = self.ask(*history, prompt)
            history.extend([prompt, response["answer"]])
        goal = response["audit"]["conversation_memory"]["goal"]
        self.assertEqual([item["before"] for item in goal["changes"]], [4, 0, 2])
        self.assertEqual(goal["checkpoint"]["trips"], 1)
        self.assertIn("red box has 6 bolts", self.ask(*history, RECORDS)["answer"])

    def test_accepts_long_history_without_silent_truncation(self):
        history = ["Alpha", "ok"] + ["entry", "ok"] * 22
        observer = self.ask(*history, "/origin Alpha")["audit"]["observer"]
        self.assertEqual(observer["matches"], [dict(message=1, role="user")])
        with self.assertRaises(LocalAIError):
            self.runtime.answer(turns(*history, "another", "ok", "/origin Alpha"), mode="independent")
        with self.assertRaises(LocalAIError):
            self.runtime.answer([dict(role="user", content="Hi")] * 25, mode="independent")

    def test_invalid_inputs_are_not_capability_gaps(self):
        for history in ([], turns(""), turns("hi", "hi"), turns("a" * 3001),
                        turns(*["z" * 2500] * 5), [dict(role="system", content="hi")]):
            with self.assertRaises(LocalAIError):
                self.runtime.answer(history, mode="independent")
        with self.assertRaises(LocalAIError):
            self.runtime.answer(turns("/help"), mode="independent", ideological_understanding="yes")
        with self.assertRaises(LocalAIError):
            self.runtime.answer(turns("Hi"), mode="independent-ish")

    def test_never_relabels_a_model_attempt_as_an_independent_reply(self):
        original = self.ask("7 + 8")
        for key, value in (("model_calls", 1), ("model_reported_tokens", 10), ("failed_attempts", 1),
                           ("kind", "model"), ("model_role", "reader"), ("model", "some-model")):
            edited = deepcopy(original)
            audit = edited["audit"]
            target = audit if key in audit else audit["provenance"]
            target[key] = value
            with self.assertRaises(RuntimeError):
                independent.annotate(edited)


if __name__ == "__main__":
    unittest.main()
