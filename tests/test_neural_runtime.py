"""Neural work requires an explicit Independent request and never supplies a fact."""
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from rei0 import neural, neural_examples
from rei0.local_ai import StandaloneREI, LocalAIError
from test_answer_source import turns


class NeuralRuntimeTests(unittest.TestCase):
    def setUp(self):
        provider = Mock(side_effect=AssertionError("Unexpected language provider"))
        self.engine = StandaloneREI(provider)
        self.addCleanup(provider.assert_not_called)
        self.history = []

    def ask(self, text):
        self.history.append(dict(role="user", content=text))
        original = deepcopy(self.history)
        result = self.engine.answer(self.history, mode="independent")
        self.assertEqual(self.history, original)
        audit = result["audit"]
        self.assertEqual(audit["model_calls"], 0)
        self.assertIsNone(result["model"])
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.history.append(dict(role="assistant", content=result["answer"]))
        return result["answer"], audit

    def test_chat_and_assistant_replies_cannot_supply_training_samples(self):
        self.history = turns("Private note.", "/neural train")
        with patch.object(neural, "fit", wraps=neural.fit) as fit:
            self.assertEqual(self.ask("/neural test")[1]["neural"]["status"], "needs_training")
            self.assertEqual(self.ask("/neural")[1]["neural"]["status"], "help")
            fit.assert_not_called()
            detail = self.ask("/NEURAL  TRAIN")[1]["neural"]
            detail["training"]["correct"] = -1
            self.history[-1]["content"] = "/neural reset"
            again = self.ask("/neural test")[1]["neural"]
            self.assertEqual(again["training"]["correct"], 152)
            fit.assert_called_once_with(neural_examples.examples())

    def test_ordinary_conversation_never_fits_or_predicts(self):
        with patch.object(neural, "fit", side_effect=AssertionError), \
                patch.object(neural.Network, "predict", side_effect=AssertionError):
            self.assertEqual(self.ask("14 + 9")[0], "23")
            self.assertNotIn("neural", self.ask("combine 14 with 9")[1])
            self.assertNotIn("neural", self.ask("/neuralish train")[1])
            self.assertEqual(self.ask("/neural train now")[1]["neural"]["status"], "needs_training")

    def test_neural_prediction_cannot_supply_arithmetic_or_a_rewrite(self):
        self.ask("/neural train")
        self.assertEqual(self.ask("17 + 1")[0], "18")
        self.assertEqual(self.ask("/neural combine 14 with 9")[1]["neural"]["value"], "23")
        self.assertEqual(self.ask("Explain that.")[1]["independent"]["status"], "needs_input")
        value, audit = self.ask("Double that.")
        self.assertEqual(value, "36")
        self.assertEqual(audit["calculation"]["source_answer_turn"], 4)

    def test_nested_commands_do_not_teach_or_change_facts(self):
        self.ask("/teach huddle = meeting")
        self.ask("The meeting is in Orchid.")
        self.ask("/neural train")
        for arg in ("/teach zoo = workshop", "/forget huddle", "The meeting is in Pine.", "/origin Orchid"):
            self.assertEqual(self.ask("/neural " + arg)[1]["neural"]["status"], "abstained")
        self.assertNotIn("zoo", self.ask("/vocabulary")[0])
        self.assertIn("Orchid", self.ask("Where is the huddle?")[0])
        self.assertEqual(self.ask("/practice huddle")[1]["experiment"]["status"], "passed")

    def test_no_model_mode_can_receive_commands_or_experiment_history(self):
        for mode in ("adaptive", "rei", "direct"):
            for messages in (turns("/neural train"), turns("/NEURAL test", "result", "continue")):
                with self.assertRaisesRegex(LocalAIError, "Independent mode"):
                    self.engine.answer(messages, mode=mode)

    def test_rebuild_after_restart_requires_an_active_transcript(self):
        first = self.ask("/neural train")[1]["neural"]
        saved = self.history.copy()
        self.ask("/neural reset")
        with patch.object(neural, "fit", wraps=neural.fit) as fit:
            self.assertEqual(self.ask("/neural test")[1]["neural"]["status"], "needs_training")
            fit.assert_not_called()
            self.history = saved
            second = self.ask("/neural test")[1]["neural"]
            fit.assert_called_once()
        self.assertEqual(first["evaluation"], second["evaluation"])
        self.assertEqual(first["training"], second["training"])
