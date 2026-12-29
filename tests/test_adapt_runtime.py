"""A clarification belongs to the exact preceding question in this chat."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from rei0 import adapt_holdout, neural_chat
from rei0.local_ai import StandaloneREI
from test_answer_source import turns


class AdaptiveRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.factory = Mock(side_effect=AssertionError("Provider requested"))
        cls.engine = StandaloneREI(cls.factory)

    def setUp(self):
        self.history = turns("/neural train", "Training complete")

    def send(self, arg, status):
        self.history.append(dict(role="user", content="/neural " + arg))
        before = deepcopy(self.history)
        reply = self.engine.answer(self.history, mode="independent")
        self.assertEqual(before, self.history)
        self.history.append(dict(role="assistant", content=reply["answer"]))
        self.factory.assert_not_called()
        self.assertEqual(reply["audit"]["model_calls"], 0)
        self.assertNotIn("calculation", reply["audit"])
        detail = reply["audit"]["neural"]
        self.assertEqual(detail["status"], status)
        waiting = status in ("no_choice", "needs_training", "needs_improvement", "clarify")
        self.assertEqual(reply["audit"]["independent"]["status"], "needs_input" if waiting else "answered")
        return detail

    def test_user_selects_one_expression_and_only_it_is_computed(self):
        with patch.object(neural_chat, "arithmetic_answer", wraps=neural_chat.arithmetic_answer) as calc:
            query = self.send("adapt: Subtract 55 and 91.", "clarify")
            self.assertEqual(query["choices"], ["55 - 91", "91 - 55"])
            calc.assert_not_called()
            query["choices"][1] = "88 + 45"
            result = self.send("choose: 2", "resolved")
            self.assertEqual(result["value"], "36")
            self.assertEqual(result["prompt"], "Subtract 55 and 91.")
            self.send("choose: 1", "no_choice")
            calc.assert_called_once_with("91 - 55")

    def test_cancellation_invalid_and_stale_replies_do_no_arithmetic(self):
        self.send("adapt: Divide 8 and 24.", "clarify")
        waiting = self.history.copy()
        with patch.object(neural_chat, "arithmetic_answer", side_effect=AssertionError):
            for selection in ("cancel", "", "3", "1 extra", "1.0", "8 / 24", "2 then reset", "/neural train"):
                self.history = waiting.copy()
                item = self.send("choose: " + selection, "cancelled" if selection == "cancel" else "no_choice")
                self.assertFalse(item["value"] or item["choices"] or item["expression"])
                self.send("choose: 2", "no_choice")
            self.history = waiting + turns("Hello", "Hi")
            self.send("choose: 2", "no_choice")

    def test_mismatched_history_cannot_supply_numbers_or_reverse_options(self):
        self.send("adapt: Add or multiply 7 and 5.", "clarify")
        waiting = deepcopy(self.history)
        for index, field, value in ((-1, "content", "1. 7 * 5\n2. 7 + 5"),
                                    (-1, "role", "user"), (-2, "role", "assistant"),
                                    (-2, "content", "/neural adapt: Add or multiply 7 and 17.")):
            self.history = deepcopy(waiting)
            self.history[index][field] = value
            self.send("choose: 1", "no_choice")

    def test_interleaved_chats_use_only_their_latest_question(self):
        self.send("adapt: Divide 8 and 24.", "clarify")
        first = self.history.copy()
        self.history = first[:2]
        self.send("adapt: Multiply or add 3 and 9.", "clarify")
        second = self.history.copy()
        self.assertEqual(self.send("choose: 1", "resolved")["value"], "27")
        self.history = first
        self.assertEqual(self.send("choose: 1", "resolved")["value"], "1/3")
        self.history = second
        self.assertEqual(self.send("choose: 2", "resolved")["value"], "12")

    def test_no_holdout_data_for_individual_requests_or_choices(self):
        with patch.object(adapt_holdout, "ROWS", None):
            self.send("ADAPT: Divide 18 and 3.", "clarify")
            self.assertEqual(self.send("CHOOSE:1", "resolved")["value"], "6")
            self.assertEqual(self.send("adapt: Take 724 out of 1155.", "checked")["value"], "431")
            self.assertEqual(self.send("adapt: Do not subtract 4 and 5.", "checked")["reason"], "negation")
            self.send("choose: 2", "no_choice")

    def test_review_never_enables_another_experiment_or_replaces_the_original(self):
        report = self.send("adapt", "evaluated")
        saved = json.loads((Path(__file__).resolve().parents[1] / "research" /
                            "standalone_eval" / "REI-Adaptive-Report.json").read_text())
        self.assertEqual({k: report[k] for k in saved}, saved)
        report["evaluation"]["rows"].clear()
        self.assertEqual(self.send("adapt", "evaluated")["evaluation"], saved["evaluation"])
        self.send("compare", "needs_improvement")
        self.assertEqual(self.send("From 156 subtract 81.", "suggested")["value"], "-75")
        self.send("adapt: Subtract 55 and 91.", "clarify")
        self.send("reset", "reset")
        self.send("choose: 2", "needs_training")
        self.send("adapt", "needs_training")
