"""A directional quote changes a proposed itinerary, never the recorded stock."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_capacity_safety import ONE, REMOVE, TWO
from test_memory_limits_safety import CHEAP, FAST
from test_memory_preferences_safety import COMPARE, DECOYS, ITEMS, PREVIEW, PRIVATE, RECORDS, STEPS
from test_memory_rates_safety import PRICE_CHANGE
from test_memory_routes_safety import (
    BR, CLOSE, DIRECT, GB, INPUTS, ISOLATE, MOVE, NAMED, OPEN, RB, RELAY, RESET, RETURN, RG, SAVED, SETUP, SPLIT,
)


PRICE = "The route from red to blue costs $8 per trip."
DURATION = "What if the route from red to blue takes 8 minutes per trip?"
BOTH = "The route from red to blue costs $8 and takes 1 minute per trip."
CLEAR = "Clear the rates from red to blue."
CLEAR_ALL = "Clear all route rates."
PRICES = "$1 per transfer and $0 per item"
TIMES = "2 minutes per transfer and 0 seconds per item"
DEFAULTS = f"{PRICES}, {TIMES}."
BASE = f"Which plan is cheaper at {PRICES}?"
CHECK = f"Check a budget of $2 and a deadline of 1 minute at {DEFAULTS}"
RB_PRICE = dict(**RB, cost=800, time=None)
RB_BOTH = dict(**RB, cost=800, time=60)


class RouteRateSafetyTests(unittest.TestCase):
    def read(self, reader, text, turn):
        before = deepcopy(reader.facts)
        result = reader.apply(text, turn)
        self.assertEqual(reader.facts, before, text)
        if result:
            for key in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(key), text)
        return result

    def goal(self, reader, text, turn):
        answer, audit = self.read(reader, text, turn)
        goal = audit["goal"]
        self.assertEqual((goal.get("kind"), goal.get("goal_turn")), ("distribution", turn), answer)
        if goal.get("route_rates"):
            self.assertNotIn("estimate", goal)
            if goal["status"] in ("conflict", "unreachable"):
                for key in ("transfers", "changes", "leg_totals", "preference", "amount"):
                    self.assertNotIn(key, goal)
            else:
                order = [o["preference"] for o in goal["options"]]
                index = order.index(goal["preference"])
                self.assertTrue(goal["limits"]["fits"][index])
                self.assertEqual(goal["options"][index]["transfers"], goal["transfers"])
                self.assertEqual(len(goal["leg_totals"]), len(goal["transfers"]))
                for key in ("cost", "time"):
                    values = [leg[key] for leg in goal["leg_totals"]]
                    if detail := goal["limits"][key]:
                        self.assertEqual(sum(values), detail["totals"][index])
                    else:
                        self.assertEqual(values, [None] * len(values))
        return goal

    def offer(self, *followups, question=MOVE, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        for i, text in enumerate((question, *followups)):
            self.goal(reader, text, 3 + 2 * i)
        return reader

    def reject(self, reader, text, turn, *, local=True):
        result = self.read(reader, text, turn)
        self.assertIsNone(reader.plan, text)
        if local:
            self.assertIsNotNone(result, text)
            self.assertEqual(result[1]["goal"]["status"], "blocked", text)
        if result:
            goal = result[1].get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"), text)
            for key in ("options", "transfers", "amount", "changes", "limits", "estimate", "leg_totals"):
                self.assertNotIn(key, goal, text)

    def test_rate_replaces_only_the_fixed_charge_and_preserves_item_handling(self):
        reader = self.offer(BASE.replace("$0", "$0.25"))
        goal = self.goal(reader, PRICE, 7)
        self.assertEqual((goal["request_turn"], goal["route_rates"]), (3, [RB_PRICE]))
        self.assertEqual([dict(place=c["place"], value=c["before"]) for c in goal["changes"]], INPUTS)
        self.assertEqual(goal["options"], [
            dict(preference="route_1", steps=1, amount=6, transfers=DIRECT),
            dict(preference="route_2", steps=2, amount=12, transfers=RELAY)])
        self.assertEqual(goal["limits"]["cost"]["totals"], [950, 500])
        self.assertEqual(goal["leg_totals"], [dict(cost=250, time=None)] * 2)
        repriced = self.goal(reader, PRICE_CHANGE, 9)
        self.assertEqual(repriced["limits"]["cost"]["totals"], [950, 900])
        direct = self.goal(reader, "Choose route 1.", 11)
        self.assertEqual((direct["transfers"], direct["leg_totals"]), (DIRECT, [dict(cost=950, time=None)]))
        free = self.goal(reader, PRICE.replace("$8", "$0"), 13)
        self.assertEqual(free["route_rates"], [dict(**RB, cost=0, time=None)])
        self.assertEqual(free["limits"]["cost"]["totals"], [150])
        self.reject(reader, "Choose route 2.", 15)
        self.reject(reader, PREVIEW, 17)

    def test_reverse_rate_and_clear_are_independent_of_the_forward_rate(self):
        reader = self.offer(BASE)
        reverse = self.goal(reader, PRICE.replace("red to blue", "blue to red"), 7)
        back = dict(**BR, cost=800, time=None)
        self.assertEqual((reverse["route_rates"], reverse["limits"]["cost"]["totals"]), ([back], [100]))
        forward = self.goal(reader, PRICE, 9)
        self.assertEqual((forward["route_rates"], forward["transfers"]), ([RB_PRICE, back], RELAY))
        cleared = self.goal(reader, CLEAR, 11)
        self.assertEqual((cleared["route_rates"], cleared["transfers"]), ([back], DIRECT))
        reset = self.goal(reader, CLEAR_ALL, 13)
        for key in ("route_rates", "limits", "leg_totals"):
            self.assertNotIn(key, reset)
        self.assertEqual(reset["estimate"]["totals"], [100, 100])

    def test_editing_one_dimension_keeps_the_other_and_recomputes_each_leg(self):
        reader = self.offer(BASE)
        self.reject(reader, DURATION, 7)
        timed = self.goal(reader, TIMES, 9)
        self.assertEqual(timed["limits"]["objective"], "time")
        self.assertEqual(timed["limits"]["time"]["totals"], [480, 240])
        self.assertEqual(timed["leg_totals"], [dict(cost=100, time=120)] * 2)
        change = self.goal(reader, PRICE.replace("$8", "$0.01"), 11)
        self.assertEqual(change["route_rates"], [dict(**RB, cost=1, time=480)])
        self.assertEqual((change["limits"]["objective"], change["transfers"]), ("cost", DIRECT))
        self.assertEqual(change["leg_totals"], [dict(cost=1, time=480)])
        timed = self.goal(reader, DURATION.replace("8 minutes", "0 seconds"), 13)
        self.assertEqual(timed["route_rates"], [dict(**RB, cost=1, time=0)])
        self.assertEqual(timed["leg_totals"], [dict(cost=1, time=0)])

    def test_dual_rate_completion_and_objectives_remain_on_the_same_offer(self):
        reader = self.offer()
        self.reject(reader, BOTH, 5)
        goal = self.goal(reader, DEFAULTS, 7)
        self.assertEqual(goal["route_rates"], [RB_BOTH])
        self.assertEqual((goal["limits"]["objective"], goal["transfers"]), ("cost", RELAY))
        for i, (text, objective, moves) in enumerate((
                (FAST, "time", DIRECT), (CHEAP, "cost", RELAY), (COMPARE, "cost", RELAY),
                (ITEMS, "items", DIRECT), ("Choose route 2.", "route_2", RELAY), (STEPS, "transfers", DIRECT))):
            goal = self.goal(reader, text, 9 + 2 * i)
            self.assertEqual((goal["limits"]["objective"], goal["transfers"]), (objective, moves))
            self.assertEqual((goal["request_turn"], goal["route_rates"]), (3, [RB_BOTH]))
            self.assertEqual(goal["limits"]["cost"]["totals"], [800, 200])
            self.assertEqual(goal["limits"]["time"]["totals"], [60, 240])

    def test_conflict_repairs_never_combine_the_best_numbers_of_two_routes(self):
        for i, moves in enumerate((DIRECT, RELAY)):
            reader = self.offer(CHECK)
            conflict = self.goal(reader, BOTH, 7)
            self.assertEqual((conflict["status"], conflict["limits"]["fits"]), ("conflict", [False, False]))
            self.assertEqual(conflict["limits"]["adjustments"], [
                dict(preference="route_1", budget=600, deadline=0),
                dict(preference="route_2", budget=0, deadline=180)])
            fixed = self.goal(reader, f"Use the limits for route {i + 1}.", 9)
            self.assertEqual((fixed["transfers"], fixed["limits"]["fits"]), (moves, [i == 0, i == 1]))
            chosen = self.goal(reader, (CHEAP, FAST)[i], 11)
            self.assertEqual(chosen["transfers"], moves)
            self.assertEqual(chosen["limits"]["cost"]["limit"], (800, 200)[i])
            self.assertEqual(chosen["limits"]["time"]["limit"], (60, 240)[i])
            self.reject(reader, f"Choose route {2 - i}.", 13)
            self.reject(reader, PREVIEW, 15)
        self.reject(self.offer(CHECK, BOTH), PREVIEW, 9)

    def test_clearing_an_override_restores_uniform_pricing_under_existing_limits(self):
        reader = self.offer(CHECK, BOTH)
        restored = self.goal(reader, CLEAR, 9)
        self.assertEqual(restored["status"], "conflict")
        self.assertNotIn("route_rates", restored)
        self.assertNotIn("leg_totals", restored)
        self.assertEqual(restored["limits"]["cost"]["limit"], 200)
        self.assertEqual(restored["limits"]["time"]["limit"], 60)
        self.assertEqual(restored["limits"]["cost"]["totals"], [100, 100])
        self.assertEqual(restored["limits"]["time"]["totals"], [120, 120])
        self.reject(reader, "Use the limits for route 2.", 11)

    def test_capacity_prices_each_trip_including_relays_and_reopens_without_losing_rates(self):
        reader = self.offer(BASE.replace("$0", "$0.25"), PRICE)
        split = self.goal(reader, TWO, 9)
        self.assertEqual((split["amount"], split["capacity"]), (12, 2))
        self.assertEqual(split["leg_totals"], [dict(cost=150, time=None)] * 6)
        self.goal(reader, CLOSE, 11)
        blocked = self.goal(reader, ISOLATE, 13)
        self.assertEqual((blocked["status"], blocked["reason"]), ("unreachable", "disconnected"))
        self.assertEqual((blocked["blocked_routes"], blocked["route_rates"]), ([RB, GB], [RB_PRICE]))
        self.assertNotIn("options", blocked)
        self.assertNotIn("limits", blocked)
        opened = self.goal(reader, OPEN, 15)
        self.assertEqual((opened["request_turn"], opened["blocked_routes"], opened["capacity"]), (3, [GB], 2))
        self.assertEqual(opened["leg_totals"], [dict(cost=850, time=None)] * 3)
        whole = self.goal(reader, REMOVE, 17)
        self.assertEqual(whole["leg_totals"], [dict(cost=950, time=None)])
        self.assertEqual(self.goal(reader, RESET, 19)["transfers"], RELAY)

    def test_large_scaled_plan_prices_handling_in_real_units_on_each_leg(self):
        reader = self.offer("Set capacity to 2000 items per trip.", CLOSE,
                            question=MOVE.replace("6", "6000"), setup=SETUP.replace("6", "6000"))
        self.reject(reader, BOTH.replace("red to blue", "red to green"), 9)
        plan = self.goal(reader, "$1 per transfer and $0.01 per item, "
                         "2 minutes per transfer and 1 second per item.", 11)
        self.assertEqual((plan["amount"], plan["capacity"]), (12000, 2000))
        self.assertEqual(plan["limits"]["cost"]["totals"], [14700])
        self.assertEqual(plan["limits"]["time"]["totals"], [12540])
        for move, leg in zip(plan["transfers"], plan["leg_totals"], strict=True):
            self.assertEqual(move["amount"], 2000)
            expected = dict(cost=2800, time=2060) if move["source"] == "red box" else dict(cost=2100, time=2120)
            self.assertEqual(leg, expected)

    def test_movement_cap_cannot_be_evaded_by_forwarding_the_same_items(self):
        reader = self.offer(BASE, question=MOVE[:-1] + " if I can move at most 11 bolts?")
        direct = self.goal(reader, PRICE, 7)
        self.assertEqual((direct["limit"], direct["transfers"]), (11, DIRECT))
        self.assertEqual(direct["limits"]["cost"]["totals"], [800])
        failed = self.goal(reader, CLOSE, 9)
        self.assertEqual((failed["reason"], failed["minimum_movement"]), ("movement_limit", 12))
        self.assertEqual(failed["route_rates"], [RB_PRICE])
        self.reject(reader, PREVIEW, 11)

    def test_trip_and_search_bounds_withhold_partial_options_until_recovery(self):
        for setup, question, edit, reason, recover in (
                (SETUP.replace("6", "13"), MOVE.replace("6", "13"), ONE, "trip_limit", TWO),
                (SETUP.replace("6", "61"), MOVE.replace("red has exactly 0", "red has exactly 1").replace("6", "60"),
                 None, "search_limit", CLEAR_ALL)):
            reader = self.offer(BASE, question=question, setup=setup)
            if edit:
                self.goal(reader, edit, 7)
                self.goal(reader, CLOSE, 9)
            failed = self.goal(reader, PRICE, 11 if edit else 7)
            self.assertEqual((failed["status"], failed["reason"]), ("unreachable", reason))
            self.assertEqual(failed["route_rates"], [RB_PRICE])
            for key in ("options", "leg_totals", "limits", "transfers"):
                self.assertNotIn(key, failed)
            restored = self.goal(reader, recover, 13 if edit else 9)
            self.assertEqual(restored["amount"], 26 if edit else 60)

    def test_already_satisfied_plan_has_no_charge_or_preview(self):
        reader = self.offer(BASE, question=RETURN)
        already = self.goal(reader, PRICE, 7)
        self.assertEqual((already["status"], already["amount"], already["transfers"]), ("already", 0, []))
        self.assertEqual(already["limits"]["cost"]["totals"], [0])
        self.assertEqual(already["leg_totals"], [])
        self.reject(reader, PREVIEW, 9)

    def test_more_than_twelve_tradeoffs_cannot_be_shown_as_a_truncated_offer(self):
        # With one bolt per trip, each extra relay saves $6 but increases movement.
        reader = self.offer(BASE, ONE, question=MOVE.replace("6", "12"), setup=SETUP.replace("6", "12"))
        issue = self.goal(reader, PRICE, 9)
        self.assertEqual((issue["status"], issue["reason"]), ("unreachable", "search_limit"))
        self.assertNotIn("options", issue)
        restored = self.goal(reader, TWO, 11)
        self.assertEqual(restored["route_rates"], [RB_PRICE])
        self.assertEqual(restored["limits"]["cost"]["totals"], [4800, 4200, 3600, 3000, 2400, 1800, 1200])
        self.assertEqual((restored["preference"], restored["amount"]), ("route_7", 24))

    def test_preview_and_undo_keep_each_scenarios_rates_out_of_recorded_counts(self):
        reader = self.offer(BASE, PRICE)
        _, first = self.read(reader, PREVIEW, 9)
        earlier = deepcopy(first["hypothetical"])
        self.assertEqual([s["route_rates"] for s in earlier["steps"]], [[RB_PRICE]] * 2)
        fresh = self.goal(reader, RETURN, 11)
        self.assertNotIn("route_rates", fresh)
        self.assertEqual([r["before"] for r in fresh["changes"]], [0, 6, 0])
        self.goal(reader, BASE, 13)
        reverse = self.goal(reader, PRICE.replace("red to blue", "blue to red"), 15)
        self.assertEqual((reverse["request_turn"], reverse["scenario_turn"]), (11, 9))
        _, second = self.read(reader, PREVIEW, 17)
        steps = second["hypothetical"]["steps"]
        self.assertEqual(steps[:2], earlier["steps"])
        self.assertEqual([s["route_rates"] for s in steps[2:]], [[dict(**BR, cost=800, time=None)]] * 2)
        _, undo = self.read(reader, "Undo the last step.", 19)
        self.assertEqual(undo["hypothetical"]["steps"], steps[:-1])
        _, actual = self.read(reader, RECORDS, 21)
        self.assertEqual([int(f["entries"][-1]["value"]) for f in actual["facts"]], [6, 0, 0])

    def test_missing_defaults_are_local_to_the_immediate_reply(self):
        reader = self.offer(CLOSE, TWO)
        self.reject(reader, PRICE.replace("red to blue", "red to green"), 9)
        priced = self.goal(reader, PRICES, 11)
        self.assertEqual((priced["request_turn"], priced["blocked_routes"], priced["capacity"]), (3, [RB], 2))
        self.assertEqual(priced["route_rates"], [dict(**RG, cost=800, time=None)])
        self.assertEqual(priced["limits"]["cost"]["totals"], [2700])
        for text in (PREVIEW, RECORDS, "Cancel.", "Tell me a joke.",
                     "$1 per transfer.", "$1 per item and $0 per nut.", TIMES):
            with self.subTest(text=text):
                reader = self.offer()
                self.reject(reader, PRICE, 5)
                self.reject(reader, text, 7, local=False)
                self.reject(reader, PRICES, 9)
                self.reject(reader, PREVIEW, 11)
        reader = self.offer()
        self.reject(reader, PRICE, 5)
        reader.apply("New topic.", 7)
        self.assertFalse(reader.facts)
        self.assertIsNone(reader.pending_rates)
        self.reject(reader, PRICES, 9)
        self.reject(reader, PREVIEW, 11)

    def test_ambiguous_inactive_and_identical_endpoints_cannot_select_a_route(self):
        setup = SETUP.replace("green box", "red bin")
        question = NAMED.replace("green box", "red bin")
        self.reject(self.offer(BASE, question=question, setup=setup), PRICE, 7)
        reader = self.offer(BASE, question=question, setup=setup)
        priced = self.goal(reader, PRICE.replace("red to blue", "the red box to the blue box"), 7)
        self.assertEqual(priced["route_rates"], [RB_PRICE])
        for link in ("red to the red box", "green to green", "red to amber", "red to the white box"):
            for text in (PRICE, CLEAR):
                with self.subTest(link=link, text=text):
                    reader = Memory(decode(DECOYS))
                    reader.apply(SETUP, 1)
                    self.goal(reader, MOVE, 3)
                    self.goal(reader, BASE, 5)
                    self.reject(reader, text.replace("red to blue", link), 7)
                    self.reject(reader, PREVIEW, 9)

    def test_malformed_rates_never_reveal_or_preview_a_stale_plan(self):
        for text in (
                *(PRICE.replace("$8", value) for value in ("$-1", "-$1", "$0.001", "€4", "$1e3", "$10000000")),
                *(DURATION.replace("8 minutes", value) for value in (
                    "-1 minute", "0.01 minutes", "0.5 seconds", "1000000000 seconds")),
                PRICE.replace("per trip", "per item"), PRICE.replace("$8", "8 minutes"),
                BOTH.replace("takes 1 minute", "costs $2"), BOTH.replace("takes 1 minute", "takes $2"),
                PRICE.replace("red to blue", "red to blue or green"), CLEAR.replace("red to", "red and")):
            with self.subTest(text=text):
                reader = self.offer(BASE, PRICE)
                self.reject(reader, text, 9, local=False)
                self.reject(reader, PREVIEW, 11)
                self.assertIsNone(reader.scenario)

    def test_quoted_mixed_and_negated_controls_cannot_edit_records_or_apply_part_of_an_order(self):
        for text in (f"“{PRICE}”", f'"{DURATION}"', f"Do not {CLEAR_ALL}", "Don't " + CLEAR,
                     PRICE[:-1] + " and preview this plan.", BOTH[:-1] + " and save it.",
                     PRICE[:-1] + " assuming the blue box now has 3 bolts.",
                     CLEAR[:-1] + " and remove the trip limit.", CLEAR_ALL + " " + CLOSE,
                     PRICE + " " + DURATION, "Write a note saying " + PRICE):
            with self.subTest(text=text):
                reader = self.offer(BASE, PRICE)
                self.reject(reader, text, 9, local=False)
                self.reject(reader, PREVIEW, 11)
                self.assertIsNone(reader.scenario)

    def test_controls_expire_on_preview_reads_reset_edits_and_topic_changes(self):
        for text in (PREVIEW, RECORDS, "Cancel.", "New topic.", "Tell me a joke.",
                     "Forget the green box.", "Correction: the red box has 7 bolts."):
            for command in (PRICE, DURATION, CLEAR, CLEAR_ALL):
                with self.subTest(text=text, command=command):
                    reader = self.offer(BASE, PRICE)
                    reader.apply(text, 9)
                    self.reject(reader, command, 11, local=False)
                    self.assertIsNone(reader.pending_rates)
                    self.reject(reader, PREVIEW, 13)

    def test_no_rates_on_a_pair_or_an_unrelated_travel_question(self):
        for text in ("How many bolts should I move between red and blue to make them equal?",
                     "How many bolts should I move so red has at least 1 and blue has at least 4?"):
            reader = Memory()
            reader.apply(SETUP, 1)
            _, pair = self.read(reader, text, 3)
            self.assertIn(pair["goal"]["kind"], ("equal", "constraints"))
            self.reject(reader, PRICE, 5)
            self.assertIsNone(reader.pending_rates)
            self.reject(reader, PREVIEW, 7)
        for text in ("What if the route from Boston to Cambridge takes 8 minutes per trip?",
                     "What are the route rates for trains?", "How much does a trip to Boston cost?"):
            for reader in (Memory(), self.offer()):
                self.assertIsNone(self.read(reader, text, 5), text)
                self.assertIsNone(reader.plan)
                self.assertIsNone(reader.pending_rates)

    def test_assistant_text_cannot_supply_remove_or_invent_a_rate(self):
        _, plain = Memory().replay(turns(SETUP, "OK", MOVE, "OK", BASE, PRICE, PREVIEW))
        steps = plain["hypothetical"]["steps"]
        self.assertEqual(len(steps), 1)
        self.assertNotIn("route_rates", steps[0])
        _, via = Memory().replay(turns(SETUP, "OK", MOVE, "OK", BASE, "OK", PRICE, CLEAR_ALL, PREVIEW))
        self.assertEqual([s["route_rates"] for s in via["hypothetical"]["steps"]], [[RB_PRICE]] * 2)
        _, blocked = Memory().replay(turns(SETUP, "OK", MOVE, "OK", PRICE, PRICES, PREVIEW))
        self.assertEqual(blocked["goal"]["status"], "blocked")
        self.assertNotIn("hypothetical", blocked)

    def test_saved_input_replay_recomputes_projections_and_fails_closed_after_deletion(self):
        history = turns(SPLIT, "Blue had 8117.", BASE, "Green had 8115.", PRICE, "Total 8120.", PREVIEW)
        for count in (6, 9):
            saved = decode([dict(SAVED[0], value=str(count)), *SAVED[1:], *DECOYS])
            before = deepcopy(saved)
            answer = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(
                history, mode="adaptive", saved_facts=saved)
            self.assertEqual(saved, before)
            self.assertNotRegex(json.dumps(answer), PRIVATE)
            scenario = answer["audit"]["conversation_memory"]["hypothetical"]
            self.assertEqual([row["after"] for row in scenario["changes"]], [count // 3] * 3)
            self.assertEqual([s["route_rates"] for s in scenario["steps"]], [[RB_PRICE]] * 2)
            self.assertEqual([s["amount"] for s in scenario["steps"]], [count * 2 // 3, count // 3])
        for saved in ([], decode([*SAVED[:2], *DECOYS])):
            answer, audit = Memory(saved).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_prior_quotes_and_replies_stay_out_of_model_prompts_even_after_records_change(self):
        history = turns(NAMED, "Red had 8117.", PRICE, "Blue had 8114.", PRICES, "Total 8120.",
                        DURATION, "Blue has 9311.", TIMES, "Green had 8115.", CLEAR, "Blue now has 9313.",
                        PREVIEW, "Total 9316.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(
                history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
