"""Report one actual receiving container without treating a proposed route as a delivery."""
import unittest

from rei0.memory_actual import (
    DestinationClarify, Result, destination_answer, possible_destination_prompt, request,
)
from rei0.memory_hypothetical import Blocked, normalize


def read(text, completed=1, unit="bolts"):
    return request(normalize(text), completed=completed, unit=unit)


class DestinationParserTests(unittest.TestCase):
    def test_accidental_delivery_preserves_both_destination_names(self):
        text = "I accidentally delivered the bolts to the green box instead of the blue box."
        for completed in (0, 1, 4):
            result = read(text, completed)
            self.assertEqual(result, Result(completed or 1, destination="green box", expected_destination="blue box"))
        self.assertEqual(read("I delivered 2 bolts to green instead of blue."),
                         Result(1, 2, destination="green", expected_destination="blue"))
        self.assertEqual(read("That trip went to green instead of to blue.", 2),
                         Result(2, destination="green", expected_destination="blue"))
        self.assertEqual(read("I delivered one bolt instead of two to green instead of blue."),
                         Result(1, 1, expected=2, destination="green", expected_destination="blue"))

    def test_all_nonempty_destination_editor_combinations(self):
        for advance in (True, False):
            for amount in (None, 0, 1):
                for cost in (None, 0, 150):
                    for time in (None, 0, 180):
                        if advance:
                            action = "I completed the next trip" + (" with" if amount is not None else "")
                        else:
                            action = "Trip 1" + (" delivered" if amount is not None else " went")
                        cargo = {None: "", 0: " 0 items", 1: " 1 item"}[amount]
                        charges = []
                        if cost is not None:
                            charges.append(f"cost ${cost / 100:.2f}")
                        if time is not None:
                            charges.append(f"took {time // 60} minutes")
                        text = action + cargo + " to the green box."
                        if charges:
                            text += " It " + " and ".join(charges) + "."
                        self.assertEqual(read(text, 3), Result(4 if advance else 1, amount, cost, time,
                                                               destination="green box"), text)

    def test_explicit_trip_and_container_variations(self):
        for text in ("Trip 1 went to the green box.", "I delivered the bolts to the green box on trip 1.",
                     "The first trip actually went to the green box.",
                     "Correct the destination of trip 1 to the green box."):
            self.assertEqual(read(text, 3), Result(1, destination="green box"), text)
        self.assertEqual(read("We accidentally delivered them to bin C.", unit="clips"),
                         Result(1, destination="bin c"))
        self.assertEqual(read("I delivered 1 clip to C on trip 2.", 3, "clips"), Result(2, 1, destination="c"))
        self.assertEqual(read("We delivered 12 items to shelf A. It cost 75 cents.", 2, "pens"),
                         Result(2, 12, cost=75, destination="shelf a"))
        self.assertEqual(read("I completed trip 24 to the north-2 crate.", 23), Result(24, destination="north-2 crate"))
        self.assertEqual(read("I finished the next trip. I delivered them to green. It took 1.5 minutes.", 1),
                         Result(2, time=90, destination="green"))

    def test_clarification_targets_first_latest_or_named_trip(self):
        for text, completed, trip in (("I delivered the bolts to the wrong box.", 0, 1),
                                      ("That trip went to the wrong box.", 3, 3),
                                      ("I delivered them to the wrong box on trip 1.", 3, 1),
                                      ("I completed the next trip to the wrong destination.", 3, 4)):
            ask = read(text, completed)
            self.assertIsInstance(ask, DestinationClarify, text)
            self.assertIn(f"trip {trip}", ask.reason)
            self.assertTrue(possible_destination_prompt(text))
            for reply, place in (("green", "green"), ("the green box", "green box"),
                                 ("to green", "green"), ("to the green box", "green box")):
                self.assertEqual(ask.followup(reply), Result(trip, destination=place))
        self.assertIsNone(read("the green box"))

    def test_no_silent_loss_of_pending_measurements(self):
        text = "I completed the next trip with 1 item to the wrong box. It cost $0 and took 3 minutes."
        self.assertTrue(possible_destination_prompt(text))
        ask = read(text)
        self.assertIsInstance(ask, DestinationClarify)
        self.assertEqual(ask.followup("the green box"), Result(2, 1, 0, 180, destination="green box"))
        for reply in ("cancel", "stop", "reset", "undo", "show recorded counts", "preview", "I don't know",
                      "the wrong box", "blue and green", "green or blue", "green instead of blue", "trip 1 cost $3"):
            self.assertIsNone(ask.followup(reply), reply)
            self.assertIsNone(destination_answer(reply), reply)
        self.assertIsNone(read("green"))

    def test_unconfirmed_or_multi_destination_reports_cannot_apply_partially(self):
        for text in ("I delivered one nut to the green box.", "I delivered 2.5 bolts to green.",
                     "I delivered some bolts to green.", "I delivered them to that box.",
                     "I delivered them to green or blue.", "I delivered them to green and blue.",
                     "I delivered them to green instead of blue and save it.",
                     "I delivered them to green instead of blue instead of yellow.",
                     "I delivered 1 bolt to green and another to blue.", "I delivered 2 bolts from blue to green.",
                     "I delivered them to green from red.", "Trip 1 went to green. It cost $1.001.",
                     "I completed the next trip with to green.", "Trip 1 went to green and took longer than expected.",
                     "I delivered them to the wrong box and took longer than expected.",
                     "That trip went to green. It cost $2 and cost $3.", "That trip went to green. It took $2."):
            self.assertIs(type(read(text)), Blocked, text)

    def test_inactive_or_out_of_sequence_reports_cannot_advance(self):
        for text in ("I delivered them to green.", "I accidentally delivered the bolts to the green box.",
                     "Trip 1 went to green.", "I delivered 1 bolt to green.", "I completed the next trip to green."):
            self.assertIs(type(read(text, 0, None)), Blocked, text)
        for text in ("I completed trip 1 to green.", "I completed trip 3 to green.",
                     "I delivered them to green on trip 2.", "Trip 0 went to green.", "Trip 2 went to green."):
            self.assertIs(type(read(text)), Blocked, text)
        self.assertIs(type(read("That trip went to green.", 0)), Blocked)
        self.assertIs(type(read("I completed the next trip to green.", 24)), Blocked)

    def test_plans_ordinary_text_and_unrelated_lookups_pass_through(self):
        for text in ("I will deliver the bolts to green.", "Please deliver the bolts to the green box.",
                     "What if I delivered the bolts to the wrong box?", "I didn't deliver the bolts to green.",
                     "“I delivered the bolts to the green box.”", "The route from red to green costs $2 per trip.",
                     "Set route capacity from red to green to 2 items per trip.", "Block the route from red to green.",
                     "I completed the next trip.", "What are the recorded counts?", "The wrong box."):
            self.assertIsNone(read(text), text)
            self.assertFalse(possible_destination_prompt(text), text)
        self.assertIsNone(read("I delivered the package to my neighbor.", 0, None))
