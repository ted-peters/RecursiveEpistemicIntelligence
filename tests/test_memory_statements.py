"""Integration checks for local, transactional extraction from a single user message."""
from itertools import permutations
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import Provider, turns


ROLE = "Mira leads the project and her office is Birch."
ASK = "Where is the project lead’s office?"
EVENT = "The meeting is on Wednesday at 3 PM in Room Oak."
WHEN = "When and where are we meeting?"
ROOM, DAY, TIME = "the meeting room", "the meeting day", "the meeting time"
LEAD, OFFICE = "the project lead", "mira's office"
SAVED = [{"label": ROOM, "value": "Cedar"}, {"label": "your favorite color", "value": "mauve"}]


class GroupedMemoryTests(unittest.TestCase):
    def ask(self, *lines, saved=(), status="current", chat=(1,), sources=()):
        messages = []
        for line in lines:
            if messages:
                messages.append(dict(role="assistant", content="The meeting is Friday at 4 PM in Room Plum."))
            messages.append(dict(role="user", content=line))
        output = StandaloneREI(lambda: self.fail("Unexpected model access")).answer(
            messages, mode="adaptive", saved_facts=decode(saved))
        audit = output["audit"]
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["evidence_status"], "not_verified")
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.memory = audit["conversation_memory"]
        self.assertEqual(self.memory["source_turns"], list(chat))
        self.assertEqual(self.memory["status"], status)
        self.assertEqual(self.memory["saved_sources"], list(sources))
        self.assertNotIn("Plum", json.dumps(self.memory))
        return output["answer"]

    def candidates(self):
        self.assertNotIn("save_candidate", self.memory)
        offers = self.memory["save_candidates"]
        self.assertEqual(len(offers), len({fact["label"] for fact in offers}))
        decode(offers)
        return {fact["label"]: fact["value"] for fact in offers}

    def test_role_and_pronoun_are_tied_to_the_original_message(self):
        for text in (ROLE, "Remember that Mira is the project lead. Her office is Birch.",
                     "The project lead is Mira, whose office is Birch.", "Mira leads the project. Mira's office is Birch."):
            with self.subTest(text=text):
                self.ask(text)
                self.assertEqual(self.candidates(), {LEAD: "Mira", OFFICE: "Birch"})
                self.assertEqual(self.ask(text, ASK), "The project lead is Mira. Mira's office is Birch.")
                self.assertNotIn("save_candidates", self.memory)
                for fact in self.memory["facts"]:
                    self.assertEqual(fact["entries"][0]["turn"], 1)

    def test_role_and_personal_details_survive_interleaving(self):
        text = "Robin manages our team and their office is Indigo. My name is Lila and my favourite colour is gold."
        self.ask(text)
        self.assertEqual(self.candidates(), {"our team manager": "Robin", "robin's office": "Indigo",
                                            "your name": "Lila", "your favorite color": "gold"})
        self.assertIn("Indigo", self.ask(text, EVENT, "Where is our team manager’s office?"))
        self.assertIn("gold", self.ask(text, EVENT, "Which color do I like best?"))

    def test_personal_intro_and_spelling(self):
        self.ask("I'm Nina, and my favourite colour is dark blue.")
        self.assertEqual(self.candidates(), {"your name": "Nina", "your favorite color": "dark blue"})

    def test_followup_in_same_paragraph_uses_the_immediate_subject(self):
        for line in ("The meeting is on Wednesday. It starts at 3 PM. It’s in Room Oak.",
                     "The meeting day is Wednesday, the time is 3 PM, and the room is Oak.",
                     "The meeting is Wednesday at 3 PM in Room Oak.", "The meeting room is Oak.\n"
                     "The meeting time is 3 PM.\n\nThe meeting day is Wednesday."):
            with self.subTest(line=line):
                self.ask(line)
                self.assertEqual(self.candidates(), {DAY: "Wednesday", TIME: "3 PM", ROOM: "Oak"})
                self.assertIn("Oak", self.ask(line, "And where?"))

    def test_multiple_topics_do_not_set_an_ambiguous_last_field(self):
        self.ask(ROLE + " " + EVENT, "Actually, it is Pine.", status="unknown", chat=())
        self.assertIn("Oak", self.ask(ROLE + " " + EVENT, "Forget that.", WHEN))
        self.assertIn("Birch", self.ask(ROLE + " " + EVENT, "Forget that.", ASK))

    def test_counts_with_shared_words_are_local_to_one_coordination(self):
        for noun in ("one", "box"):
            message = f"The blue box has 8 bolts and the red {noun} has one."
            self.ask(message)
            self.assertEqual(self.candidates(), {"bolts in the blue box": "8", "bolts in the red box": "1"})
            self.assertIn("9 bolts", self.ask(message, "How many bolts in both boxes?"))
            self.assertEqual(self.memory["calculation"], "8 + 1 = 9")
        reader = Memory()
        reader.apply("The blue box has 8 bolts. The red one has 4.", 1)
        self.assertFalse(reader.facts)

    def test_long_paragraph_has_one_turn_even_when_reordered(self):
        pieces = ["The project name is Redwood.", "The meeting time is 12 PM.", "The office location is Boston."]
        tail = (" My favorite color is emerald green. My favorite ice cream is coffee. "
                "The workshop room is Topaz. The launch date is Friday. The project budget is 3500.")
        for order in permutations(pieces):
            text = " ".join(order) + tail
            self.assertGreater(len(text), 200)
            self.ask(text)
            self.assertEqual(len(self.candidates()), 8)
            self.assertIn("emerald green", self.ask(text, "What color do I like best?"))
            reader = Memory()
            reader.apply(text + " My nickname is Eli.", 1)
            self.assertFalse(reader.facts)

    def test_competing_values_do_not_get_save_options(self):
        for text in ("The meeting room is Oak and the meeting room is Elm. The meeting time is 9 AM.",
                     "Correction: the meeting room is Oak and the meeting room is Elm. The meeting time is 9 AM."):
            reply = self.ask(text, status="conflict")
            self.assertIn("Oak or Elm", reply)
            self.assertEqual(self.candidates(), {TIME: "9 AM"})
            self.assertEqual(self.ask(text, "Elm.", "Where are we meeting?", chat=(3,)), "The meeting room is Elm.")

    def test_offer_only_the_final_values_when_a_sentence_corrects_another(self):
        text = "The meeting room is Oak. The meeting day is Friday. Correction: the meeting room is Elm."
        reply = self.ask(text)
        self.assertNotIn("Oak", reply)
        self.assertEqual(self.candidates(), {ROOM: "Elm", DAY: "Friday"})
        self.assertEqual(self.memory["facts"][0]["entries"][0]["state"], "superseded")
        self.ask("My name is Tia. My name is Tia. My nickname is T.")
        self.assertEqual(self.candidates(), {"your name": "Tia", "your nickname": "T"})

    def test_schedule_correction_only_changes_the_fields_supplied(self):
        change = "Correction: the meeting is Thursday at noon."
        answer = self.ask(EVENT, change, WHEN, chat=(1, 3))
        self.assertIn("Thursday", answer)
        self.assertIn("noon", answer)
        self.assertIn("Oak", answer)
        self.assertNotIn("Wednesday", answer)
        self.assertIn("Oak", self.ask(EVENT, change, "And where?"))
        self.ask(EVENT, change, "Forget the meeting room.", "Where are we meeting?", status="withdrawn", chat=(5,))

    def test_chat_can_override_a_saved_value_without_implying_a_save(self):
        result = self.ask(EVENT, saved=SAVED)
        self.assertIn("saved facts are unchanged", result)
        self.assertNotIn("Cedar", result)
        self.assertNotIn("mauve", json.dumps(self.memory))
        self.assertEqual(self.candidates()[ROOM], "Oak")
        self.assertIn("Cedar", self.ask("Where are we meeting?", saved=SAVED, chat=(), sources=[ROOM]))

    def test_unsupported_clauses_never_apply_a_prefix_or_suffix_as_a_fact(self):
        for text in ("The meeting room is Elm. The meeting time might be 9 AM.",
                     "The meeting room is Elm and my favorite password is blue.",
                     "The meeting room is Elm and the meeting time is not noon.",
                     "The meeting room is Elm and the meeting time is 26:30.",
                     "The meeting room is Elm and the meeting time is 3.",
                     "The meeting is on Friday. The workshop is on Tuesday. It starts at 2 PM.",
                     "Mira leads the project. Nina leads the team. Her office is Birch.",
                     "The project lead is Mira. My favorite color is green. Her office is Birch.",
                     "The launch date is Friday, according to Nora. My name is Lila.",
                     "If the meeting is Friday at noon, the meeting room is Birch.",
                     "Translate “Mira leads the project and her office is Birch.”",
                     "My name is Troy. Forget everything.", "I heard that " + ROLE,
                     "Remember that the meeting is on Friday at 3.",
                     "The meeting is Thursday at noon. Why did it move?",
                     "The meeting is Thursday at noon. Start over. " + ROLE):
            with self.subTest(text=text):
                reader = Memory()
                reply = reader.apply(text, 1)
                self.assertFalse(reader.facts)
                if reply:
                    self.assertFalse(reply[1].get("save_candidate") or reply[1].get("save_candidates"))

    def test_failed_group_correction_cannot_erase_an_existing_fact(self):
        change = "Correction: the meeting room is Birch and the meeting time is either noon or 2 PM."
        self.assertIn("separately", self.ask(EVENT, change, chat=(), status="unknown"))
        self.assertIn("Oak", self.ask(EVENT, change, "Where are we meeting?"))

    def test_unpunctuated_questions_never_become_assignments(self):
        for text in ("What is the project lead", "Who leads the project", "Who is the project lead",
                     "Which is the project lead", "Tell me who leads the project", "Where is the team manager"):
            reader = Memory()
            reader.apply(text, 1)
            self.assertFalse(reader.facts)
        self.assertEqual(self.ask(ROLE, "What is the project lead"), "The project lead is Mira.")

    def test_clarifications_in_other_tasks_stay_with_their_reader(self):
        for message in ("I meant the change that ended between 3.1 and 4.5 points.",
                        "Actually, use the first method and explain the result.",
                        "Correction: this was about the ticket. Please check both accounts."):
            self.assertIsNone(Memory().apply(message, 1))

    def test_assistant_text_cannot_supply_a_person_or_an_event(self):
        reader = Memory()
        reader.replay(turns("My name is Lane.", ROLE + " " + EVENT, "Her office is Maple."))
        self.assertEqual(list(reader.facts), ["your name"])

    def test_draft_receives_only_active_chat_facts(self):
        class Spy(Provider):
            def complete(self, **kwargs):
                self.prompt = kwargs["user"]
                return super().complete(**kwargs)

        spy = Spy("A draft.")
        result = StandaloneREI(lambda: spy).answer(
            turns(EVENT, "Oak at 3 PM", "Correction: the meeting room is Maple.", "All set.",
                  "Write a short invitation."), mode="adaptive", saved_facts=decode(SAVED))
        self.assertEqual(result["audit"]["model_calls"], 1)
        self.assertIn("Maple", spy.prompt)
        self.assertIn("Wednesday", spy.prompt)
        self.assertNotRegex(spy.prompt, "Oak|Cedar|mauve")

    def test_explicit_modes_bypass_multi_fact_memory(self):
        for mode, option in (("direct", False), ("rei", False), ("adaptive", True)):
            spy = Provider()
            result = StandaloneREI(lambda: spy).answer(turns(ROLE), mode=mode, ideological_understanding=option)
            self.assertNotIn("conversation_memory", result["audit"])
            self.assertTrue(spy.attempts)
