"""Only complete schedule clauses supply user facts, in their original order."""
from itertools import permutations, product
import unittest

from rei0.conversation_memory import saved_key
from rei0.memory_events import statement
from rei0.memory_questions import event_of


class EventStatementTests(unittest.TestCase):
    def check_fields(self, text, subject, *fields):
        result = statement(text)
        expected = tuple((subject + " " + key, value) for key, value in fields)
        self.assertEqual(result, expected, text)
        for key, value in result:
            self.assertEqual(event_of(key), subject)
            self.assertEqual(saved_key(key, value), key)

    def test_explicit_rooms_and_unqualified_places_are_distinct(self):
        self.check_fields("The meeting is on Tuesday at 3 PM in Cedar", "the meeting",
                          ("day", "Tuesday"), ("time", "3 PM"), ("location", "Cedar"))
        self.check_fields("We’re meeting Friday at 2:30 PM in Room Pine", "the meeting",
                          ("day", "Friday"), ("time", "2:30 PM"), ("room", "Pine"))
        self.check_fields("Our meeting is at 4 PM in Aspen on Monday", "our meeting",
                          ("time", "4 PM"), ("location", "Aspen"), ("day", "Monday"))
        self.check_fields("The workshop takes place on Thursday in the Willow room at noon", "the workshop",
                          ("day", "Thursday"), ("room", "Willow"), ("time", "noon"))
        self.check_fields("My appointment is scheduled for December 28 at 14:30 in room 201", "your appointment",
                          ("date", "December 28"), ("time", "14:30"), ("room", "201"))
        self.check_fields("The event will be held in New York on 2028-02-29", "the event",
                          ("location", "New York"), ("date", "2028-02-29"))

    def test_all_field_orders_and_event_subjects(self):
        parts = {"on Wednesday": ("day", "Wednesday"), "at 09:45": ("time", "09:45"),
                 "in Room B": ("room", "B")}
        subjects = "meeting appointment workshop training launch release event delivery".split()
        for owner, event, order in product(("The", "Our", "My"), subjects, permutations(parts)):
            subject = ("your" if owner == "My" else owner.lower()) + " " + event
            self.check_fields(f"{owner} {event} is " + " ".join(order), subject,
                              *(parts[phrase] for phrase in order))

    def test_partial_schedules_keep_only_stated_fields(self):
        self.check_fields("We're meeting at midnight", "the meeting", ("time", "midnight"))
        self.check_fields("We meet on Saturday in Chicago", "the meeting",
                          ("day", "Saturday"), ("location", "Chicago"))
        self.check_fields("The meeting's in room 3B at 11am", "the meeting", ("room", "3B"), ("time", "11am"))
        self.check_fields("We are meeting Friday, at 4 PM, and in Room A", "the meeting",
                          ("day", "Friday"), ("time", "4 PM"), ("room", "A"))
        self.check_fields("The meeting is now on Monday at 6 PM in room A-12", "the meeting",
                          ("day", "Monday"), ("time", "6 PM"), ("room", "A-12"))

    def test_invalid_or_incomplete_clock_and_calendar_are_not_partial_facts(self):
        for detail in ("at 3", "at 25:00", "at 24:15", "at 12:60", "at 0 PM", "at 14:30 AM",
                       "at 8 PM UTC", "on February 30", "on 2025-02-29", "on 2026-13-02",
                       "on 04/05", "on January 0", "next Friday", "at 8 or 9 PM"):
            with self.subTest(detail=detail):
                self.assertIsNone(statement(f"The workshop is in Room Birch {detail}"))

    def test_ambiguous_or_uncertain_places_are_not_rooms(self):
        for place in ("person", "Zoom", "Teams", "the office", "the city", "Room", "the room",
                      "Room TBD", "Room Maybe", "Room Pine-or-Oak", "Room Might", "a room",
                      "123 Main Street", "Room 4 or Room 5", "an unknown room", "June", "the afternoon"):
            with self.subTest(place=place):
                self.assertIsNone(statement("The meeting is on Tuesday at noon in " + place))

    def test_does_not_take_a_supported_fragment_from_a_larger_claim(self):
        clause = "The meeting is Friday at noon in Cedar"
        for invalid in (f'"{clause}"', "Mira said " + clause, "If " + clause, clause + "?",
                        clause + " if available", clause + " and it's tentative", clause + " or Willow",
                        clause + " instead", clause + " and on Sunday", clause + " at 2 PM",
                        clause + " in room 3", "Your meeting is Friday", "We are probably meeting Friday",
                        "The meeting may be Friday", "The meeting is Friday or Saturday",
                        "We meet from 3 PM to 5 PM", "The meeting is on Monday and on Tuesday",
                        "The release is scheduled for Friday at noon unless delayed",
                        "The event is on Friday at noon. The meeting is at 2 PM"):
            with self.subTest(invalid=invalid):
                self.assertIsNone(statement(invalid))
