"""Generalized memory reads must select only the facts needed for a reply."""
from itertools import permutations
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import Provider, turns


ROOM, TIME, DAY = "the meeting room", "the meeting time", "the meeting day"
LEAD, MIRA, ZOE = "the project lead", "mira's office", "zoe's office"
MEETING = {ROOM: "Cedar", DAY: "Friday", TIME: "3 PM", "the workshop room": "Willow"}
PEOPLE = {LEAD: "Mira", MIRA: "Birch", ZOE: "Maple", "miranda's office": "Magnolia"}
OFFICE = "Where is the project lead’s office?"


def profile(saved):
    return decode([dict(label=k, value=v) for k, v in saved.items()])


class MemoryQuestionTests(unittest.TestCase):
    def ask(self, saved, *statements, status="current", sources=(), chat=()):
        messages = []
        for text in statements:
            if messages:
                messages.append(dict(role="assistant", content="Correction: the meeting room is Plum."))
            messages.append(dict(role="user", content=text))
        result = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(
            messages, mode="adaptive", saved_facts=profile(saved))
        audit = result["audit"]
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["evidence_status"], "not_verified")
        self.memory = audit["conversation_memory"]
        self.assertEqual(self.memory["status"], status)
        self.assertEqual(self.memory["source_turns"], list(chat))
        self.assertEqual(self.memory["saved_sources"], list(sources))
        self.assertNotIn("Plum", json.dumps(result))
        return result["answer"]

    def test_full_paraphrases_do_not_change_the_underlying_record(self):
        for question in ("What room did I say the meeting was in?", "Where are we meeting?",
                         "Where will the meeting be held?", "Which room are we meeting in?",
                         "Could you please remind me where the meeting is?",
                         "What's the room for the meeting?", "What room have we got for the meeting?",
                         "Where’s the meeting again?"):
            with self.subTest(question=question):
                self.assertEqual(self.ask(MEETING, question, sources=[ROOM]), "The meeting room is Cedar.")
                self.assertEqual(len(self.memory["facts"]), 1)
                self.assertNotIn("save_candidate", self.memory)

    def test_preferences_keep_the_owner_and_the_kind_of_preference(self):
        color, preferred = "your favorite color", "your preferred color"
        saved = {color: "green", preferred: "teal", "your favorite ice cream": "vanilla"}
        for question in ("Which colour is my favourite?", "What color do I like the most?",
                         "Can you tell me what my favourite colour is?", "What's my favorite color again?",
                         "Could you tell me which color I like the most?",
                         "What did I say my favorite color was?", "Please remind me of my favourite colour."):
            self.assertEqual(self.ask(saved, question, sources=[color]), "Your favorite color is green.")
        self.assertIn("teal", self.ask(saved, "Which colour do I prefer?", sources=[preferred]))
        self.assertIn("vanilla", self.ask(saved, "Which ice cream do I like best?",
                                         sources=["your favorite ice cream"]))
        self.ask(saved, "Which sport do I like most?", status="unknown")
        self.assertIsNone(Memory(profile(saved)).apply("What’s your favourite colour?", 1))

    def test_followups_track_one_event_and_clear_on_an_intervening_request(self):
        self.assertIn("Cedar", self.ask(MEETING, "When is the meeting?", "And where?", sources=[ROOM]))
        self.assertIn("Willow", self.ask(MEETING, "What is the meeting room?", "When is the workshop?",
                                         "And the room?", sources=["the workshop room"]))
        for interruption in ("Start over.", "What do you remember?", "My name is Sam.", "Change the topic."):
            reader = Memory(profile(MEETING))
            reader.apply("Where is the meeting?", 1)
            reader.apply(interruption, 3)
            self.assertIsNone(reader.apply("And when?", 5))

    def test_two_meetings_require_an_explicit_choice(self):
        data = {**MEETING, "our meeting room": "Pine"}
        self.assertIn("Do you mean", self.ask(data, "Where are we meeting?", status="unknown"))
        self.assertEqual(self.memory["facts"], [])
        self.assertIn("Pine", self.ask(data, "Where are we meeting?", "Our meeting.", sources=["our meeting room"]))
        self.assertIn("Cedar", self.ask(data, "Where is the meeting?", sources=[ROOM]))
        self.assertNotIn("Pine", self.ask(data, "Where is my meeting?", status="unknown"))

    def test_combinations_select_exact_fields_without_relying_on_storage_order(self):
        for order in permutations((ROOM, TIME, DAY)):
            saved = {key: MEETING[key] for key in order}
            answer = self.ask(saved, "When and where is the meeting?", sources=[DAY, TIME, ROOM])
            self.assertEqual(answer, "The meeting day is Friday. The meeting time is 3 PM. The meeting room is Cedar.")
            self.assertNotIn("Friday", self.ask(saved, "What are the time and place for the meeting?",
                                                sources=[TIME, ROOM]))
        self.assertIn("Cedar", self.ask(MEETING, "Where and what room is the meeting?", sources=[ROOM]))

    def test_partial_answers_report_absence_and_do_not_borrow_other_events(self):
        result = self.ask({ROOM: "Cedar", "the workshop time": "noon"}, "When and where is the meeting?",
                          status="unknown", sources=[ROOM])
        self.assertIn("Cedar", result)
        self.assertIn("confirmed value", result)
        self.assertNotIn("noon", result)
        result = self.ask(MEETING, "Forget the meeting room.", "When and where is the meeting?",
                          sources=[DAY, TIME], chat=[1], status="withdrawn")
        self.assertIn("Friday", result)
        self.assertIn("withdrew", result)
        self.assertNotIn("Cedar", result)

    def test_composite_query_cannot_make_a_pronoun_correction_to_the_wrong_fact(self):
        question = "When and where is the meeting?"
        self.assertIn("Which fact", self.ask(MEETING, question, "Actually, it is Pine.", status="unknown"))
        self.ask(MEETING, question, "Actually, it is Pine.", question, sources=[DAY, TIME, ROOM])

    def test_grouped_answers_show_competing_values_until_corrected(self):
        inputs = ["The meeting room is Ash.", "The meeting room is Oak."]
        question = "What time and where is the meeting?"
        result = self.ask(MEETING, *inputs, question, status="conflict", sources=[TIME], chat=[1, 3])
        self.assertIn("Ash or Oak", result)
        self.assertNotIn("Cedar", result)
        self.assertIn("Pine", self.ask(MEETING, *inputs, "Correction: the meeting room is Pine.", question,
                                       sources=[TIME], chat=[5]))

    def test_named_role_lookup_rechecks_both_sides_after_reassignment(self):
        for question in (OFFICE, "Which office is the project lead in?", "What's the office of the project lead?",
                         "Who leads the project and where is their office?"):
            answer = self.ask(PEOPLE, question, sources=[LEAD, MIRA])
            self.assertEqual(answer, "The project lead is Mira. Mira's office is Birch.")
        self.assertEqual(self.ask(PEOPLE, "The project lead is Zoe.", OFFICE, sources=[ZOE], chat=[1]),
                         "The project lead is Zoe. Zoe's office is Maple.")
        self.assertIn("Oak", self.ask(PEOPLE, "Zoe’s office is Oak.", "The project lead is Zoe.", OFFICE, chat=[1, 3]))
        self.assertNotIn("Birch", self.ask(PEOPLE, "The project lead is Elle.", OFFICE, chat=[1], status="unknown"))

    def test_chat_role_allows_a_direct_statement_about_that_name_only(self):
        saved = self.ask({}, "The project lead is Mira.", "Mira's office is Birch.", chat=[3])
        self.assertIn("Mira's office", saved)
        self.assertEqual(self.memory["save_candidate"], dict(label=MIRA, value="Birch"))
        self.assertIn("Birch", self.ask({}, "The project lead is Mira.", "Mira's office is Birch.", OFFICE,
                                        chat=[1, 3]))
        self.assertIsNone(Memory(profile({LEAD: "Mira"})).apply("Miranda's office is Birch.", 1))

    def test_role_conflicts_unknowns_and_withdrawals_do_not_select_a_person(self):
        for inputs, state, chat in ((["The project lead is Zoe.", "The project lead is Sam."], "conflict", [1, 3]),
                                    (["Forget the project lead."], "withdrawn", [1]),
                                    (["Correction: the project lead is uncertain."], "unknown", [1])):
            self.ask(PEOPLE, *inputs, OFFICE, chat=chat, status=state)
            self.assertEqual([f["label"] for f in self.memory["facts"]], [LEAD])
        self.assertNotIn("Birch", self.ask(PEOPLE, "Forget Mira's office.", OFFICE, sources=[LEAD], chat=[1],
                                           status="withdrawn"))
        self.assertNotIn("Magnolia", self.ask({LEAD: "Mira", "miranda's office": "Magnolia"}, OFFICE,
                                              sources=[LEAD], status="unknown"))

    def test_role_and_project_fields_are_distinct(self):
        saved = {**PEOPLE, "the project manager": "Zoe", "the project name": "Elm", "the project deadline": "March"}
        for question, key in (("Who leads the project?", LEAD), ("Who’s the project lead?", LEAD),
                              ("Who's leading the project?", LEAD), ("Who manages the project?", "the project manager"),
                              ("What is the project called?", "the project name"),
                              ("When is the project due?", "the project deadline")):
            self.assertIn(saved[key], self.ask(saved, question, sources=[key]))

    def test_partial_matches_and_hypotheticals_do_not_open_the_profile(self):
        for text in ("If the meeting moves where are we meeting?", "Where are we meeting tomorrow?",
                     "When was the meeting?", "Where is your meeting?", "Which colour do I like least?",
                     "Where is the project lead’s manager’s office?", "Remind me to check the meeting time.",
                     "Translate 'Where are we meeting?' into French.", "When and where is the second meeting?"):
            with self.subTest(text=text):
                self.assertIsNone(Memory(profile({**MEETING, **PEOPLE})).apply(text, 1))

    def test_model_context_excludes_recalled_saved_people_and_schedules(self):
        class Spy(Provider):
            def complete(self, **kwargs):
                self.prompt = kwargs["user"]
                return super().complete(**kwargs)

        spy = Spy("Done.")
        chat = turns(OFFICE, "The project lead is Mira. Mira's office is Birch.", "Where are we meeting?",
                     "The meeting room is Cedar.", "My name is Lina.", "OK", "Write a note for me.")
        answer = StandaloneREI(lambda: spy).answer(chat, mode="adaptive", saved_facts=profile({**MEETING, **PEOPLE}))
        self.assertIn("Lina", spy.prompt)
        self.assertNotRegex(spy.prompt + json.dumps(answer), "Mira|Birch|Cedar|Willow")
