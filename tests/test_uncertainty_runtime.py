"""Check opt-in scope, report immutability and explicit follow-up decisions."""
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from rei0 import neural_chat, uncertainty, uncertainty_review
from rei0.local_ai import StandaloneREI
from test_answer_source import turns


class LearningRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provider = Mock(side_effect=AssertionError("Provider requested"))
        cls.engine = StandaloneREI(cls.provider)

    def setUp(self):
        self.history = turns("/neural train", "Trained")

    def send(self, arg, status):
        self.history.append(dict(role="user", content="/neural " + arg))
        before = deepcopy(self.history)
        reply = self.engine.answer(self.history, mode="independent")
        self.assertEqual(before, self.history)
        self.history.append(dict(role="assistant", content=reply["answer"]))
        self.provider.assert_not_called()
        self.assertEqual(reply["audit"]["model_calls"], 0)
        detail = reply["audit"]["neural"]
        self.assertEqual(detail["status"], status)
        return detail

    def test_chat_activation_cannot_come_from_cache_or_assistant(self):
        report = self.send("learn", "evaluated")
        self.assertFalse(report["candidate_ready"])
        self.send("compare", "needs_improvement")
        self.history = turns("Hello", "/neural train")
        self.send("learn", "needs_training")
        self.send("learn: What number is 4 less than 30?", "needs_training")
        self.send("train", "trained")
        self.send("reset", "reset")
        self.send("learn", "needs_training")

    def test_report_cannot_poison_the_cache_or_train_on_chat(self):
        self.history.extend(turns("Learn my rule for 85 and 98", "85 + 98 always"))
        report = self.send("learn", "evaluated")
        snapshot = deepcopy(report)
        report["training"]["correct"] = -1
        report["diagnoses"][0]["examples"][0]["prompt"] = "poison"
        report["evaluation"]["rows"].clear()
        with patch.object(uncertainty, "train", side_effect=AssertionError):
            again = self.send("learn", "evaluated")
        self.assertEqual(snapshot, again)
        self.assertNotIn("85 + 98 always", str(again))

    def test_single_question_skips_review_and_leaves_parent_unchanged(self):
        with patch.object(uncertainty_review, "review", side_effect=AssertionError):
            q = ": What number is 12 less than 75?"
            before = self.send("adapt" + q, "checked")
            self.assertFalse(before["expression"])
            current = self.send("learn" + q, "checked")
            self.assertEqual((current["expression"], current["value"]), ("75 - 12", "63"))
            self.assertEqual(self.send("adapt" + q, "checked"), before)
            self.assertEqual(self.send("learn: Do not add 12 and 75.", "checked")["reason"], "negation")

    def test_choices_still_require_an_immediate_matching_reply(self):
        with patch.object(neural_chat, "arithmetic_answer", wraps=neural_chat.arithmetic_answer) as calc:
            detail = self.send("learn: Subtract 55 and 91.", "clarify")
            self.assertEqual(detail["choices"], ["55 - 91", "91 - 55"])
            waiting = deepcopy(self.history)
            self.history[-1]["content"] = "1. 91 - 55\n2. 55 - 91"
            self.send("choose: 2", "no_choice")
            self.history = deepcopy(waiting)
            self.send("choose: cancel", "cancelled")
            self.send("choose: 2", "no_choice")
            calc.assert_not_called()
            self.history = waiting
            self.assertEqual(self.send("choose: 2", "resolved")["value"], "36")
            self.send("choose: 2", "no_choice")
            calc.assert_called_once_with("91 - 55")
