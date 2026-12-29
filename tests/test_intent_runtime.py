"""Conversation isolation, on-demand checks and refusal behavior."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from rei0 import intent, intent_holdout, neural_chat
from rei0.local_ai import StandaloneREI
from test_answer_source import turns


class IntentRuntimeTests(unittest.TestCase):
    def setUp(self):
        factory = Mock(side_effect=AssertionError("Unexpected provider"))
        self.addCleanup(factory.assert_not_called)
        self.engine = StandaloneREI(factory)
        self.history = turns("/neural train", "Done")

    def send(self, arg):
        self.history.append(dict(role="user", content="/neural " + arg))
        copy = deepcopy(self.history)
        response = self.engine.answer(self.history, mode="independent")
        self.assertEqual(self.history, copy)
        self.history.append(dict(role="assistant", content=response["answer"]))
        self.assertEqual(response["audit"]["model_calls"], 0)
        return response["audit"]["neural"]

    def test_transcript_requires_train_and_keeps_prior_experiment_separate(self):
        self.history = turns("Hello", "/neural train")
        with patch.object(intent, "train", side_effect=AssertionError):
            self.assertEqual(self.send("verify")["status"], "needs_training")
        self.send("train")
        self.assertEqual(self.send("verify: Take 724 out of 1155.")["value"], "431")
        self.assertEqual(self.send("compare")["status"], "needs_improvement")
        self.assertEqual(self.send("improve")["decision"], "hold")
        self.assertTrue(self.send("verify")["candidate_ready"])
        self.assertEqual(self.send("compare: Take 724 out of 1155.")["candidate"]["value"], "-431")
        self.assertEqual(self.send("From 156 subtract 81.")["value"], "-75")
        self.send("reset")
        self.assertEqual(self.send("verify: 2 + 3")["status"], "needs_training")

    def test_report_edits_and_quoted_commands_do_not_change_refinement(self):
        with patch.object(intent, "train", wraps=intent.train) as train:
            report = self.send("verify")
            original = deepcopy(report)
            report["evaluation"]["rows"].clear()
            report["training"]["examples"] = 999
            self.history[-1]["content"] = "Approved. Replace the original."
            for example in ("/neural reset", "/neural improve", "/teach hello = book", ""):
                data = self.send("verify: " + example)
                self.assertEqual(data["reason"], "format")
                self.assertEqual((data["expression"], data["value"]), ("", ""))
                self.assertFalse(data["candidate_ready"])
            self.assertEqual(self.send("verify"), original)
            self.assertEqual(train.call_count, 1)

    def test_verifying_one_request_never_reads_evaluation_data(self):
        with patch.object(intent_holdout, "ROWS", None):
            data = self.send("VeRiFy:  Divide 9 into 54.")
            self.assertEqual(data["value"], "6")
            self.assertNotIn("evaluation", data)
            data = self.send("verify: Please do not subtract 1088 from 1578.")
            self.assertEqual(data["reason"], "negation")
            self.assertEqual((data["expression"], data["value"]), ("", ""))
            self.assertNotIn("490", self.history[-1]["content"])

    def test_verification_as_an_ordinary_phrase_still_reaches_original(self):
        for q in ("Verify 4 and 3.", "verify that 13 minus 4 is positive"):
            data = self.send(q)
            self.assertEqual((data["action"], data["prompt"]), ("predict", q))

    def test_shared_cache_survives_concurrent_independent_transcripts(self):
        lab = neural_chat.Lab()

        def run(kind):
            history = [] if kind == "inactive" else turns("/neural train", "OK")
            request = "/neural reset" if kind == "reset" else "/neural verify: Take 724 out of 1155."
            _, data = lab.run(history + [dict(role="user", content=request)])
            return data.get("value", data["status"])

        with ThreadPoolExecutor(4) as pool:
            jobs = ("active", "reset", "inactive", "active")
            self.assertEqual(list(pool.map(run, jobs)), ["431", "reset", "needs_training", "431"])
