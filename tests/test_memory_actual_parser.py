"""Read explicit trip results without guessing a count, a charge or a target."""
import unittest

from rei0.memory_actual import Clarify, Result, request
from rei0.memory_hypothetical import Blocked, normalize


def read(text, completed=1, unit="bolts"):
    return request(normalize(text), completed=completed, unit=unit)


class ActualParserTests(unittest.TestCase):
    def test_every_subset_of_fields_from_the_editor(self):
        for load in (False, True):
            for cost in (False, True):
                for time in (False, True):
                    if not (load or cost or time):
                        continue
                    amounts = [1 if load else None, 150 if cost else None, 180 if time else None]
                    price = " and ".join((["cost $1.50"] if cost else []) + (["took 3 minutes"] if time else []))
                    suffix = ". It " + price if price else ""
                    update = "Correct trip 1 to 1 item" + suffix if load else "Trip 1 " + price
                    advance = "I completed the next trip" + (" with 1 item" if load else "") + suffix
                    self.assertEqual(read(advance), Result(2, *amounts), advance)
                    self.assertEqual(read(update), Result(1, *amounts), update)

    def test_implicit_load_starts_the_first_trip_then_corrects_the_latest(self):
        for text in ("I delivered one bolt instead of two.", "We actually delivered 1 item instead of 2 bolts.",
                     "Actually, I delivered one bolt instead of 2."):
            self.assertEqual(read(text, 0), Result(1, 1, expected=2))
            self.assertEqual(read(text, 2), Result(2, 1, expected=2))
        self.assertEqual(read("I delivered 1 clip.", unit="clips"), Result(1, 1))
        self.assertEqual(read("I delivered 1 box.", unit="boxes"), Result(1, 1))
        self.assertEqual(read("I delivered 1 bolt. It cost $2 and took 4 minutes.", 0), Result(1, 1, 200, 240))

    def test_numbered_and_relative_references(self):
        for text in ("Correct trip 1 to 1 item.", "Trip 1 delivered one bolt.", "I delivered 1 bolt on trip 1.",
                     "The first trip delivered one bolt."):
            self.assertEqual(read(text, 3), Result(1, 1))
        self.assertEqual(read("I delivered 1 bolt on trip 1. It took 1.5 minutes.", 2), Result(1, 1, time=90))
        self.assertEqual(read("I completed trip 2 with 1 bolt."), Result(2, 1))
        self.assertEqual(read("We finished the first trip. It cost 99 cents.", 0), Result(1, cost=99))
        self.assertEqual(read("That trip took 1.5 minutes.", 2), Result(2, time=90))
        self.assertEqual(read("Trip 2 took 1 hour and cost 99 cents.", 3), Result(2, cost=99, time=3600))

    def test_zero_is_distinct_from_omitted_and_maxima_are_exact(self):
        self.assertEqual(read("I completed the next trip with 0 items."), Result(2, 0))
        self.assertEqual(read("Trip 1 delivered 0 bolts."), Result(1, 0))
        self.assertEqual(read("Trip 1 cost $0 and took 0 seconds."), Result(1, cost=0, time=0))
        self.assertEqual(read("I delivered one bolt instead of zero."), Result(1, 1, expected=0))
        self.assertEqual(read("I completed trip 24 with 999999 items. It cost $9999999.99 and took 999999999 seconds.",
                              23), Result(24, 999999, 999999999, 999999999))

    def test_only_a_single_vague_resource_prompts_for_a_bare_total(self):
        ask = read("That trip took longer than expected.", 2)
        self.assertIsInstance(ask, Clarify)
        self.assertEqual((ask.trip, ask.dimension), (2, "time"))
        self.assertIn("trip 2", ask.reason)
        self.assertEqual(ask.followup("4 minutes"), Result(2, time=240))
        self.assertIs(ask.followup("$2"), ask)
        price = read("Trip 1 cost more than expected.", 2)
        self.assertIsInstance(price, Clarify)
        self.assertEqual(price.followup("$0"), Result(1, cost=0))
        self.assertIs(price.followup("4 minutes"), price)
        for text in ("about $1", "0.5 seconds", "$1.001", "cancel", "4", "that trip took 1 minute"):
            self.assertIsNone(ask.followup(text))

    def test_no_partial_acceptance_of_malformed_or_mixed_claims(self):
        for text in ("Trip 1 cost $1.001.", "Trip 1 took 0.1 seconds.", "I delivered 1 nut.",
                     "I delivered 1 bolt instead of two screws.", "Trip 1 took 3 minutes and 5 minutes.",
                     "I delivered 1 bolt and save it.", "I delivered -1 bolt.", "I delivered 1.5 bolts.",
                     "I delivered about 1 bolt.", "I delivered 1 bolt and 1 item.", "Trip 1 cost 2 minutes.",
                     "Trip 1 took $10.", "Trip 1 cost $1 and cost $2.", "Trip 1 took 2 minutes per item.",
                     "I delivered 1000000 bolts.", "Trip 1 cost $10000000.", "Trip 1 took 1000000000 seconds.",
                     "I completed the next trip with 1 item and took longer than expected.",
                     "I completed the next trip. It took longer than expected.",
                     "Trip 1 cost $1 and took longer than expected.", "Trip 1 took 1 minute and save it."):
            self.assertIs(type(read(text)), Blocked, text)

    def test_cannot_skip_advance_twice_or_correct_a_future_trip(self):
        for text in ("Correct trip 0 to 1 item.", "Trip 2 took 12 seconds.", "I delivered 1 bolt on trip 2.",
                     "I completed trip 1 with 1 bolt.", "I completed trip 3 with 1 bolt.",
                     "I completed the first trip with 1 item."):
            self.assertIsInstance(read(text), Blocked, text)
        self.assertIsInstance(read("I completed the next trip with 1 item.", 24), Blocked)
        self.assertIsInstance(read("That trip took 4 minutes.", 0), Blocked)
        self.assertIsInstance(read("I delivered one bolt.", 0, None), Blocked)

    def test_plain_progress_rates_and_unrelated_statements_pass_through(self):
        for text in ("I completed the next trip.", "I completed trip 2.", "I completed the first two trips.",
                     "I completed the first trip. What's left?", "I finished the next trip, replan the rest.",
                     "I completed all remaining trips.", "The route from red to blue costs $2 per trip.",
                     "What if I delivered 1 bolt?", "I didn't deliver 1 bolt.", "“I delivered 1 bolt.”",
                     "Correct the red box to 5 bolts.", "The last trip to the store was long."):
            self.assertIsNone(read(text), text)
        self.assertIsNone(read("I delivered a package.", 0, None))
