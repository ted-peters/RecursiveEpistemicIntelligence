"""Combined updates and reads share one real user message in Adaptive REI."""
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode


BLUE, RED = "bolts in the blue box", "bolts in the red box"
DAY, TIME, ROOM = "the meeting day", "the meeting time", "the meeting room"
OFFICE = "Where is the project lead’s office?"
TOTAL = "How many bolts are in the blue and red boxes?"
PAIR = "The blue box has 8 bolts and the red one has 5"


class CombinedMessageTests(unittest.TestCase):
    def ask(self, *lines, saved=(), status="current", turns=(1,), sources=()):
        profile = decode([dict(label=k, value=v) for k, v in saved])
        history = []
        for text in lines:
            if history:
                history.append(dict(role="assistant", content="The meeting is in Room Apricot."))
            history.append(dict(role="user", content=text))
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        output = engine.answer(history, mode="adaptive", saved_facts=profile)
        audit = output["audit"]
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["evidence_status"], "not_verified")
        self.memory = audit["conversation_memory"]
        self.assertEqual(self.memory["source_turns"], list(turns))
        self.assertEqual(self.memory["saved_sources"], list(sources))
        self.assertEqual(self.memory["status"], status)
        self.assertNotIn("Apricot", json.dumps(self.memory))
        return output["answer"]

    def check_update(self, learned, used, offered, turn=1):
        memory = self.memory
        self.assertEqual([f["label"] for f in memory["learned"]], list(learned))
        self.assertEqual({e["turn"] for f in memory["learned"] for e in f["entries"]}, {turn})
        self.assertEqual([f["label"] for f in memory["facts"]], list(used))
        self.assertNotIn("save_candidate", memory)
        self.assertEqual(dict(decode(memory["save_candidates"])),
                         dict(decode([dict(label=k, value=v) for k, v in offered.items()])))
        self.assertTrue(memory["explanation"].strip())
        self.assertNotIn("{", memory["explanation"])

    def test_named_total_and_shorthand_use_one_source(self):
        for separator in (". ", "!\n", "\n", "; ", ", ", ", so ", " and "):
            with self.subTest(separator=separator):
                self.assertIn("13 bolts", self.ask(PAIR + separator + TOTAL))
                self.check_update([BLUE, RED], [BLUE, RED], {BLUE: "8", RED: "5"})
                self.assertEqual(self.memory["calculation"], "8 + 5 = 13")
                for phrase in ("8", "5", "blue box", "red box", "this message"):
                    self.assertIn(phrase, self.memory["explanation"])

    def test_new_information_can_exceed_what_the_answer_needs(self):
        intro = "My name is Nora. My favourite colour is moss green. Could you tell me which color I like best?"
        name, color = "your name", "your favorite color"
        self.assertEqual(self.ask(intro), "Your favorite color is moss green.")
        self.check_update([name, color], [color], {name: "Nora", color: "moss green"})
        self.assertNotIn("Nora", self.memory["explanation"])
        self.assertIn("Nora", self.ask(intro, "What name did I give you?"))
        self.assertNotIn("learned", self.memory)
        self.assertNotIn("save_candidates", self.memory)

    def test_single_question_without_terminal_punctuation(self):
        self.assertEqual(self.ask("My favorite color is teal. What's my favorite color"), "Your favorite color is teal.")
        self.check_update(["your favorite color"], ["your favorite color"], {"your favorite color": "teal"})

    def test_role_lookup_with_either_half_saved_or_in_chat(self):
        lead, office = "the project lead", "mira's office"
        role = "Mira leads the project."
        detail = "Mira’s office is Birch. "
        expected = "The project lead is Mira. Mira's office is Birch."
        self.assertEqual(self.ask(role, detail + OFFICE, turns=(1, 3)), expected)
        self.check_update([office], [lead, office], {office: "Birch"}, turn=3)
        self.assertIn("message 1", self.memory["explanation"])
        for message, new, old in ((role + " " + OFFICE, (lead, "Mira"), (office, "Birch")),
                                  (detail + OFFICE, (office, "Birch"), (lead, "Mira"))):
            with self.subTest(message=message):
                self.assertEqual(self.ask(message, saved=[old], sources=[old[0]]), expected)
                self.check_update([new[0]], [lead, office], dict([new]))
                for phrase in ("Mira", "office", "saved memory", "this message"):
                    self.assertIn(phrase, self.memory["explanation"])

    def test_prior_chat_new_clauses_and_saved_detail_keep_distinct_sources(self):
        first = "The meeting day is Friday."
        next_line = "The meeting starts at noon. When and where is it?"
        answer = self.ask(first, next_line, saved=[(ROOM, "Oak")], sources=[ROOM], turns=(1, 3))
        for value in ("Friday", "noon", "Oak"):
            self.assertIn(value, answer)
        self.check_update([TIME], [DAY, TIME, ROOM], {TIME: "noon"}, turn=3)
        self.assertIn("Oak", self.ask(first, next_line, "And where?", saved=[(ROOM, "Oak")],
                                      sources=[ROOM], turns=()))

    def test_new_day_and_time_do_not_invent_a_location(self):
        text = "The meeting is Thursday at noon. Where is the meeting?"
        self.assertIn("confirmed", self.ask(text, status="unknown", turns=()))
        self.check_update([DAY, TIME], ["the meeting location"], {DAY: "Thursday", TIME: "noon"})
        self.assertIn("Thursday", self.ask(text, "And when?"))
        self.assertIn("noon", self.ask(text, "And when?"))

    def test_single_reference_requires_a_unique_target(self):
        self.assertIn("8 bolts", self.ask("The blue box has 8 bolts. How many now?"))
        self.assertIn("Tuesday", self.ask("The launch date is Tuesday. What is it now?"))
        for prompt in (PAIR + ". What is it?", "The meeting is Monday. The workshop is Friday. When is it?"):
            reader = Memory()
            self.assertIsNone(reader.apply(prompt, 1))
            self.assertFalse(reader.facts)

    def test_correction_replaces_exactly_one_operand(self):
        first = PAIR + ". " + TOTAL
        revised = "Correction: the red box has 4 bolts. " + TOTAL
        self.assertIn("12 bolts", self.ask(first, revised, turns=(1, 3)))
        self.assertEqual(self.memory["calculation"], "8 + 4 = 12")
        self.check_update([RED], [BLUE, RED], {RED: "4"}, turn=3)
        old, new = self.memory["facts"][1]["entries"]
        self.assertEqual(old, dict(turn=1, value="5", state="superseded", ended_turn=3))
        self.assertEqual(self.memory["learned"][0]["entries"], [new])
        self.assertIn("12 bolts", self.ask(first, revised, TOTAL, turns=(1, 3)))

    def test_conflicting_input_blocks_math_and_still_allows_other_saves(self):
        first = "The blue box has 3 bolts."
        both = PAIR + ". " + TOTAL
        self.assertIn("conflicting", self.ask(first, both, turns=(1, 3), status="conflict"))
        self.assertNotIn("calculation", self.memory)
        self.check_update([BLUE, RED], [BLUE, RED], {RED: "5"}, turn=3)
        self.assertIn("13 bolts", self.ask(first, both, "Correction: the blue box has 8 bolts.", TOTAL, turns=(3, 5)))

    def test_competing_saved_value_is_not_in_the_explanation_or_new_facts(self):
        saved = [(RED, "43"), (BLUE, "8"), ("your favorite color", "scarlet")]
        text = "The red box has 5 bolts. " + TOTAL
        self.assertIn("13 bolts", self.ask(text, saved=saved, sources=[BLUE]))
        self.check_update([RED], [BLUE, RED], {RED: "5"})
        self.assertNotRegex(self.memory["explanation"], "43|scarlet")
        self.assertNotIn("43", json.dumps(self.memory["learned"]))
        self.assertIn("51 bolts", self.ask(TOTAL, saved=saved, turns=(), sources=[BLUE, RED]))

    def test_ambiguous_meeting_keeps_follow_up_choice(self):
        saved = [("our meeting room", "Maple")]
        text = "The meeting is Friday in Room Pine. Where are we meeting?"
        self.assertIn("Do you mean", self.ask(text, saved=saved, status="unknown", turns=()))
        self.check_update([DAY, ROOM], [], {DAY: "Friday", ROOM: "Pine"})
        self.assertIn("Pine", self.ask(text, "The meeting.", saved=saved))
        self.assertIn("Maple", self.ask(text, "Our meeting.", saved=saved, turns=(), sources=["our meeting room"]))

    def test_limits_and_unsupported_question_never_change_existing_values(self):
        update = "Correction: the meeting room is Elm."
        for line in (update + " What do you remember?", update + " Show my facts?",
                     "The meeting time is 27:61\nWhy did it change",
                     update + (" The meeting is Wednesday." * 8) + " When is the meeting?",
                     update + " " * 1200 + " Where is the meeting?"):
            with self.subTest(line=line):
                reader = Memory([(ROOM, "Oak")])
                reader.apply(line, 1)
                self.assertEqual(reader.facts, {ROOM: reader.facts[ROOM]})
                self.assertEqual(reader.facts[ROOM].value, "Oak")
                self.assertEqual(len(reader.facts[ROOM].entries), 1)
