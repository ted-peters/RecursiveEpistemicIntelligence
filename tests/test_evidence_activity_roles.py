"""Keep the activity, its object, and the roster together when projecting counts."""
from itertools import combinations
import unittest

from rei0.linked_knowledge import solve
from rei0.local_ai import StandaloneREI


class NoModel:
    def __init__(self):
        self.attempts = []

    def complete_structured(self, **kwargs):
        raise AssertionError("Expected a local calculation")


class ActivityRoleTests(unittest.TestCase):
    def test_activity_and_roster_have_identical_public_bounds(self):
        for action, role, reduced, relative in (
                ("raced bicycles", "cyclists", "cycling", "cycled"),
                ("rode bikes", "cyclists", "cycling", "cycled"),
                ("played chess", "chess players", "playing chess", "played chess"),
                ("played table tennis", "table tennis players", "playing table tennis", "played table tennis"),
                ("played the violin", "violinists", "playing the violin", "played violin"),
                ("sold pottery", "pottery vendors", "selling pottery", "sold pottery"),
                ("painted murals", "mural painters", "painting murals", "painted murals"),
                ("drove rally cars", "rally car drivers", "driving rally cars", "drove rally cars"),
                ("took photos", "photographers", "taking photographs", "took photographs"),
                ("rode horses", "horseback riders", "riding horses", "rode horses"),
                ("juggled", "jugglers", "juggling", "juggled")):
            for intro in (f"14 people {action} at the Hill Festival",
                          f"At the Hill Festival, 14 people {action}",
                          f"The Hill Festival featured 14 {role}"):
                for modifier in (reduced, f"who {relative}"):
                    with self.subTest(intro=intro, modifier=modifier):
                        prompt = (f"{intro}. Exactly 8 of the {role} were clerks. "
                                  f"Exactly 3 of the 14 {role} did not know the route. "
                                  f"Did fewer than 5 clerks {modifier} at the Hill Festival know the route? "
                                  "Answer only YES, NO or UNKNOWN.")
                        result = StandaloneREI(NoModel).answer([dict(role="user", content=prompt)],
                                                               mode="adaptive")
                        self.assertEqual(result["answer"], "NO")
                        audit = result["audit"]
                        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
                        self.assertEqual(audit["evidence_reading"]["group"]["target"],
                                         dict(size=8, minimum=5, maximum=8))

    def test_preserve_full_predicate(self):
        for action, role in (("played a recording of the race", "competitors"),
                             ("played the recording at the fair", "players"),
                             ("juggled appointments at the fair", "jugglers"),
                             ("played chess at the fair", "tennis players"),
                             ("played table tennis at the fair", "tennis players"),
                             ("played the viola at the fair", "violinists"),
                             ("sold pottery at the fair", "potters"),
                             ("painted portraits at the fair", "mural painters"),
                             ("drove cars at the fair", "race car drivers"),
                             ("baked bread at the fair", "pie bakers"),
                             ("raced cars at the fair", "cyclists"),
                             ("rode horses at the fair", "cyclists"),
                             ("watched cyclists at the fair", "cyclists"),
                             ("registered for the fair", "cyclists")):
            facts = f"Six people {action}. Exactly three of them were cooks. All six {role} knew the code."
            with self.subTest(action=action):
                self.assertIsNone(solve(facts, "Did all the cooks know the code?"))

    def test_role_does_not_establish_more_specific_action(self):
        facts = ("The South Fair had nine cyclists. Exactly four of them were cooks. "
                 "Exactly eight of the nine cyclists knew the price.")
        query = "Did at least three cooks {} know the price?"
        self.assertEqual(solve(facts, query.format("cycling at the South Fair"))[0], "YES")
        for bad in ("who raced bicycles at the South Fair", "who rode horses at the South Fair",
                    "cycling at the North Fair", "cycling at the fair", "cycling at the South Fair yesterday"):
            self.assertIsNone(solve(facts, query.format(bad)))
        for intro in ("At the South Fair, nine people raced bicycles", "Nine people raced bicycles at the South Fair"):
            proof = solve(intro + "." + facts.split(".", 1)[1], query.format("who raced bicycles at the South Fair"))
            self.assertEqual(proof[0], "YES")

    def test_one_venue_separate_roles_against_enumerated_assignments(self):
        for intro in ("The summer fair had six chess players and six tennis players",
                      "At the summer fair, six people played chess and six people played tennis",
                      "The summer fair had six chess players. The summer fair also had six tennis players"):
            for n in range(7):
                facts = (f"{intro}. No one played both games. Exactly three people in each group were cooks. "
                         f"Exactly {n} of the six chess players knew the date.")
                for game in ("chess", "tennis"):
                    for negative in (True, False):
                        verb = "not know" if negative else "know"
                        counts = [sum((i in chosen) != negative for i in range(3))
                                  for chosen in combinations(range(6), n)] if game == "chess" else range(4)
                        for threshold in (1, 2, 3):
                            query = (f"Did at least {threshold} cooks playing {game} at the summer fair "
                                     f"{verb} the date?")
                            decision, proof = solve(facts, query)
                            expected = ("YES" if min(counts) >= threshold else
                                        "NO" if max(counts) < threshold else "UNKNOWN")
                            self.assertEqual(decision, expected)
                            self.assertEqual(proof["target"], dict(size=3, minimum=min(counts), maximum=max(counts)))
                            self.assertEqual(proof["observed_population"]["unit"], "chess players")
                            self.assertEqual(proof["population"]["unit"], game + " players")
                            self.assertTrue(proof["same_event"])
                            self.assertEqual(proof["same_population"], game == "chess")

    def test_sharing_a_venue_does_not_license_a_transfer(self):
        facts = ("The East Show featured 10 pianists and 10 violinists. In each group, exactly 4 were teachers. "
                 "The two groups were disjoint. All 10 violinists knew the tune.")
        query = "Did all teachers playing the piano at the East Show know the tune?"
        self.assertEqual(solve(facts, query)[0], "UNKNOWN")
        self.assertEqual(solve(facts, query.replace("piano", "violin"))[0], "YES")
        for old, new in (("The two groups were disjoint. ", ""),
                         ("The two groups were disjoint", "No one watched both groups"),
                         ("The two groups were disjoint", "No one played both games"),
                         ("The two groups were disjoint", "No one performed in both shows"),
                         ("In each group", "In the show"), ("10 pianists", "12 pianists"),
                         ("All 10 violinists", "All 10 musicians"), ("All 10 violinists", "All 11 violinists")):
            with self.subTest(old=old, new=new):
                self.assertIsNone(solve(facts.replace(old, new), query))
        for target in ("", "playing the flute ", "watching the violinists "):
            self.assertIsNone(solve(facts, query.replace("playing the piano ", target)))

    def test_each_group_requires_a_shared_role_but_an_observation_needs_one(self):
        for first, second, common, separation, wrong, action, other in (
                ("cellists", "guitarists", "musicians", "played both instruments", "played both games",
                 "playing the cello", "playing the guitar"),
                ("tennis players", "bridge players", "players", "played both games", "played both instruments",
                 "playing tennis", "playing bridge"),
                ("cake bakers", "pie bakers", "bakers", "baked both pies and cakes", "baked both cakes and bread",
                 "baking cakes", "baking pies"),
                ("swimmers", "cyclists", "participants", "competed in both races", "watched both races",
                 "swimming", "cycling")):
            facts = (f"The Dawn Festival had 12 {first} and 12 {second}. No one {separation}. "
                     f"Exactly 7 {common} in each group were clerks. Exactly 10 of the 12 {first} knew the result.")
            question = "Did at least 5 clerks {} at the Dawn Festival know the result?"
            with self.subTest(role=first):
                self.assertEqual(solve(facts, question.format(action))[0], "YES")
                self.assertEqual(solve(facts, question.format(other))[0], "UNKNOWN")
                for old, new in ((separation, wrong), (f"7 {common}", f"7 {first}"),
                                 (f"of the 12 {first}", f"of the 12 {common}")):
                    self.assertIsNone(solve(facts.replace(old, new), question.format(action)))

    def test_compound_reference_on_whole_group(self):
        facts = ("The Rose Open had 10 chess players. Exactly 6 of them were mechanics. "
                 "Exactly 8 of the 10 people playing chess at the Rose Open knew the time.")
        query = "Did at least four of the mechanics among the chess players know the time?"
        self.assertEqual(solve(facts, query)[0], "YES")
        self.assertIsNone(solve(facts.replace("playing chess", "playing tennis"), query))
        self.assertIsNone(solve(facts.replace("playing chess", "watching chess"), query))

    def test_performance_separation_is_role_specific(self):
        facts = ("The May Show and the June Show each featured 12 jugglers. No one performed in both shows. "
                 "Exactly 8 jugglers in each show were artists. Exactly 2 of the 12 jugglers in the May Show "
                 "did not know the price.")
        query = "Did at least 6 artists who juggled in the May Show know the price?"
        self.assertEqual(solve(facts, query)[0], "YES")
        self.assertEqual(solve(facts, query.replace("May", "June"))[0], "UNKNOWN")
        self.assertIsNone(solve(facts.replace("performed", "watched"), query))
