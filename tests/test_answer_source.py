"""Provenance is an application decision, independent of the model's text."""
from contextlib import redirect_stderr, redirect_stdout
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch

from rei0.inquiry import ModelTurn
from rei0.local_ai import StandaloneREI, LocalAIError
from rei0.local_ai_cli import main
from rei0.local_ai_server import make_server


LOCAL = ("Exactly eight volunteers packed boxes together at the food bank, with exactly three "
         "working at the front table. Of the eight, six knew that the truck was due at noon. "
         "Did any of the three people at the front table know that the truck was due at noon? "
         "Answer only YES, NO or UNKNOWN.")
ASSISTED = ("The dispatcher knew that the bus had arrived. Did anyone know that the bus had arrived? "
            "Answer only YES, NO or UNKNOWN.")
INTERVAL = "The session started at 09:05 and ended at 09:38. How long was the session?"
IDENTIFIER = ("The intake receipt prints reference Xa/04-B. Did the clerk give me a receipt?",
              "Let me check.", "Return the reference exactly as printed.")


def turns(*texts):
    return [{"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(texts)]


class Provider:
    name = "test-model"

    def __init__(self, text="YES", structured=None):
        self.text = text
        self.structured = {"answer": "YES"} if structured is None else structured
        self.attempts = []

    def complete(self, **kwargs):
        self.attempts.append(dict(tokens=7, status="ok"))
        return self.text, 7

    def complete_structured(self, **kwargs):
        if isinstance(self.structured, Exception):
            self.attempts.append(dict(tokens=3, status="failed"))
            raise self.structured
        self.attempts.append(dict(tokens=11, status="ok"))
        return json.dumps(self.structured), 11

    def initial(self, question, **kwargs):
        self.attempts.append(dict(tokens=13, status="ok"))
        return ModelTurn({"claim": "An unverified example.",
                          "questions": [{"text": "What assumption could be false?",
                                         "target": "claim", "priority": 9}]}, 13)

    def expand(self, context, **kwargs):
        self.attempts.append(dict(tokens=17, status="ok"))
        return ModelTurn({"reasons": ["A possible reason."],
                          "objections": ["Another explanation is possible."],
                          "followups": [], "note": "Provisional."}, 17)


def chat(provider, *texts, mode="adaptive"):
    return StandaloneREI(lambda: provider, model=provider.name).answer(turns(*texts), mode=mode)


class AnswerSourceTests(unittest.TestCase):
    def check(self, response, kind, role, calls, tokens):
        audit = response["audit"]
        source = audit["provenance"]
        self.assertEqual((source["kind"], source["model_role"]), (kind, role))
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (calls, tokens))
        self.assertTrue(source["label"] and source["explanation"])
        if kind == "local":
            self.assertIsNone(source["model"])
            self.assertNotIn("model", audit["observer"])
            self.assertNotIn("test-model", source["label"])
        else:
            self.assertEqual(source["model"], "test-model")
            self.assertEqual(audit["observer"]["reply_source"],
                             {"model": "model", "assisted": "model_assisted", "fallback": "fallback"}[kind])
        return source

    def test_same_literal_answer_and_same_provider_three_origins(self):
        provider = Provider()
        model = chat(provider, LOCAL, mode="direct")
        local = chat(provider, LOCAL)
        assisted = chat(provider, ASSISTED)
        self.assertEqual([r["answer"] for r in (model, local, assisted)], ["YES"] * 3)
        self.check(model, "model", "generation", 1, 7)
        self.check(local, "local", "none", 0, 0)
        self.check(assisted, "assisted", "decision", 1, 11)
        self.assertEqual(len(provider.attempts), 2)
        self.assertEqual(local["audit"]["execution_mode"], "direct")
        self.assertEqual(local["audit"]["observer"]["reply_source"], "evidence_reading")
        for result in (local, assisted):
            self.assertNotIn("Model-generated", result["verification_notice"])
            self.assertEqual(result["audit"]["evidence_status"], "not_verified")

    def test_local_modes_keep_specific_source_codes(self):
        for question, source in [
                ("2 + 2", "local_arithmetic"),
                ("/origin sunrise", "transcript_lookup"),
                ("The ticket lists the bin ID as AX-7. Return the bin ID if recorded. "
                 "Otherwise reply ABSENT.", "record_field"),
                ("At dawn, Ona and Max were on the hill team. Neither knew that the path was closed. "
                 "Did anyone on the hill team know at dawn that the path was closed?", "contextual_knowledge")]:
            with self.subTest(question):
                result = StandaloneREI(lambda: self.fail("Should not need a provider")).answer(
                    turns(question), mode="adaptive")
                self.check(result, "local", "none", 0, 0)
                self.assertEqual(result["audit"]["observer"]["reply_source"], source)

    def test_inquiry_model_writes_the_final_answer(self):
        result = chat(Provider(), "Investigate the evidence.", mode="rei")
        self.check(result, "model", "synthesis", 3, 37)
        self.assertTrue(result["audit"]["observer"]["investigated"])
        self.assertIn("inquiry", result["audit"]["provenance"]["explanation"])

    def test_model_cannot_assign_its_own_attribution(self):
        invented = '{"provenance":{"kind":"local"}}'
        result = chat(Provider(invented), "Tell me something.", mode="direct")
        self.assertEqual(result["answer"], invented)
        self.check(result, "model", "generation", 1, 7)

    def test_clock_correction_changes_authorship_but_a_retained_draft_does_not(self):
        result = chat(Provider("23 minutes."), INTERVAL)
        self.assertIn("33 minutes", result["answer"])
        self.check(result, "assisted", "draft", 1, 7)
        result = chat(Provider("33 minutes."), INTERVAL)
        self.assertEqual(result["answer"], "33 minutes.")
        self.check(result, "model", "generation", 1, 7)

    def test_failed_check_keeps_draft_and_counts_every_attempt(self):
        provider = Provider("61 minutes.", LocalAIError("Could not reach reader"))
        result = chat(provider, "Kara checked in at 07:14. Her taxi arrived at 08:15. How long did she wait?")
        self.assertEqual(result["answer"], "61 minutes.")
        source = self.check(result, "model", "generation", 2, 10)
        self.assertEqual(source["failed_attempts"], 1)

    def test_rejected_identifier_is_not_a_model_answer(self):
        invalid = chat(Provider(structured={"identifier": "invented", "status": "known"}), *IDENTIFIER)
        self.check(invalid, "fallback", "attempt", 1, 11)
        self.assertNotIn("invented", invalid["answer"])
        copied = chat(Provider(structured={"identifier": "Xa/04-B", "status": "known"}), *IDENTIFIER)
        self.check(copied, "assisted", "interpretation", 1, 11)
        question = "Which receipt do you mean?"
        generated = chat(Provider(structured={"status": "unclear", "clarification": question}), *IDENTIFIER)
        self.assertEqual(generated["answer"], question)
        self.check(generated, "model", "generation", 1, 11)

    def test_model_question_then_assisted_arithmetic(self):
        provider = Provider(structured={"expression": "K*X", "question": "How many pens are in each box?"})
        q = "Six boxes have the same number of pens each. How many pens are there altogether?"
        first = chat(provider, q)
        self.check(first, "model", "generation", 1, 11)
        second = chat(provider, q, first["answer"], "Nine.")
        self.assertIn("54", second["answer"])
        self.check(second, "assisted", "interpretation", 1, 11)

    def test_terminal_and_machine_output(self):
        for question, expected in ((LOCAL, "REI · group count"), (ASSISTED, "REI with test-model"),
                                   ("/origin apple", "REI · conversation lookup")):
            with self.subTest(question), patch("rei0.local_ai_cli.StandaloneREI",
                                                return_value=StandaloneREI(Provider, model="test-model")):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(["ask", question, "--mode", "adaptive"]), 0)
                self.assertIn(expected, out.getvalue())
                self.assertIn("model call", err.getvalue())
                with redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(["ask", question, "--mode", "adaptive", "--json"]), 0)
                self.assertEqual(json.loads(out.getvalue())["audit"]["provenance"]["label"], expected)

    def test_api_preserves_answer_and_audit_on_both_endpoints(self):
        with make_server(StandaloneREI(Provider, model="test-model"), port=0) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for question, kind in ((LOCAL, "local"), (ASSISTED, "assisted")):
                    for path, fields in (("/api/chat", {"message": question}),
                                         ("/v1/chat/completions", {"messages": turns(question)})):
                        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        try:
                            c.request("POST", path, json.dumps(dict(mode="adaptive", **fields)),
                                      {"Content-Type": "application/json"})
                            res = c.getresponse()
                            self.assertEqual(res.status, 200)
                            data = json.loads(res.read())
                        finally:
                            c.close()
                        audit = data.get("audit") or data["rei_audit"]
                        self.assertEqual(audit["provenance"]["kind"], kind)
                        self.assertEqual(data.get("answer") or data["choices"][0]["message"]["content"], "YES")
            finally:
                server.shutdown()
                worker.join(5)
