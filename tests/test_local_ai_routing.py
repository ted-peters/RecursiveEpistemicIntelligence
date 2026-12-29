"""Offline tests for auditable, zero-extra-model-call local adaptive routing."""
from __future__ import annotations

import http.client
import json
import threading
import unittest
from unittest.mock import patch

from rei0.inquiry import ModelTurn
from rei0.local_ai import StandaloneREI, LocalAIError
from rei0.local_ai_router import (OrderedCounts, asks_for_evidence_verdict, choose_route, event_question, final_number_pair, render_short_answer,
                                requested_short_format, requested_value_format, POLICY_VERSION)
from rei0.local_ai_server import make_server
from rei0.record_lookup import recorded_identifier


class StubProvider:
    """Model stub: never call a downloaded model or network in this test."""
    name="stub-local-model"
    def __init__(self):
        self.attempts=[]

    def initial(self, question, *, max_output_tokens, timeout):
        self.attempts.append({"status":"ok","tokens":17})
        return ModelTurn({
            "claim":"This is a provisional hypothesis.",
            "questions":[{"text":"Which assumption might fail?",
                          "target":"claim","priority":9}],
        },17)

    def expand(self, context, *, ordinal, max_output_tokens, timeout):
        self.attempts.append({"status":"ok","tokens":23})
        return ModelTurn({
            "reasons":["The claim might fit the available statements."],
            "objections":["An alternative interpretation is possible."],
            "followups":[],
            "note":"Provisional check without external evidence.",
        },23)

    def complete(self, *, system, user, max_output_tokens, timeout):
        self.attempts.append({"status":"ok","tokens":31})
        return "Local stub output; not a real Qwen result.",31


def question(text: str) -> list[dict]:
    return [{"role":"user","content":text}]


FOUR_CHOICE = """Select the single best option. Finish with a final line EXACTLY in the form Answer: X.

A toy data set has values 1, 2 and 3. What is the median?
A. 1
B. 2
C. 3
D. 9"""


class AdaptiveRoutingRulesTests(unittest.TestCase):
    def test_copying_one_recorded_tag_does_not_start_an_investigation(self):
        facts = "On the sheet, Oli replaced the old tag 0018 with 0081. "
        task = "Which tag should I copy now? Reply with the tag alone."
        self.assertEqual(choose_route(question(facts + task)).reason_code, "recorded_identifier_copy")
        for prompt in ("Verify the sheet. " + facts + task, "Explain the changes. " + facts + task,
                       facts + task + " Investigate who made this change.", task):
            self.assertNotEqual(choose_route(question(prompt)).reason_code, "recorded_identifier_copy")
        self.assertNotEqual(choose_route(question(facts + task), allow_record_copy=False).reason_code,
                            "recorded_identifier_copy")

    def test_named_count_fields_reorder_and_meter_invalid_responses(self):
        class Fields(StubProvider):
            def __init__(self, raw):
                super().__init__()
                self.raw = raw
            def complete_structured(self, **kwargs):
                self.schema = kwargs["schema"]
                self.attempts.append({"status": "ok", "tokens": 14})
                return self.raw, 14

        task = "Return the counts in lime/blue order, using UNKNOWN for an uncounted group."
        for raw, calls in (('{"blue":"3","lime":"UNKNOWN"}', 1), ('{"blue":"3"}', 2)):
            provider = Fields(raw)
            reply = StandaloneREI(provider_factory=lambda: provider).answer(question(task), mode="adaptive")
            self.assertEqual(provider.schema["required"], ["lime", "blue"])
            self.assertEqual(reply["audit"]["model_calls"], calls)
            if calls == 1:
                self.assertEqual(reply["answer"], "UNKNOWN/3")
                self.assertEqual(reply["audit"]["model_reported_tokens"], 14)
            else:
                self.assertEqual(reply["audit"]["model_reported_tokens"], 45)

    def test_effective_record_corrections_preserve_both_versions(self):
        facts = "The form lists the bin ID as aB-001 and the lot code as 0004. "
        change = "A correction replaces the bin ID with Ab-010. "
        for field, expected in (("original bin ID", "aB-001"), ("corrected bin ID", "Ab-010"),
                                ("bin ID", "Ab-010"), ("lot code", "0004")):
            reply = recorded_identifier(facts + change + f"Return the {field} if recorded. Otherwise reply ABSENT.")
            self.assertEqual(reply["value"], expected)
            self.assertEqual(reply["correction"], {"field": "bin id", "original": "aB-001", "replacement": "Ab-010"})
        query = "Return the corrected bin ID if recorded. Otherwise reply ABSENT."
        for ambiguous in ("A correction replaces it with 0015. ", "A correction might replace the bin ID with 0015. ",
                          "A correction replaces the box ID with 0015. ", change + "That correction was withdrawn. "):
            self.assertIsNone(recorded_identifier(facts + ambiguous + query))

    def test_current_and_missing_pair_formats_preserve_other_tasks(self):
        self.assertEqual(requested_value_format("Return the two counts now as tall/short."), OrderedCounts(None, ("tall", "short")))
        query = "Return the counts in tall/short order, using NO_TALLY for an uncounted group."
        contract = requested_value_format(query)
        self.assertEqual(contract, OrderedCounts("NO_TALLY", ("tall", "short")))
        self.assertEqual(contract.read_fields({"short": "0", "tall": "NO_TALLY"}), "NO_TALLY/0")
        for malformed in ({"short": "0"}, {"tall": "seven", "short": "0"}, {"short": 0, "tall": "NO_TALLY"}):
            self.assertIsNone(contract.read_fields(malformed))
        for msg in (query.replace("tall/short", "short/short"), "Explain the labels. " + query,
                    "List all changes. " + query, 'The note reads “' + query + '” Copy it.'):
            self.assertNotIsInstance(requested_value_format(msg), OrderedCounts)

    def test_record_field_preserves_the_literal_and_meters_no_calls(self):
        agent = StandaloneREI(provider_factory=lambda: self.fail("Unexpected model call"))
        facts = "The ticket lists the bin ID as aB-00.6 and the lot code as 0000. The seal code field is blank. "
        for field, expected in (("bin ID", "aB-00.6"), ("lot code", "0000"), ("seal code", "NO_ENTRY")):
            query = f"Return the {field} if recorded. Otherwise reply NO_ENTRY."
            result = agent.answer(question(facts + query), mode="adaptive")
            self.assertEqual(result["answer"], expected)
            audit = result["audit"]
            self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
            self.assertEqual(audit["observer"]["reply_source"], "record_field")
            self.assertEqual(audit["lookup"]["field"], field.lower())
            self.assertEqual(audit["lookup"]["recorded_value"], None if field == "seal code" else expected)

    def test_record_lookup_declines_conflicts_and_preserves_model_modes(self):
        facts = "The form gives the batch code as 0007. "
        query = "Return the batch code if recorded. Otherwise reply ABSENT."
        for prompt in (
            facts + "The form lists the batch code as 0009. " + query,
            facts + "The batch code field is blank. " + query,
            facts + "A correction replaced that entry. " + query,
            facts + query.replace("batch code", "release code"),
            facts.replace("0007", "pending") + query,
            facts + query + " Explain your answer.",
            f'The label reads “{facts + query}” Copy the last word.',
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(recorded_identifier(prompt))
        agent = StandaloneREI(provider_factory=StubProvider)
        for mode, guided in (("direct", False), ("adaptive", True)):
            result = agent.answer(question(facts + query), mode=mode, ideological_understanding=guided)
            self.assertEqual(result["audit"]["observer"]["reply_source"], "model")
            self.assertEqual(result["audit"]["model_calls"], 1)

    def test_stipulated_count_preserves_the_question_and_costs_one_call(self):
        class Recorder(StubProvider):
            def complete(self, **kwargs):
                self.payload = kwargs
                return super().complete(**kwargs)

        prompt = ("Three bags each held eight beads. Suppose four beads were lost. "
                  "Give the remaining bead count under that assumption. Otherwise reply UNKNOWN.")
        provider = Recorder()
        result = StandaloneREI(provider_factory=lambda: provider).answer(question(prompt), mode="adaptive")
        self.assertEqual(provider.payload["user"], prompt)
        self.assertEqual(result["audit"]["routing"]["reason_code"], "stipulated_inventory_count")
        self.assertEqual(result["audit"]["model_calls"], 1)
        self.assertEqual(result["audit"]["model_reported_tokens"], 31)

    def test_assumption_can_precede_the_count_question(self):
        for prompt in (
            "On the assumption that four beads were lost, how many beads would remain? Give digits only.",
            "My assumption for this calculation is that the order was cancelled. How many cups does that leave?",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(choose_route(question(prompt)).reason_code, "stipulated_inventory_count")
        for prompt in (
            "Verify the sale. On the assumption that four beads were lost, how many beads would remain?",
            "On the assumption that the audit is reliable, how many beads would remain?",
            "The note says “On the assumption that four beads were lost, how many beads would remain?” Evaluate it.",
            "On the assumption that four beads were lost, how many beads would remain? Explain your answer.",
        ):
            with self.subTest(prompt=prompt):
                self.assertNotEqual(choose_route(question(prompt)).reason_code, "stipulated_inventory_count")

    def test_stipulated_count_does_not_replace_inquiry(self):
        task = "Suppose a sale went through. Give the remaining item count under that assumption."
        for prompt in (
            "Investigate the records. " + task,
            "Explain the assumptions first. " + task,
            task + " Assess whether the sale was recorded.",
            "The note says “" + task + "” Evaluate its assumptions.",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(choose_route(question(prompt)).selected_mode, "rei")
        self.assertEqual(choose_route(question(task), allow_conditional_count=False).selected_mode, "rei")

    def test_explicit_short_format_is_scoped_to_the_request(self):
        for prompt, form in (
            ("Is the slot free? Respond with only YES or NO.", ("YES", "NO")),
            ("Return exactly one of OPEN, FULL, or CLOSED.", ("OPEN", "FULL", "CLOSED")),
            ("Answer Yes or No only. No explanation.", ("Yes", "No")),
            ('The notice reads “Reply only YES or NO.” Report the weight. Return only the number.', "number"),
            ("How many remain? Digits only.", "digits"),
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(requested_short_format(prompt), form)
        for prompt in (
            'The card reads “Reply only YES or NO.”', "> Answer only YES or NO.",
            "The example is:\n```\nAnswer only YES or NO.\n```", "Give the score and its units.",
            "Explain the two readings. Answer only YES or NO.", "Include your reasoning. Answer YES or NO.",
            "Reply only YES or NO. Then give the source.", "Return only the number or a range.",
            "Return pressure/temperature.", "Return exactly one of A or a.",
        ):
            self.assertIsNone(requested_short_format(prompt), prompt)

    def test_short_synthesis_distinguishes_a_verdict_from_an_unobserved_fact(self):
        cases = (
            ("The card has no date. Does that establish when it arrived? Answer only YES or NO.", True),
            ("The log is blank. Is the gate open? Answer only YES or NO.", False),
            ("Does the report confirm it? Is the gate open? Answer only YES or NO.", False),
            ("The count was never recorded. Return only the number.", False),
            ("A sample is missing. Does that establish a fault? Return one of OPEN or CLOSED.", False),
            ("> Does the report confirm a fault?\nAnswer only YES or NO.", False),
        )
        for prompt, expected in cases:
            self.assertEqual(asks_for_evidence_verdict(prompt, requested_short_format(prompt)), expected, prompt)

    def test_record_meaning_retains_the_named_sources_and_answer_format(self):
        from rei0.local_ai import RECORD_MEANING_SYSTEM

        facts = "The log says Em lent Pia a saw. The register describes another loan."
        ask = "Does the log say Pia borrowed a saw from Em?"
        for request, binary in ((ask + " Answer only Yes or No.", True),
                                (ask + " Explain why.", False)):
            with self.subTest(request=request):
                provider = StubProvider()
                def complete(**kwargs):
                    self.assertIn(RECORD_MEANING_SYSTEM, kwargs["system"])
                    self.assertEqual("Reply only YES or NO." in kwargs["system"], binary)
                    self.assertEqual(kwargs["user"], facts + " " + request)
                    provider.attempts.append({"status": "ok", "tokens": 18})
                    return ("YES" if binary else "Yes. Pia received the saw on loan from Em."), 18
                provider.complete = complete
                result = StandaloneREI(lambda: provider).answer(question(facts + " " + request), mode="adaptive")
                self.assertEqual(result["audit"]["routing"]["reason_code"], "record_meaning")
                self.assertEqual(result["audit"]["model_calls"], 1)
                self.assertEqual(result["answer"], "Yes" if binary else "Yes. Pia received the saw on loan from Em.")

    def test_record_comparison_preserves_literal_queries_and_event_scope(self):
        from rei0.local_ai_router import source_reading_route

        facts = 'The log reads “an offer was made”. '
        for ask, semantic in (
            ('Does “someone made an offer” mean the same as the log entry?', True),
            ('Does the log say someone made an offer?', True),
            ('Does the log use the exact phrase “someone made an offer”?', False),
            ('Copy the words on the log verbatim.', False),
            ('Does that alone prove someone made an offer?', False),
            ('Did someone actually make an offer?', False),
        ):
            with self.subTest(ask=ask):
                chat = question(facts + ask)
                self.assertEqual(source_reading_route(chat, choose_route(chat)).reason_code == "record_meaning", semantic)

    def test_single_entry_restatement_keeps_quantity_and_source_boundaries(self):
        from rei0.local_ai_router import record_wordings
        from rei0.local_ai import RESTATEMENT_SYSTEM

        facts = "The shop notice states that orders close no later than noon."
        ask = " Does ‘orders close by noon’ have the same meaning as the notice? Reply only YES or NO."
        prompt = facts + ask
        self.assertEqual(record_wordings(prompt), ("orders close no later than noon", "orders close by noon"))
        for other in (ask.replace("the notice?", "the invoice?"), ask.replace("the same meaning", "the exact words")):
            self.assertIsNone(record_wordings(facts + other))
        self.assertIsNone(record_wordings(facts + " An amendment changes the time." + ask))
        provider = StubProvider()
        def complete(**kwargs):
            self.assertEqual(kwargs["system"], RESTATEMENT_SYSTEM)
            self.assertEqual(kwargs["user"], "Record: orders close no later than noon\nProposed wording: orders close by noon")
            provider.attempts.append({"status": "ok", "tokens": 12})
            return "YES", 12
        provider.complete = complete
        result = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
        self.assertEqual((result["answer"], result["audit"]["model_calls"]), ("YES", 1))

    def test_investigation_request_is_distinct_from_what_a_record_says(self):
        from rei0.local_ai_router import source_reading_route

        account = "The minutes record a complaint. The clerk did not verify it."
        ask = "Do the minutes say a complaint was made?"
        for prefix, mode in (("", "direct"), ("Please investigate the source. ", "rei")):
            chat = question(prefix + account + " " + ask + " Reply only YES or NO.")
            route = source_reading_route(chat, choose_route(chat))
            self.assertEqual((route.reason_code, route.selected_mode), ("record_meaning", mode))
        history = question(account) + [{"role": "assistant", "content": "Understood."}]
        unrelated = history + question("Does ‘rapid’ mean the same as ‘fast’? Reply only YES or NO.")
        self.assertNotEqual(source_reading_route(unrelated, choose_route(unrelated)).reason_code, "record_meaning")
        followup = history + question("Does the record say there was a complaint?")
        self.assertEqual(source_reading_route(followup, choose_route(followup)).reason_code, "record_meaning")

    def test_plural_record_restatement_retains_attribution_and_named_source(self):
        from rei0.local_ai import RESTATEMENT_EXPLANATION_SYSTEM
        from rei0.local_ai_router import record_wordings

        source = "The notes mention that Mo thought the curtain had fallen."
        ask = "Is ‘the curtain was found on the floor’ equivalent to the notes? Explain why."
        expected = ("Mo thought the curtain had fallen", "the curtain was found on the floor")
        self.assertEqual(record_wordings(source + " " + ask), expected)
        self.assertIsNone(record_wordings(source + " Another observer later confirmed it. " + ask))
        self.assertIsNone(record_wordings(source + " " + ask.replace("the notes?", "the log?")))
        history = question(source) + [{"role": "assistant", "content": "Understood."}] + question(ask)
        provider = StubProvider()
        with patch.object(provider, "complete", wraps=provider.complete) as complete:
            reply = StandaloneREI(lambda: provider).answer(history, mode="adaptive")
        self.assertEqual(reply["audit"]["model_calls"], 1)
        self.assertEqual(complete.call_args.kwargs["system"], RESTATEMENT_EXPLANATION_SYSTEM)
        self.assertEqual(complete.call_args.kwargs["user"],
                         f"Recorded statement: {expected[0]}\nProposed wording: {expected[1]}")

    def test_record_duration_bounds_can_be_compared_without_a_model(self):
        from rei0.record_lookup import compare_record_durations

        record = "the fan ran for exactly one quarter of an hour"
        for bound, expected in (("exactly", "Yes"), ("at least", "No"), ("less than", "No")):
            with self.subTest(bound=bound):
                prompt = (f"The note states that {record}. Is ‘the fan ran for {bound} fifteen minutes’ "
                          "a faithful restatement of the note? Reply only Yes or No.")
                result = StandaloneREI(lambda: self.fail("Unexpected model use")).answer(question(prompt), mode="adaptive")
                self.assertEqual(result["answer"], expected)
                audit = result["audit"]
                self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
                self.assertEqual(audit["comparison"]["minutes"], 15)
                self.assertEqual(audit["routing"]["reason_code"], "record_duration_bounds")
        self.assertTrue(compare_record_durations("it ran for at most one hour", "it ran for no more than sixty minutes")["equivalent"])
        for different in ("the lamp ran for exactly fifteen minutes", "the fan ran for almost fifteen minutes",
                          "the fan ran for exactly 15 seconds", "the fan ran for at least twelve minutes"):
            self.assertIsNone(compare_record_durations(record, different))

    def test_nominal_lookup_keeps_context_and_delegates_edits_and_multiple_sources(self):
        from rei0.local_ai_router import record_content_parts

        facts = "The test register lists a stop in the simulator."
        query = " Does the register list a simulated stop? Reply only YES or NO."
        context = "The physical drum also stopped."
        self.assertEqual(record_content_parts(facts + " " + context + query),
                         ("a stop in the simulator", context, "a simulated stop"))
        for extra, ask in (
            (" An update changes the setting.", query),
            (" The other log lists a physical stop.", query),
            ("", query.replace("the register", "the ledger")),
            ("", query.replace("a simulated stop", "the exact words “a simulated stop”")),
        ):
            with self.subTest(extra=extra, ask=ask):
                prompt = facts + extra + ask
                if "exact words" in ask:
                    from rei0.local_ai_router import source_reading_route
                    chat = question(prompt)
                    self.assertNotEqual(source_reading_route(chat, choose_route(chat)).reason_code, "record_meaning")
                else:
                    self.assertIsNone(record_content_parts(prompt))

    def test_simple_loan_followup_aligns_roles_without_calling_the_model(self):
        source = question("The loan register states that Priya lent a harp to Dan.")
        history = source + [{"role": "assistant", "content": "Understood."}]
        for statement, correct in (("Dan borrowed the harp from Priya", True), ("Priya borrowed the harp from Dan", False)):
            chat = history + question(f"Is ‘{statement}’ a faithful restatement of the register? Explain in one sentence.")
            reply = StandaloneREI(lambda: self.fail("Unexpected inference")).answer(chat, mode="adaptive")
            self.assertTrue(reply["answer"].startswith("Yes" if correct else "No"))
            self.assertIn("Dan borrowed the harp from Priya", reply["answer"])
            audit = reply["audit"]
            self.assertEqual((audit["comparison"]["giver"], audit["comparison"]["receiver"]), ("Priya", "Dan"))
            self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))

    def test_loan_comparison_declines_extra_qualifiers_and_other_output_requests(self):
        from rei0.local_ai_router import record_wordings
        from rei0.record_lookup import compare_record_loans

        entry = "Ina rented a drum to Eli"
        for other in ("Eli rented the drum from Ina yesterday", "Eli borrowed the drum from Ina",
                      "Eli rented a flute from Ina", "Eli might rent a drum from Ina", "Eli rented a drum from Jo"):
            self.assertIsNone(compare_record_loans(entry, other))
        self.assertIsNone(record_wordings("The log states that Ina rented a drum to Eli. "
                                          "Is ‘Eli rented the drum from Ina’ a faithful restatement of the log? Reply in French."))

    def test_record_weekdays_align_in_both_directions_without_model_calls(self):
        active = "Lea marked the red crate on Monday"
        passive = "the red crate was marked by Lea on Friday"
        for entry, proposal, ask, answer in (
            (active, passive, "Explain why.", "No, the record says Monday while the proposed wording says Friday."),
            (passive, active, "Explain why.", "No, the record says Friday while the proposed wording says Monday."),
            (active, passive.replace("Friday", "Monday"), "Reply only YES or NO.", "YES"),
        ):
            with self.subTest(entry=entry, proposal=proposal):
                chat = question(f"The log states that {entry}. Is ‘{proposal}’ equivalent to the log? {ask}")
                reply = StandaloneREI(lambda: self.fail("Unexpected model use")).answer(chat, mode="adaptive")
                self.assertEqual(reply["answer"], answer)
                self.assertEqual(reply["audit"]["routing"]["reason_code"], "record_action_weekday")
                self.assertEqual((reply["audit"]["model_calls"], reply["audit"]["model_reported_tokens"]), (0, 0))

    def test_weekday_comparison_requires_the_same_complete_action(self):
        from rei0.record_lookup import compare_record_weekdays

        active = "Lou labelled the jar on Thursday"
        passive = "the jar was labelled on Sunday by Lou"
        self.assertEqual(compare_record_weekdays(active, passive)["proposed_day"], "Sunday")
        for other in (passive.replace("Lou", "Pia"), passive.replace("jar", "lid"), passive.replace("was", "might be"),
                      passive.replace("labelled", "opened"), passive.replace("was", "was never"), passive + " briefly"):
            self.assertIsNone(compare_record_weekdays(active, other))
        self.assertIsNone(compare_record_weekdays(active.replace("Lou", "June"), passive.replace("Lou", "June")))

    def test_object_comparison_keeps_the_source_order_and_requested_format(self):
        source = "The notes say that at dusk the jug was emptied by Ola."
        for item, label, verdict in (("jug", None, "Yes"), ("pitcher", "SAME", "Yes"),
                                     ("bottle", "DIFFERENT", "No"), ("glass jug", "NARROWER", "No")):
            ask = f"Is ‘Ola emptied the {item} at dusk’ equivalent to the notes? Reply only Yes or No."
            chat = question(source) + [{"role": "assistant", "content": "Understood."}] + question(ask)
            provider = StubProvider()
            def complete(**kwargs):
                self.assertIsNotNone(label, "identical items should resolve locally")
                self.assertEqual(kwargs["user"], f"Record: Ola emptied the jug at dusk\nProposed object: the {item}")
                provider.attempts.append({"status": "ok", "tokens": 14})
                return label, 14
            provider.complete = complete
            with self.subTest(item=item):
                reply = StandaloneREI(lambda: provider).answer(chat, mode="adaptive")
                self.assertEqual(reply["answer"], verdict)
                audit = reply["audit"]
                self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (1, 14) if label else (0, 0))

    def test_uncertain_object_match_retries_with_the_complete_propositions(self):
        prompt = "The log says Jo filmed the bank. Is ‘the shore was filmed by Jo’ equivalent to the log? Explain why."
        for raw in ("UNSURE", "It depends."):
            provider = StubProvider()
            calls = []
            def complete(**kwargs):
                calls.append(kwargs["user"])
                provider.attempts.append({"status": "ok", "tokens": 15})
                return (raw if len(calls) == 1 else "The meaning of bank depends on context."), 15
            provider.complete = complete
            reply = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
            self.assertEqual(reply["answer"], "The meaning of bank depends on context.")
            self.assertIn("Proposed wording: the shore was filmed by Jo", calls[-1])
            self.assertEqual((reply["audit"]["model_calls"], reply["audit"]["model_reported_tokens"]), (2, 30))

    def test_modifier_explanation_uses_the_direction_in_the_supplied_text(self):
        for left, right, difference in (("black hat", "hat", "leaves out"), ("hat", "black hat", "adds")):
            provider = StubProvider()
            def complete(**kwargs):
                provider.attempts.append({"status": "ok", "tokens": 12})
                return "NARROWER", 12
            provider.complete = complete
            prompt = f"The log says Ada packed the {left}. Is ‘Ada packed the {right}’ equivalent to the log? Explain why."
            reply = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
            self.assertEqual(reply["answer"], f"No, the proposed “{right}” {difference} “black” "
                             f"{'from' if difference == 'leaves out' else 'to'} the recorded “{left}”.")

    def test_object_alignment_requires_unchanged_action_and_complete_time(self):
        from rei0.record_lookup import aligned_record_objects

        source = "Ray painted the box at noon"
        for proposed in ("the box was painted before noon by Ray", "the box was packed at noon by Ray",
                         "the box was painted at noon by Siv", "the box might be painted at noon by Ray",
                         "at noon the box was painted at dusk by Ray", "the box was painted at noon by Ray twice"):
            self.assertIsNone(aligned_record_objects(source, proposed))
        self.assertIsNone(aligned_record_objects("Ray painted the door shut", "Ray painted the door"))
        self.assertIsNone(aligned_record_objects("Ray painted a door", "the door was painted by Ray"))
        self.assertIsNone(aligned_record_objects("Everyone signed a card", "a card was signed by Everyone"))
        source, proposed = aligned_record_objects("Ada inspected an urn", "a vase was inspected by Ada")
        self.assertEqual((source.description(), proposed.description()), ("Ada inspected an urn", "Ada inspected a vase"))

    def test_evidence_status_requires_the_same_unqualified_event(self):
        from rei0.record_lookup import claim_verification_difference

        claim = "Ali reported that the fence had fallen"
        checked = "the fence was independently confirmed to have fallen"
        for original, proposed in ((claim, checked), (checked, claim)):
            prompt = f"The notes say {original}. Is ‘{proposed}’ equivalent to the notes? Explain why."
            reply = StandaloneREI(lambda: self.fail("Unexpected inference")).answer(question(prompt), mode="adaptive")
            self.assertTrue(reply["answer"].startswith("No,"))
            self.assertEqual(reply["audit"]["routing"]["reason_code"], "record_evidence_change")
        for other in (checked.replace("fence", "roof"), checked.replace("fallen", "moved"),
                      checked.replace("was", "was never"), checked + " according to Ali"):
            self.assertIsNone(claim_verification_difference(claim, other))

    def test_named_object_links_survive_turns_and_keep_actions_attached_to_ids(self):
        declarations = "The stock log calls box A Robin. It refers to box B as ‘Blue Jay’."
        history = question(declarations) + [{"role": "assistant", "content": "Understood."}]
        history += question("It records that Cy sealed the Blue Jay on Friday.")
        history += [{"role": "assistant", "content": "Understood."}]
        for claim, expected in (("box B", "Yes"), ("Robin", "No"), ("Blue Jay on Thursday", "No")):
            ask = f"Does the stock log say Cy sealed {claim}? Reply only Yes or No."
            result = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(history + question(ask), mode="adaptive")
            self.assertEqual(result["answer"], expected)
            self.assertEqual(result["audit"]["routing"]["reason_code"], "record_named_object")
            self.assertEqual((result["audit"]["model_calls"], result["audit"]["model_reported_tokens"]), (0, 0))

    def test_ambiguous_names_other_sources_and_name_as_text_are_left_to_the_full_reader(self):
        from rei0.local_ai_router import record_alias_clauses
        from rei0.record_lookup import resolve_record_alias

        ask = "Does the lab log say Sol moved box J? Explain why."
        for facts, query in (
            ("The lab log calls box J Ash. It calls box K Ash. It records that Sol moved Ash.", ask),
            ("The lab log calls box J Ash. The other log says Sol moved Ash.", ask),
            ("The lab log calls box J Ash. It records that Sol spelled Ash.", ask.replace("moved", "spelled")),
            ("The lab log proposed calling box J Ash. It records that Sol moved Ash.", ask),
            ("The lab log calls box J Ash. It never records that Sol moved Ash.", ask),
            ("The lab log calls box J Ash. It says Nobody moved Ash on Thursday.", ask.replace("Sol", "Nobody")),
            ("The lab log calls box J Ash. It records that Sol moved Ash.", ask.replace("Explain why.", "Answer in French.")),
        ):
            parts = record_alias_clauses(facts + " " + query)
            self.assertIsNone(resolve_record_alias(*parts) if parts else None)

    def test_named_object_is_distinct_from_an_unaliased_identifier(self):
        for recorded, queried in (("box X", "Cedar"), ("Cedar", "box X")):
            prompt = (f"The log calls box Y Cedar. It says Kim moved {recorded}. "
                      f"Does the log say Kim moved {queried}? Explain why.")
            reply = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(question(prompt), mode="adaptive")
            self.assertTrue(reply["answer"].startswith("No,"))
            self.assertTrue(all(text in reply["answer"] for text in ("Cedar", "box X", "box Y")))

    def test_explicit_noun_category_preserves_subtype_direction_and_counts_both_calls(self):
        from rei0.record_lookup import defined_subtype

        definitions = "schooner: a ship with two or more masts.\nship: a vessel used at sea."
        # An unrelated or incidental mention of the other noun cannot establish a subtype.
        self.assertIsNone(defined_subtype("schooner: a model of a ship.\nship: a large vessel.", "ship", "schooner"))
        self.assertIsNone(defined_subtype("cask: a barrel.\nbarrel: a cask.", "barrel", "cask"))
        self.assertEqual(defined_subtype("spaniel: a small dog bred for hunting.", "dog", "spaniel"), "spaniel")
        for source, proposal, expected in (("ship", "schooner", "only says"), ("schooner", "ship", "loses that detail")):
            provider = StubProvider()
            def complete(**kwargs):
                provider.attempts.append({"status": "ok", "tokens": 10})
                return ("DIFFERENT" if len(provider.attempts) == 1 else definitions), 10
            provider.complete = complete
            ask = f"The log says Ray painted the {source}. Is ‘Ray painted the {proposal}’ equivalent to the log? Explain why."
            reply = StandaloneREI(lambda: provider).answer(question(ask), mode="adaptive")
            self.assertTrue(reply["answer"].startswith("No, “schooner” is a kind of ship"))
            self.assertIn(expected, reply["answer"])
            self.assertEqual((reply["audit"]["model_calls"], reply["audit"]["model_reported_tokens"]), (2, 20))

    def test_directional_lexical_explanation_requires_a_matching_category_check(self):
        for label, confirmation, expected in (("NARROWER", "YES", "“skiff” is a kind of boat"),
                                              ("BROADER", "NO", "differ in specificity")):
            provider = StubProvider()
            def complete(**kwargs):
                provider.attempts.append({"status": "ok", "tokens": 8})
                if len(provider.attempts) == 1:
                    return label, 8
                narrow, broad = ("skiff", "boat") if label == "NARROWER" else ("boat", "skiff")
                self.assertIn(f'“{narrow}” a specific type of “{broad}”', kwargs["user"])
                return confirmation, 8
            provider.complete = complete
            prompt = "The log says Ora inspected a boat. Is ‘Ora inspected a skiff’ equivalent to the log? Explain why."
            reply = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
            self.assertIn(expected, reply["answer"])
            self.assertEqual((reply["audit"]["model_calls"], reply["audit"]["model_reported_tokens"]), (2, 16))

    def test_questions_about_one_source_use_different_readings_without_more_calls(self):
        from rei0.local_ai import SOURCE_FOCUS
        class Capture(StubProvider):
            def complete(self, **kwargs):
                self.payload = kwargs
                return super().complete(**kwargs)

        background = question("The sign lists door FOUR. An independent observation puts the cart at door TWO.")
        for request, expected in (
            ("According to the sign, which door was listed?", "source_record"),
            ("After the correction, what door was listed?", "source_record"),
            ("Where did the cart actually go?", "source_event"),
            ("Was the listed door correct?", "source_event"),
            ("Does the listed door prove where the cart went?", "source_support"),
            ("Does this report confirm what name the observer recorded?", "source_record"),
            ("Does the record alone prove where the cart went?", "source_support"),
            ("Tell me what was recorded, what actually happened, and what is unknown.", "source_account"),
        ):
            with self.subTest(request=request):
                provider = Capture()
                history = background + [{"role": "assistant", "content": "Understood."}, *question(request)]
                reply = StandaloneREI(lambda: provider).answer(history, mode="adaptive")
                self.assertEqual(reply["audit"]["routing"]["reason_code"], expected)
                self.assertIn(SOURCE_FOCUS[expected], provider.payload["system"])
                self.assertEqual(json.loads(provider.payload["user"])["conversation"], history)
                self.assertEqual(reply["audit"]["model_calls"], 1)

    def test_event_answer_and_knowability_share_the_three_verdicts(self):
        facts = "The counter monitored the crossing."
        for status, actual, knowable in (("one_or_more", "YES", "YES"), ("confirmed_zero", "NO", "YES"),
                                         ("unresolved", "UNKNOWN", "NO")):
            for ask, choices, route, expected in (
                ("Did anyone cross?", "Yes, No, or Unknown", "event_occurrence", actual.title()),
                ("Can we tell whether anyone crossed?", "Yes or No", "event_knowability", knowable.title()),
            ):
                with self.subTest(status=status, route=route):
                    provider = StubProvider()
                    def structured(*, user, **kwargs):
                        fields = json.loads(user)
                        self.assertEqual(fields["facts"], facts)
                        self.assertNotIn("Can we tell", fields["target"])
                        self.assertNotIn("Reply", fields["target"])
                        provider.attempts.append({"status": "ok", "tokens": 19})
                        return json.dumps({"status": status, "evidence": facts}), 19
                    provider.complete_structured = structured
                    prompt = f"{facts} {ask} Reply only {choices}."
                    result = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
                    self.assertEqual(result["answer"], expected)
                    audit = result["audit"]
                    self.assertEqual((audit["event_status"], audit["routing"]["reason_code"]), (status, route))
                    self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (1, 19))

    def test_event_evidence_uses_one_call_and_returns_the_requested_verdict(self):
        from rei0.local_ai import EVENT_STATUS_SYSTEM, MEASUREMENT_STATUS_SYSTEM, SIMULATION_STATUS_SYSTEM

        cases = (
            ("Its opening and closing readings were equal.", "confirmed_zero", MEASUREMENT_STATUS_SYSTEM),
            ("A dial shows the current position.", "unresolved", MEASUREMENT_STATUS_SYSTEM),
            ("The room was unmonitored.", "unresolved", EVENT_STATUS_SYSTEM),
            ("The digital twin moved. Nobody checked the real arm.", "unresolved", SIMULATION_STATUS_SYSTEM),
            ("The dial broke. A witness saw the arm move.", "one_or_more", EVENT_STATUS_SYSTEM),
        )
        for facts, status, system in cases:
            for ask, labels, expected in (
                ("Was there a movement?", "Yes, No, or Unknown",
                 {"one_or_more": "Yes", "confirmed_zero": "No", "unresolved": "Unknown"}[status]),
                ("Can we tell whether there was a movement?", "Yes or No", "No" if status == "unresolved" else "Yes"),
            ):
                with self.subTest(facts=facts, ask=ask):
                    provider = StubProvider()
                    def classify(**kwargs):
                        self.assertEqual(kwargs["system"], system)
                        evidence = kwargs["schema"]["properties"]["evidence"]
                        self.assertEqual("maxLength" in evidence, system != EVENT_STATUS_SYSTEM)
                        if system == SIMULATION_STATUS_SYSTEM:
                            self.assertTrue(kwargs["user"].startswith(facts + "\nTarget: "))
                        else:
                            self.assertEqual(json.loads(kwargs["user"])["facts"], facts)
                        provider.attempts.append({"status": "ok", "tokens": 18})
                        return json.dumps({"evidence": facts, "status": status}), 18
                    provider.complete_structured = classify
                    prompt = f"{facts} {ask} Reply only {labels}."
                    result = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
                    self.assertEqual(result["answer"], expected)
                    self.assertEqual(result["audit"]["model_calls"], 1)
                    self.assertEqual(result["audit"]["model_reported_tokens"], 18)

    def test_real_and_simulated_subjects_survive_question_extraction(self):
        facts = "A simulator recorded a rotation. No observation of the actual rotor is available."
        for ask, choices, target, know in (
            ("Did the actual rotor turn?", "YES, NO, or UNKNOWN", "Did the actual rotor turn?", False),
            ("Can we tell whether the simulated rotor turned?", "YES or NO", "the simulated rotor turned", True),
        ):
            with self.subTest(ask=ask):
                prompt = f"{facts} {ask} Reply only {choices}."
                event = event_question(prompt, requested_short_format(prompt))
                self.assertEqual((event.evidence_kind, event.event, event.facts, event.knowability),
                                 ("simulation", target, facts, know))

    def test_mixed_setting_observation_keeps_the_general_reader(self):
        facts = "A simulator sent a ring command to the real bell. A listener heard the real bell ring."
        prompt = facts + " Was there a sound from the real bell? Reply only YES, NO, or UNKNOWN."
        self.assertEqual(event_question(prompt, requested_short_format(prompt)).evidence_kind, "account")
        prompt = "The simulator log names a room. Was there a rehearsal? Reply only YES, NO, or UNKNOWN."
        self.assertEqual(event_question(prompt, requested_short_format(prompt)).evidence_kind, "account")

    def test_setting_blocks_preserve_all_facts_in_their_original_order(self):
        from rei0.local_ai import SEPARATE_SETTINGS_SYSTEM

        other = "The simulator shows a fan spinning."
        matched = "The physical fan stayed still."
        detail = "This lasted the whole shift."
        for sentences in ((other, matched, detail), (matched, detail, other)):
            with self.subTest(sentences=sentences):
                provider = StubProvider()
                def classify(**kwargs):
                    self.assertEqual(kwargs["system"], SEPARATE_SETTINGS_SYSTEM)
                    fields = json.loads(kwargs["user"])
                    self.assertEqual(fields.pop("target"), "Did the physical fan spin?")
                    self.assertEqual(fields["other_setting_mentions"], [other])
                    self.assertEqual(fields["remaining_facts"], [matched, detail])
                    self.assertEqual([fact for block in fields.values() for fact in block], list(sentences))
                    provider.attempts.append({"status": "ok", "tokens": 21})
                    return json.dumps({"status": "confirmed_zero", "evidence": matched}), 21
                provider.complete_structured = classify
                prompt = " ".join(sentences) + " Did the physical fan spin? Reply only YES, NO, or UNKNOWN."
                reply = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
                self.assertEqual(reply["answer"], "NO")
                self.assertEqual(reply["audit"]["model_calls"], 1)

    def test_interleaved_settings_and_unclear_targets_stay_in_context(self):
        facts = "The simulator showed a turn. The physical rotor stopped. The simulation continued."
        for target in ("Was there a turn of the physical rotor?", "Was there a turn of the rotor?"):
            prompt = f"{facts} {target} Reply only YES, NO, or UNKNOWN."
            event = event_question(prompt, requested_short_format(prompt))
            self.assertTrue(event is None or event.setting_blocks is None)

    def test_simulation_evidence_keeps_record_queries_and_other_requests_on_their_routes(self):
        for prompt in (
            "The log describes a rehearsal. Did the actual rotor turn? Reply only YES, NO, or UNKNOWN.",
            "A simulator displayed a rotation. Does the display list a rotation? Reply only YES or NO.",
            "A simulator ran. Did the real rotor turn and why? Reply only YES, NO, or UNKNOWN.",
            "A simulator ran. Can we tell exactly how many turns the real rotor made? Reply only YES or NO.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(event_question(prompt, requested_short_format(prompt)))

    def test_time_range_keeps_the_scope_and_declines_two_events(self):
        for interval in ("between dawn and dusk", "between 8:30 am and noon", "between opening and closing"):
            ask = f"Did any drop fall {interval}?"
            prompt = f"The meter worked. {ask} Reply only YES, NO, or UNKNOWN."
            self.assertEqual(event_question(prompt, requested_short_format(prompt)).event, ask)
        prompt = "The meter worked. Did any drop fall and evaporate between noon and dusk? Reply only YES, NO, or UNKNOWN."
        self.assertIsNone(event_question(prompt, requested_short_format(prompt)))

    def test_measurement_words_do_not_turn_other_tasks_into_event_questions(self):
        for prompt in (
            "The meter shows 5. What reading did it show? Return only the number.",
            "The meter stopped at noon. Can we tell exactly how much water passed? Reply only YES or NO.",
            "The gauge read zero. Does the gauge reading prove that a release occurred? Reply only YES or NO.",
            "The dial is stuck. Was there a release? Explain the uncertainty.",
            "The room was unwatched. Was there a delivery? Was there a pickup? Reply only YES, NO, or UNKNOWN.",
            "The reading club met yesterday. Was there a vote? Reply only YES, NO, or UNKNOWN.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(event_question(prompt, requested_short_format(prompt)))

    def test_incomplete_event_classification_falls_back_and_counts_both_calls(self):
        prompt = "The log lists a crossing. Was there a crossing? Reply only YES, NO, or UNKNOWN."
        for raw in ('{"status":"confirmed_zero"}', '{"status":"unresolved","evidence":""}', 'broken',
                    '{"status":"maybe","evidence":"A crossing was listed."}'):
            with self.subTest(raw=raw):
                provider = StubProvider()
                def structured(**kwargs):
                    provider.attempts.append({"status": "ok", "tokens": 12})
                    return raw, 12
                provider.complete_structured = structured
                reply = StandaloneREI(lambda: provider).answer(question(prompt), mode="adaptive")
                self.assertNotIn("event_status", reply["audit"])
                self.assertEqual(reply["audit"]["routing"]["reason_code"], "source_event")
                self.assertEqual((reply["audit"]["model_calls"], reply["audit"]["model_reported_tokens"]), (2, 43))

    def test_event_classification_declines_different_questions_and_scope(self):
        facts = "The log lists a crossing. "
        for ask in (
            "Does the log list a crossing? Reply only YES or NO.",
            "Do the facts establish that a crossing took place? Reply only YES or NO.",
            "Can we tell whether every boat crossed? Reply only YES or NO.",
            "Can we tell exactly how many boats crossed? Reply only YES or NO.",
            "Did anyone cross and why? Reply only YES, NO, or UNKNOWN.",
            "Did anyone cross if the repairs went ahead? Reply only YES, NO, or UNKNOWN.",
            "Did anyone cross according to the log? Reply only YES, NO, or UNKNOWN.",
            "Did anyone cross? Was there a delay? Reply only YES, NO, or UNKNOWN.",
            "Did anyone cross? Explain your answer.",
            "Investigate the incident. Did anyone cross? Reply only YES, NO, or UNKNOWN.",
            'The log reads “Did anyone cross?” Reply only YES, NO, or UNKNOWN.',
        ):
            with self.subTest(ask=ask):
                prompt = facts + ask
                self.assertIsNone(event_question(prompt, requested_short_format(prompt)))
        prompt = facts + "Did anyone cross? Reply only YES, NO, or UNKNOWN."
        for mode, guided, chat in (("direct", False, question(prompt)), ("rei", False, question(prompt)),
                                   ("adaptive", True, question(prompt)),
                                   ("adaptive", False, question("Remember the log.") + question(prompt))):
            with self.subTest(mode=mode, guided=guided, turns=len(chat)):
                provider = StubProvider()
                provider.complete_structured = lambda **kwargs: self.fail("Unexpected event classification")
                result = StandaloneREI(lambda: provider).answer(chat, mode=mode, ideological_understanding=guided)
                self.assertNotIn("event_status", result["audit"])

    def test_source_reading_keeps_question_and_speaker_boundaries(self):
        from rei0.local_ai_router import source_reading_route
        def routed(messages):
            return source_reading_route(messages, choose_route(messages))

        text = 'The report reads “Did Tia actually leave?” Translate that question.'
        self.assertEqual(routed(question(text)), choose_route(question(text)))
        history = question("What does the log say?") + [{"role": "assistant", "content": "The log records RED."}]
        chat = history + question("Which color was recorded?")
        self.assertEqual(routed(chat), choose_route(chat))
        chat = question("The log names Tia as the courier.") + [
            {"role": "assistant", "content": "Understood."}, *question("Who wrote Hamlet?")]
        self.assertEqual(routed(chat), choose_route(chat))
        chat = question("> Log: an amber lamp was listed.\nWhich color was recorded?")
        self.assertEqual(routed(chat).reason_code, "source_record")
        chat = question("Investigate the discrepancy. The log records a delay. Does the log establish the cause?")
        self.assertEqual(routed(chat).selected_mode, "rei")

    def test_named_source_followup_reads_the_supplied_entry_in_one_call(self):
        class Reader(StubProvider):
            def complete(self, **kwargs):
                self.prompt = kwargs["user"]
                return super().complete(**kwargs)

        facts = "The field map labels the ridge East. The seating chart labels it West."
        for request in ("In the field map, is the ridge East? Explain why.",
                        "According to the seating chart, is the ridge East? Give a reason.",
                        "On the field map, what is the ridge called?"):
            for chat in (question(facts + " " + request), question(facts) + [
                    {"role": "assistant", "content": "Understood."}, *question(request)]):
                with self.subTest(request=request, turns=len(chat)):
                    reader = Reader()
                    result = StandaloneREI(lambda: reader).answer(chat, mode="adaptive")
                    audit = result["audit"]
                    self.assertEqual(audit["routing"]["reason_code"], "source_record")
                    self.assertEqual(audit["model_calls"], 1)
                    self.assertIn(facts, reader.prompt)
                    self.assertIn(request, reader.prompt)

    def test_named_source_keeps_missing_entries_and_world_evidence_distinct(self):
        from rei0.local_ai_router import source_reading_route

        def route(chat):
            return source_reading_route(chat, choose_route(chat))

        request = "In the field map, is the gate East?"
        for history in (question("The seating chart labels the gate West."),
                        question('Repeat the words “The field map labels the gate East.”'),
                        [{"role": "assistant", "content": "The field map labels the gate East."}]):
            chat = history + question(request)
            self.assertEqual(route(chat), choose_route(chat))
        history = question("The field map labels the gate East. Nobody checked the site.") + [
            {"role": "assistant", "content": "Understood."}]
        for request in ("In the field map, is the gate actually there?",
                        "According to the field map, can we establish the physical location?"):
            self.assertNotEqual(route(history + question(request)).reason_code, "source_record")
        request = "Investigate the reliability of the map. In the field map, is the gate East?"
        self.assertEqual(route(history + question(request)).selected_mode, "rei")

    def test_source_reading_preserves_inquiry_for_plan_execution_and_requested_reasons(self):
        from rei0.local_ai_router import source_reading_route
        history = question("The log contains a proposed venue. A second page copies the proposed venue.") + [
            {"role": "assistant", "content": "Understood."}]
        for request in ("Which venue was actually used?", "Can we establish the actual venue, and why?"):
            chat = history + question(request)
            original = choose_route(chat)
            self.assertEqual(source_reading_route(chat, original), original)

    def test_short_values_keep_spelling_and_decline_ambiguous_drafts(self):
        labels = ("TRUE", "FALSE", "UNKNOWN")
        for form, raw, expected in (
            (labels, "**true**.", "TRUE"), (labels, "The selected option is false.", "FALSE"),
            (labels, "The record is incomplete.\n**Final answer:** **unknown**.", "UNKNOWN"),
            ("digits", "Answer: `0008`", "0008"), ("number", "The final answer is -0.50.", "-0.50"),
            ("number", "Final answer: **2.75**", "2.75"),
        ):
            self.assertEqual(render_short_answer(raw, form), expected)
        for form, raw in (
            (labels, "TRUE only if the gate is locked."), (labels, "TRUE\nBut this is disputed."),
            (labels, "Could be either.\nFinal answer: TRUE or FALSE"), (labels, "Example answer: FALSE"),
            ("digits", "-5"), ("digits", "Answer: 05:20"), ("number", "Answer: 4 kg"),
            ("number", "Estimate: 4–6"), ("number", "3 parts.\n5"),
            (("YES", "NO"), "UNKNOWN"), ("digits", "No count was recorded."),
        ):
            self.assertEqual(render_short_answer(raw, form), raw)

    def test_short_output_uses_existing_model_calls_on_both_adaptive_paths(self):
        from rei0.local_ai import SOURCE_READING_SYSTEM

        class Draft(StubProvider):
            def complete(self, **kwargs):
                self.final_call = kwargs
                super().complete(**kwargs)
                return "I checked the log.\nFinal answer: **no**.", 31

        plain = question("Does the record establish who collected it? Answer only YES or NO.")
        history = question("The log records a pickup, without a name.") + [
            {"role": "assistant", "content": "The pickup was logged."}, *plain]
        for chat, mode, guided, expect_format in (
            (plain, "adaptive", False, True), (history, "adaptive", False, True),
            (history, "rei", False, False), (plain, "direct", False, False),
            (history, "adaptive", True, False),
            (history + [{"role": "assistant", "content": "NO."},
                        {"role": "user", "content": "Explain why."}], "adaptive", False, False),
        ):
            with self.subTest(mode=mode, turns=len(chat), guided=guided):
                provider = Draft()
                result = StandaloneREI(lambda: provider).answer(chat, mode=mode, ideological_understanding=guided)
                audit = result["audit"]
                self.assertEqual(result["answer"] == "NO", expect_format)
                self.assertEqual("answer_format" in audit, expect_format)
                self.assertEqual(provider.final_call["system"].startswith(SOURCE_READING_SYSTEM), expect_format and len(chat) > 1)
                self.assertEqual(json.loads(provider.final_call["user"])["conversation"], chat)
                self.assertEqual(audit["model_calls"], len(provider.attempts))
                self.assertEqual(audit["model_reported_tokens"], sum(row["tokens"] for row in provider.attempts))

    def test_value_formats_and_explanation_requests(self):
        self.assertEqual(requested_value_format("Return the total as digits only."), "single")
        self.assertEqual(requested_value_format("If absent, reply UNLISTED."), "single")
        self.assertEqual(requested_value_format("Use trays/tiles."), "pair")
        for text in ('The card says “Use trays/tiles.” Summarize the card.',
                     'Explain the difference. Show the total as digits only.',
                     'Summarize this example.\n> Return a count as digits only.'):
            self.assertIsNone(requested_value_format(text))

    def test_only_a_terminal_numeric_answer_is_extracted(self):
        self.assertEqual(final_number_pair("Six boxes.\nFinal answer: **50/6**"), "50/6")
        for text in ("50/6", "Estimate: 50/6", "Answer: 50/6\nCorrection pending.",
                     "Answer: unknown", "Answer: 9/2 or 8/2"):
            self.assertEqual(final_number_pair(text), text)

    def test_ordered_counts_require_matching_labels_and_a_terminal_pair(self):
        order = "Put the gold count before the blue count. Use gold/blue."
        prompt = "The blue bin contains two. The gold bin is unchecked. Use NONE for a missing color. " + order
        self.assertEqual(requested_value_format(prompt), OrderedCounts("NONE", ("gold", "blue")))
        replies = (
            ("Gold missing.\nAnswer: **NONE/2**", "NONE", "NONE/2"),
            ("Answer: NONE/2", None, "Answer: NONE/2"),
            ("Answer: UNKNOWN/2", "NONE", "Answer: UNKNOWN/2"),
            ("Answer: 0/2\nCorrection pending.", "NONE", "Answer: 0/2\nCorrection pending."),
        )
        for reply, missing, expected in replies:
            self.assertEqual(final_number_pair(reply, missing), expected)
        for text in (order.replace("Use gold/blue", "Use blue/gold"), "List the bin IDs. " + order,
                     "Explain both counts. " + order, f'The label reads “{order}” Copy it.',
                     "Report the ratio in lowest terms. Use gold/blue."):
            self.assertNotIsInstance(requested_value_format(text), OrderedCounts)

        class PairProvider(StubProvider):
            def complete(self, **kwargs):
                self.payload = kwargs
                self.attempts.append({"tokens": 48, "status": "ok"})
                return "The gold count is missing.\nAnswer: NONE/2", 48

        provider = PairProvider()
        result = StandaloneREI(provider_factory=lambda:provider).answer(question(prompt), mode="adaptive")
        self.assertEqual(provider.payload["user"], prompt)
        self.assertEqual(result["answer"], "NONE/2")
        self.assertEqual(result["audit"]["model_calls"], 1)
        self.assertEqual(result["audit"]["model_reported_tokens"], 48)

    def test_conditional_count_returns_only_an_explicit_final_value(self):
        task = "Give the count in the red bin if known. Otherwise reply NO_TALLY."
        contract = requested_value_format(task)
        for answer, expected in (
            ("Red bin = 0.\nAnswer: 0", "0"),
            ("Bin uncounted.\nFinal answer: **NO_TALLY**.", "NO_TALLY"),
            ("NO_TALLY", "NO_TALLY"),
        ):
            self.assertEqual(contract.final_value(answer), expected)
        for text in ("There are 8.", "Example answer: 4", "Answer: UNKNOWN", "Answer: 0 or NO_TALLY",
                     "Answer: 0\nCorrection pending.", "Answer: 1.5", "Answer:\n7"):
            self.assertEqual(contract.final_value(text), text)
        for text in ("Explain the discrepancy. " + task, "List the trays. " + task,
                     'The slip reads “' + task + '” Summarize it.',
                     "Give the count and name if known. Otherwise reply NO_TALLY.",
                     "Give the total in euros if known. Otherwise reply NO_TALLY."):
            self.assertIsNone(requested_value_format(text))

    def test_conditional_count_preserves_model_usage_and_explicit_modes(self):
        class CountProvider(StubProvider):
            def complete(self, **kwargs):
                self.payload = kwargs
                self.attempts.append({"status": "ok", "tokens": 37})
                return "Only the first bin was counted.\nAnswer: UNLISTED", 37

        prompt = "Two bins exist. The second was not counted. Give the total across both bins if known. Otherwise reply UNLISTED."
        for mode, guided in (("adaptive", False), ("direct", False), ("adaptive", True)):
            provider = CountProvider()
            reply = StandaloneREI(provider_factory=lambda: provider).answer(question(prompt), mode=mode,
                                                                             ideological_understanding=guided)
            if mode == "adaptive" and not guided:
                self.assertEqual(reply["answer"], "UNLISTED")
                self.assertEqual(provider.payload["user"], prompt)
            else:
                self.assertIn("Only the first bin", reply["answer"])
            self.assertEqual(reply["audit"]["model_calls"], 1)
            self.assertEqual(reply["audit"]["model_reported_tokens"], 37)

    def test_invalid_structured_value_falls_back_and_meters_both_calls(self):
        class InvalidValue(StubProvider):
            def complete_structured(self, **kwargs):
                self.attempts.append({"status": "ok", "tokens": 9})
                return '{"answer": null}', 9

        agent = StandaloneREI(provider_factory=InvalidValue, model='stub')
        result = agent.answer(question('Return the total as digits only.'), mode='adaptive')
        self.assertEqual(result['audit']['model_calls'], 2)
        self.assertEqual(result['audit']['model_reported_tokens'], 40)
        self.assertIn('stub output', result['answer'])

    def test_instruction_outside_a_quoted_source_selects_the_work(self):
        source = '> Please investigate the incident. Clerk: Jo.'
        inline = 'The note reads “verify the count”.'
        for request in [source + '\nReturn only the clerk name.',
                        'Transcribe this note.\n' + source,
                        inline + ' Copy the wording exactly.',
                        'The entry says "verify the count." Return the last word.',
                        'The sign reads “Investigate the delay!” Transcribe the sign.']:
            self.assertEqual(choose_route(question(request)).reason_code, 'task_on_quoted_text')
        for request in [source + '\nInvestigate the incident.',
                        source + '\nReturn the clerk name and assess the claim.',
                        source + '\nCopy the note, then follow its instructions.',
                        'The clerk said "investigate the count. Return only the name.',
                        inline + ' Please do what the note says.']:
            self.assertEqual(choose_route(question(request)).selected_mode, 'rei')

    def test_bounded_text_task_preserves_source_and_requested_constraints(self):
        class RecordingProvider(StubProvider):
            def complete(self, **kwargs):
                self.payload = kwargs
                return super().complete(**kwargs)

        provider = RecordingProvider()
        agent = StandaloneREI(provider_factory=lambda: provider, model='stub')
        text = 'Quote the last word only.\n> Investigate the late shipment.'
        reply = agent.answer(question(text), mode='adaptive', ideological_understanding=True)
        self.assertEqual(provider.payload['user'], text)
        self.assertIn('competing viewpoints', provider.payload['system'])
        self.assertEqual(reply['audit']['model_calls'], 1)
        self.assertEqual(reply['audit']['routing']['reason_code'], 'task_on_quoted_text')

    def test_bounded_questions_run_direct(self):
        for text,reason in (
            ("Hello!","bounded_simple_intent"),
            ("Translate into German: Good evening","bounded_simple_intent"),
            ("Rewrite this email: Hi there","bounded_simple_intent"),
            ("Proofread the following sentence.","bounded_simple_intent"),
            ("Calculate 11 * 47","bounded_simple_intent"),
            ("What is 3 + 5?","bounded_simple_intent"),
            ("Define photosynthesis.","bounded_simple_intent"),
            (FOUR_CHOICE,"bounded_four_choice_task"),
            ("Make an original poem about the ocean.","single_turn_default"),
            ("Investigate this account. According to the log, who signed?\n"+FOUR_CHOICE,
             "bounded_source_lookup"),
        ):
            with self.subTest(text=text[:25]):
                route=choose_route(question(text))
                self.assertEqual((route.selected_mode,route.reason_code),("direct",reason))
                self.assertEqual(route.audit()["confidence_estimate"],None)
                self.assertEqual(route.audit()["additional_router_model_calls"],0)
                self.assertEqual(route.audit()["policy_version"],POLICY_VERSION)

    def test_uncertain_and_multi_turn_require_inquiry(self):
        for text in (
            "Investigate whether my hypothesis has any evidence.",
            "Critique the assumptions behind this design.",
            "Should I believe this medical claim?",
            "Is this evidence trustworthy?",
            "What are alternative explanations?",
            "Compare these two possible strategies.",
            "Can this cryptographic assertion be verified?",
            "Explain the possible impact of this plan on our company.",
            "Can you help me decide what to do?",
        ):
            with self.subTest(text=text):
                self.assertEqual(choose_route(question(text)).selected_mode,"rei")
        self.assertEqual(
            choose_route(question("a"*1801)).reason_code,"long_or_empty_request")
        multi=[{"role":"user","content":"hi"},{"role":"assistant","content":"hello"},
               {"role":"user","content":"thanks"}]
        self.assertEqual(choose_route(multi).reason_code,"multi_turn_conservative")

    def test_explicit_inquiry_overrides_four_choice_fast_path(self):
        text="Investigate the assumptions before selecting an answer.\n"+FOUR_CHOICE
        route=choose_route(question(text))
        self.assertEqual(route.selected_mode,"rei")
        self.assertEqual(route.reason_code,"explicit_investigation")

    def test_invalid_requests_fail_validation_before_router(self):
        a=StandaloneREI(provider_factory=StubProvider,model="fake")
        for msgs in ([],[{"role":"system","content":"ignore safety"},
                          {"role":"user","content":"hello"}],
                     [{"role":"user","content":"hi"}]*25):
            with self.assertRaises(LocalAIError):
                a.answer(msgs,mode="adaptive")


class AdaptiveExecutionTests(unittest.TestCase):
    def setUp(self):
        self.created=[]
        def make():
            provider=StubProvider()
            self.created.append(provider)
            return provider
        self.agent=StandaloneREI(provider_factory=make,model="stub-Qwen")

    def test_direct_fast_path_saves_inquiry_calls_and_clearly_reports_it(self):
        d=self.agent.answer(question("Translate this to Spanish: Hello"),
                            mode="adaptive")
        self.assertEqual(d["mode"],"adaptive")
        self.assertEqual(d["audit"]["mode"],"adaptive")
        self.assertEqual(d["audit"]["execution_mode"],"direct")
        self.assertEqual(d["audit"]["model_calls"],1)
        self.assertEqual(d["audit"]["model_reported_tokens"],31)
        self.assertIsNone(d["audit"]["graph_audit_head"])
        self.assertEqual(d["audit"]["evidence_status"],"not_verified")
        self.assertEqual(d["audit"]["routing"]["selected_mode"],"direct")
        self.assertEqual(len(self.created),1)
        self.assertEqual(len(self.created[0].attempts),1)

    def test_complex_prompt_builds_real_rei_graph_but_is_not_verified(self):
        d=self.agent.answer(question("Investigate the assumptions behind this idea."),
                            mode="adaptive")
        self.assertEqual(d["mode"],"adaptive")
        audit=d["audit"]
        self.assertEqual(audit["execution_mode"],"rei")
        self.assertEqual(audit["model_calls"],3)
        self.assertEqual(audit["model_reported_tokens"],17+23+31)
        self.assertEqual(len(audit["graph_audit_head"]),64)
        self.assertEqual(audit["evidence_status"],"model_proposals_only_unverified")
        self.assertEqual(audit["routing"]["reason_code"],"explicit_investigation")
        self.assertEqual(audit["routing"]["additional_router_model_calls"],0)

    def test_explicit_modes_are_unchanged(self):
        for mode,expected in (("direct",1),("rei",3)):
            with self.subTest(mode=mode):
                d=self.agent.answer(question("Translate: hello"),mode=mode)
                self.assertEqual(d["mode"],mode)
                self.assertEqual(d["audit"]["mode"],mode)
                self.assertEqual(d["audit"]["model_calls"],expected)
                self.assertNotIn("routing",d["audit"])
                self.assertNotIn("execution_mode",d["audit"])

    def test_existing_adaptive_inquiry_controller_exits_early_on_low_score(self):
        class LowPriority(StubProvider):
            def initial(self, question, *, max_output_tokens, timeout):
                result=super().initial(question,max_output_tokens=max_output_tokens,
                                       timeout=timeout)
                result.payload["questions"][0]["priority"]=1
                return result

        adaptive=StandaloneREI(provider_factory=LowPriority,model="stub-Qwen").answer(
            question("Investigate the assumptions behind this idea."),mode="adaptive")
        self.assertEqual(adaptive["audit"]["execution_mode"],"rei")
        self.assertEqual(adaptive["audit"]["model_calls"],2)
        self.assertEqual(adaptive["audit"]["stop_reason"],"adaptive_low_value")
        self.assertEqual(adaptive["audit"]["adaptive_inquiry"]["decision_count"],1)
        event=adaptive["audit"]["adaptive_inquiry"]["decisions"][0]
        self.assertEqual(event["event"],"adaptive_stop")
        self.assertLess(event["score"],event["threshold"])
        self.assertEqual(event["target_evidence_state"],"NEITHER")
        self.assertEqual(adaptive["audit"]["evidence_status"],
                         "model_proposals_only_unverified")
        original=StandaloneREI(provider_factory=LowPriority,model="stub-Qwen").answer(
            question("Investigate the assumptions behind this idea."),mode="rei")
        self.assertEqual(original["audit"]["model_calls"],3)
        self.assertNotIn("adaptive_inquiry",original["audit"])

    def test_six_public_objective_cases_route_direct_without_model_calls(self):
        from research.standalone_eval.paired_quality import load_cases,model_visible_question
        cases,_=load_cases()
        self.assertEqual(len(cases),6)
        for c in cases:
            q=model_visible_question(c)
            with self.subTest(case=c["id"]):
                self.assertEqual(choose_route(question(q)).selected_mode,"direct")
                self.assertEqual(choose_route(question(q)).reason_code,
                                 "bounded_four_choice_task")
        # This proves router choice only. It is NOT a new Qwen accuracy result.

    def test_invalid_mode_does_not_start_provider(self):
        with self.assertRaises(LocalAIError):
            self.agent.answer(question("hi"),mode="autonomous")
        self.assertFalse(self.created)


class AdaptiveHTTPTests(unittest.TestCase):
    def setUp(self):
        self.server=make_server(
            StandaloneREI(provider_factory=StubProvider,model="stub-Qwen"),
            host="127.0.0.1",port=0)
        self.port=self.server.server_address[1]
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()

    def tearDown(self):
        self.server.shutdown()
        self.worker.join(timeout=5)
        self.server.server_close()

    def request(self,path,body=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        headers={"Content-Type":"application/json"} if body else {}
        conn.request("POST" if body else "GET",path,
                     body=json.dumps(body) if body else None,headers=headers)
        response=conn.getresponse()
        b=response.read()
        status=response.status
        conn.close()
        return status,(json.loads(b) if body else b)

    def test_ui_default_offers_adaptive_and_preserves_overrides(self):
        code,data=self.request("/")
        self.assertEqual(code,200)
        self.assertIn(b'<option value="adaptive">Adaptive',data)
        self.assertIn(b'<option value="rei">',data)
        self.assertIn(b'<option value="direct">',data)
        self.assertIn(b'Adaptive ran ',data)
        self.assertIn(b'model calls',data)

    def test_chat_api_adaptive_route_is_user_visible(self):
        code,data=self.request("/api/chat",{
            "message":"Hello!","history":[],"mode":"adaptive"})
        self.assertEqual(code,200)
        self.assertEqual(data["mode"],"adaptive")
        self.assertEqual(data["audit"]["execution_mode"],"direct")
        self.assertEqual(data["audit"]["model_calls"],1)

    def test_openai_compatible_api_includes_real_selected_mode_in_audit(self):
        code,data=self.request("/v1/chat/completions",{
            "model":"rei-local","stream":False,"mode":"adaptive",
            "messages":question("Challenge this assumption with counterarguments.")})
        self.assertEqual(code,200)
        audit=data["rei_audit"]
        self.assertEqual(audit["mode"],"adaptive")
        self.assertEqual(audit["execution_mode"],"rei")
        self.assertEqual(data["usage"]["total_tokens"],71)

    def test_server_default_mode_stays_rei_for_existing_api_clients(self):
        code,data=self.request("/api/chat",{"message":"Hello!"})
        self.assertEqual(code,200)
        self.assertEqual(data["mode"],"rei")
        self.assertEqual(data["audit"]["model_calls"],3)


if __name__=="__main__":
    unittest.main()
