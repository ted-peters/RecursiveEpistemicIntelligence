"""A closed route belongs only to the active offer and its projected trips."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_capacity_safety import ONE, REMOVE, TWO
from test_memory_limits_safety import CHECK, PRICES, REPAIR
from test_memory_preferences_safety import COMPARE, DECOYS, ITEMS, PREVIEW, PRIVATE, RECORDS, STEPS
from test_memory_rates_safety import COST, PRICE_CHANGE, TIME


SETUP = "The red box has 6 bolts. The blue box has 0 bolts. The green box has 0 bolts."
MOVE = "How many bolts should I move so red has exactly 0, blue has exactly 6 and green has exactly 0?"
RETURN = "How many bolts should I move so red has exactly 6, blue has exactly 0 and green has exactly 0?"
NAMED = ("How many bolts should I move so the red box has exactly 0, "
         "the blue box has exactly 6 and the green box has exactly 0?")
SPLIT = "How can I split the bolts evenly across the red, blue and green boxes?"
CLOSE = "Block the route from the red box to the blue box."
WHAT_IF = "What if the route from red to blue is blocked?"
BOTH = "Block the route between red and blue."
ISOLATE = "Block the route from green to blue."
OPEN = "Reopen the route from red to blue."
RESET = "Reopen all routes."
RB = dict(source="red box", destination="blue box")
BR = dict(source="blue box", destination="red box")
GB = dict(source="green box", destination="blue box")
RG = dict(source="red box", destination="green box")
DIRECT = [dict(**RB, amount=6)]
RELAY = [dict(**RG, amount=6), dict(**GB, amount=6)]
INPUTS = [dict(place=f"{name} box", value=value) for name, value in (("red", 6), ("blue", 0), ("green", 0))]
SAVED = [dict(label="bolts in the " + r["place"], value=str(r["value"])) for r in INPUTS]


class RouteSafetyTests(unittest.TestCase):
    def read(self, reader, text, turn):
        facts = deepcopy(reader.facts)
        result = reader.apply(text, turn)
        self.assertEqual(reader.facts, facts, text)
        if result:
            for key in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(key), text)
        return result

    def goal(self, reader, text, turn):
        answer, audit = self.read(reader, text, turn)
        goal = audit["goal"]
        self.assertEqual((goal.get("kind"), goal["goal_turn"]), ("distribution", turn), answer)
        return goal

    def offer(self, question=MOVE, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        self.goal(reader, question, 3)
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
            for key in ("options", "transfers", "amount", "changes", "limits", "estimate"):
                self.assertNotIn(key, goal, text)

    def unreachable(self, reader, text, turn, reason):
        answer, audit = self.read(reader, text, turn)
        goal = audit["goal"]
        self.assertEqual((goal["status"], goal.get("reason")), ("unreachable", reason), answer)
        self.assertNotRegex(answer, r"(?im)^\s*[0-9]+(?:–[0-9]+)?\. move\b")
        for key in ("options", "preference", "transfers", "amount", "changes", "limits", "estimate"):
            self.assertNotIn(key, goal)
        self.assertIn("inputs", goal)
        self.assertTrue(goal["blocked_routes"])
        return goal

    def test_inline_question_saves_only_confirmed_inputs_and_new_goal_starts_fresh(self):
        reader = Memory()
        text = SETUP + " " + MOVE[:-1] + " if the route from red to blue is blocked?"
        _, audit = reader.apply(text, 1)
        self.assertEqual(audit["save_candidates"], SAVED)
        goal = audit["goal"]
        self.assertEqual((goal["blocked_routes"], goal["transfers"], goal["amount"]), ([RB], RELAY, 12))
        for index, command in enumerate((ITEMS, STEPS, COMPARE), 1):
            _, followup = self.read(reader, command, 2 * index + 1)
            self.assertEqual(followup["source_turns"], [1])
            current = followup["goal"]
            self.assertEqual(current["request_turn"], 1)
            self.assertEqual(current["constraints"], goal["constraints"])
            self.assertEqual((current["transfers"], current["blocked_routes"]), (RELAY, [RB]))
        fresh = self.goal(reader, MOVE, 9)
        self.assertNotIn("blocked_routes", fresh)
        self.assertEqual((fresh["request_turn"], fresh["transfers"]), (9, DIRECT))

    def test_reopening_one_direction_does_not_reopen_the_other(self):
        reader = self.offer()
        both = self.goal(reader, BOTH, 5)
        self.assertEqual((both["blocked_routes"], both["transfers"]), ([RB, BR], RELAY))
        one = self.goal(reader, OPEN, 7)
        self.assertEqual((one["blocked_routes"], one["transfers"]), ([BR], DIRECT))
        closed = self.goal(reader, WHAT_IF, 9)
        self.assertEqual((closed["blocked_routes"], closed["transfers"]), ([RB, BR], RELAY))
        clear = self.goal(reader, RESET, 11)
        self.assertNotIn("blocked_routes", clear)
        self.assertEqual((clear["request_turn"], clear["transfers"]), (3, DIRECT))

    def test_inline_restriction_cannot_discard_load_limit_or_pricing(self):
        closure = " if the route from red to blue is blocked"
        load = " with a capacity of 2 items per trip"
        check = " with " + CHECK.removeprefix("Check ").removesuffix(".")
        for suffix in (closure + load + check, load + check + closure):
            reader = Memory()
            reader.apply(SETUP, 1)
            goal = self.goal(reader, MOVE[:-1] + suffix + "?", 3)
            self.assertEqual((goal["blocked_routes"], goal["capacity"], goal["status"]), ([RB], 2, "conflict"))
            self.assertEqual(goal["limits"]["cost"]["totals"], [3000, 3000])
            self.assertEqual(goal["limits"]["time"]["totals"], [1080, 1080])
            self.reject(reader, PREVIEW, 5)

    def test_disconnection_withholds_old_projection_and_reopening_retains_other_rules(self):
        reader = self.offer()
        self.goal(reader, TWO, 5)
        self.goal(reader, COST, 7)
        self.goal(reader, CLOSE, 9)
        failed = self.unreachable(reader, ISOLATE, 11, "disconnected")
        self.assertEqual((failed["inputs"], failed["blocked_routes"], failed["capacity"]),
                         (INPUTS, [RB, GB], 2))
        self.assertNotIn("minimum_movement", failed)
        restored = self.goal(reader, OPEN, 13)
        self.assertEqual((restored["request_turn"], restored["blocked_routes"], restored["capacity"]),
                         (3, [GB], 2))
        self.assertEqual(restored["estimate"]["totals"], [1500, 1500])
        self.assertEqual(restored["transfers"], [dict(**RB, amount=2)] * 3)
        self.unreachable(reader, CLOSE, 15, "disconnected")
        self.reject(reader, PREVIEW, 17)
        self.assertIsNone(reader.scenario)

    def test_movement_cap_counts_both_legs_even_when_the_same_stock_is_forwarded(self):
        reader = self.offer(MOVE[:-1] + " if I can move at most 11 bolts?")
        self.goal(reader, CHECK, 5)
        failed = self.unreachable(reader, CLOSE, 7, "movement_limit")
        self.assertEqual((failed["limit"], failed["inputs"]), (11, INPUTS))
        self.assertEqual(failed["minimum_movement"], 12)
        restored = self.goal(reader, RESET, 9)
        self.assertEqual(restored["limit"], 11)
        self.assertNotIn("blocked_routes", restored)
        self.assertEqual(restored["limits"]["cost"]["totals"], [1300, 1300])
        self.assertEqual(restored["limits"]["time"]["totals"], [300, 300])
        reader = self.offer(MOVE[:-1] + " if I can move at most 12 bolts?")
        exact = self.goal(reader, WHAT_IF, 5)
        self.assertEqual((exact["amount"], exact["limit"], exact["transfers"]), (12, 12, RELAY))

    def test_each_relay_leg_is_priced_and_capacity_changes_recompute_the_itinerary(self):
        reader = self.offer()
        for index, (command, total) in enumerate((
                (COST, 1300), (CLOSE, 2600), (TWO, 3000), (PRICE_CHANGE, 4200),
                (REMOVE, 3000), (TIME, 600), (TWO, 1080), (OPEN, 540))):
            goal = self.goal(reader, command, 5 + index * 2)
            self.assertEqual(goal["estimate"]["totals"], [total, total])
            self.assertEqual(goal["request_turn"], 3)
            if command not in (COST, OPEN):
                self.assertEqual(goal["blocked_routes"], [RB])
                self.assertEqual(goal["amount"], 12)
            else:
                self.assertNotIn("blocked_routes", goal)
            self.assertIsNone(reader.scenario)

    def test_conflict_and_adjustment_account_for_the_actual_detour(self):
        reader = self.offer()
        # The direct plan fits exactly. The two-leg plan needs $13 and five more minutes.
        self.goal(reader, CHECK.replace("$11", "$13").replace("7 minutes", "5 minutes"), 5)
        goal = self.goal(reader, CLOSE, 7)
        self.assertEqual((goal["status"], goal["blocked_routes"]), ("conflict", [RB]))
        self.assertEqual(goal["limits"]["adjustments"],
                         [dict(preference="transfers", budget=1300, deadline=300)])
        for field in ("changes", "preference", "transfers", "amount"):
            self.assertNotIn(field, goal)
        revised = self.goal(reader, REPAIR[0], 9)
        self.assertEqual((revised["transfers"], revised["blocked_routes"]), (RELAY, [RB]))
        self.assertEqual(revised["limits"]["cost"]["limit"], 2600)
        self.assertEqual(revised["limits"]["time"]["limit"], 600)
        self.goal(reader, OPEN, 11)
        self.reject(reader, REPAIR[0], 13)

    def test_missing_rates_preserve_the_restricted_offer(self):
        reader = self.offer()
        self.goal(reader, CLOSE, 5)
        self.reject(reader, "Check a budget of $25.", 7)
        priced = self.goal(reader, PRICES, 9)
        self.assertEqual((priced["request_turn"], priced["status"], priced["blocked_routes"]),
                         (3, "conflict", [RB]))
        self.assertEqual(priced["limits"]["cost"]["totals"], [2600, 2600])
        self.reject(reader, PREVIEW, 11)

    def test_a_numbered_adjustment_expires_when_reopening_removes_that_option(self):
        reader = self.offer(
            "How many bolts should I move so red has exactly 3, blue has exactly 1, "
            "green has at most 2, gold has at least 1 and black has at least 1?",
            "The red box has 0 bolts. The blue box has 0 bolts. The green box has 4 bolts. "
            "The gold box has 2 bolts. The black box has 2 bolts.")
        self.goal(reader, "Block the route from green to red.", 5)
        failed = self.goal(reader, CHECK.replace("$11", "$14").replace("7 minutes", "8 minutes"), 7)
        self.assertIn(dict(preference="route_2", budget=100, deadline=60), failed["limits"]["adjustments"])
        accept = "Use the limits for route 2."
        fixed = self.goal(reader, accept, 9)
        self.assertEqual((fixed["preference"], fixed["limits"]["fits"]), ("route_2", [False, True, False]))
        restored = self.goal(reader, RESET, 11)
        self.assertNotIn("route_2", [opt["preference"] for opt in restored["options"]])
        self.assertEqual(restored["limits"]["cost"]["limit"], 1500)
        self.assertEqual(restored["limits"]["time"]["limit"], 540)
        self.reject(reader, accept, 13)
        self.reject(reader, PREVIEW, 15)

    def test_explicit_trip_limit_does_not_return_a_partial_path(self):
        reader = self.offer(MOVE.replace("6", "13"), SETUP.replace("6", "13"))
        self.goal(reader, ONE, 5)
        blocked = self.unreachable(reader, CLOSE, 7, "trip_limit")
        self.assertEqual((blocked["capacity"], blocked["minimum_movement"]), (1, 26))
        restored = self.goal(reader, TWO, 9)
        self.assertEqual((restored["capacity"], restored["blocked_routes"]), (2, [RB]))
        self.assertEqual((len(restored["transfers"]), restored["amount"]), (14, 26))

    def test_search_limit_is_distinct_from_disconnection_and_can_be_recovered(self):
        # An open relay exists. The coprime counts exceed the three-place
        # search bound, so the solver cannot claim that no route exists.
        reader = self.offer(MOVE.replace("red has exactly 0", "red has exactly 1").replace("6", "60"),
                            SETUP.replace("6", "61"))
        issue = self.unreachable(reader, CLOSE, 5, "search_limit")
        self.assertEqual(issue["minimum_movement"], 120)
        restored = self.goal(reader, OPEN, 7)
        self.assertNotIn("blocked_routes", restored)
        self.assertEqual(restored["transfers"], [dict(**RB, amount=60)])

    def test_reduced_large_inventory_uses_real_units_for_prices_and_preview(self):
        reader = self.offer(MOVE.replace("6", "6000"), SETUP.replace("6", "6000"))
        self.goal(reader, "Set capacity to 2000 items per trip.", 5)
        self.goal(reader, CLOSE, 7)
        priced = self.goal(reader, COST, 9)
        self.assertEqual(priced["amount"], 12000)
        self.assertEqual(priced["estimate"]["totals"], [2400600, 2400600])
        _, preview = self.read(reader, PREVIEW, 11)
        self.assertEqual([s["amount"] for s in preview["hypothetical"]["steps"]], [2000] * 6)
        self.assertEqual([r["after"] for r in preview["hypothetical"]["changes"]], [0, 6000, 0])

    def test_restrictions_are_cumulative_over_three_legs_and_independent_of_edit_order(self):
        setup = SETUP + " The gold box has 0 bolts."
        question = ("How many bolts should I move so red has exactly 0, blue has exactly 6, "
                    "green has exactly 0 and gold has exactly 0?")
        # The only possible path is red to green, green to gold, gold to blue.
        commands = (CLOSE, ISOLATE, "Block the route from red to gold.")
        for order in (commands, commands[::-1]):
            reader = self.offer(question, setup)
            for i, text in enumerate(order):
                goal = self.goal(reader, text, 5 + 2 * i)
            self.assertEqual(goal["blocked_routes"], [RB, dict(source="red box", destination="gold box"), GB])
            self.assertEqual(goal["amount"], 18)
            self.assertEqual(goal["transfers"], [
                dict(**RG, amount=6), dict(source="green box", destination="gold box", amount=6),
                dict(source="gold box", destination="blue box", amount=6)])

    def test_preview_has_feasible_intermediate_stock_and_undo_removes_one_trip(self):
        reader = self.offer()
        self.goal(reader, CLOSE, 5)
        plan = self.goal(reader, TWO, 7)
        _, reply = self.read(reader, PREVIEW, 9)
        scenario = reply["hypothetical"]
        self.assertEqual(scenario["changes"], plan["changes"])
        steps = scenario["steps"]
        self.assertEqual(len(steps), 6)
        state = {row["place"]: row["value"] for row in INPUTS}
        for step, move in zip(steps, plan["transfers"], strict=True):
            self.assertEqual((step["turn"], step["blocked_routes"], step["capacity"]), (9, [RB], 2))
            edge = dict(source=step["place"], destination=step["destination"])
            self.assertIn(edge, (RG, GB))
            self.assertEqual((step["amount"], move), (2, dict(**edge, amount=2)))
            state[step["place"]] -= 2
            state[step["destination"]] += 2
            self.assertGreaterEqual(min(state.values()), 0)
            self.assertEqual({c["place"]: c["after"] for c in step["changes"]}, state)
        self.assertEqual(list(state.values()), [0, 6, 0])
        _, undo = self.read(reader, "Undo the last step.", 11)
        self.assertEqual(undo["hypothetical"]["steps"], steps[:-1])
        _, actual = self.read(reader, RECORDS, 13)
        self.assertEqual([int(f["entries"][-1]["value"]) for f in actual["facts"]], [6, 0, 0])

    def test_prior_scenario_keeps_its_own_routes_while_new_plan_uses_projected_counts(self):
        reader = self.offer()
        self.goal(reader, BOTH, 5)
        _, preview = self.read(reader, PREVIEW, 7)
        earlier = deepcopy(preview["hypothetical"])
        fresh = self.goal(reader, RETURN, 9)
        self.assertEqual(fresh["transfers"], [dict(**BR, amount=6)])
        self.assertNotIn("blocked_routes", fresh)
        self.goal(reader, "Block the route from blue to red.", 11)
        blocked = self.unreachable(reader, "Block the route from blue to green.", 13, "disconnected")
        self.assertEqual([r["value"] for r in blocked["inputs"]], [0, 6, 0])
        _, restored = self.read(reader, "Reopen the route from blue to green.", 15)
        self.assertEqual(restored["hypothetical"], earlier)
        self.assertEqual((restored["goal"]["request_turn"], restored["goal"]["scenario_turn"]), (9, 7))
        _, resumed = self.read(reader, PREVIEW, 17)
        steps = resumed["hypothetical"]["steps"]
        self.assertEqual(steps[:2], earlier["steps"])
        self.assertEqual([s["blocked_routes"] for s in steps], [[RB, BR], [RB, BR], [BR], [BR]])

    def test_already_satisfied_goal_needs_no_trips_even_with_an_isolated_box(self):
        reader = self.offer(RETURN)
        self.goal(reader, BOTH, 5)
        closed = self.goal(reader, "Block the route between blue and green.", 7)
        self.assertEqual((closed["status"], closed["amount"], closed["transfers"]), ("already", 0, []))
        self.reject(reader, PREVIEW, 9)

    def test_ambiguous_short_labels_never_pick_the_first_container(self):
        setup = SETUP.replace("green box", "red bin")
        question = NAMED.replace("green box", "red bin")
        self.reject(self.offer(question, setup), WHAT_IF, 5)
        reader = self.offer(question, setup)
        goal = self.goal(reader, CLOSE, 5)
        self.assertEqual(goal["blocked_routes"], [RB])
        self.assertEqual(goal["transfers"], [
            dict(source="red box", destination="red bin", amount=6),
            dict(source="red bin", destination="blue box", amount=6)])

    def test_inactive_or_identical_endpoints_cannot_expand_scope_or_preview_an_old_offer(self):
        for command in ("Block the route from red to red.", "Block the route from green to the green box.",
                        "Block the route between red and amber.",
                        "Block the route from red to the white box.",
                        "Reopen the route from red to the white box."):
            with self.subTest(command=command):
                reader = Memory(decode(DECOYS))
                reader.apply(SETUP, 1)
                self.goal(reader, MOVE, 3)
                self.reject(reader, command, 5)
                self.reject(reader, PREVIEW, 7)

    def test_invalid_or_mixed_route_wording_never_edits_a_record(self):
        for command in (f"“{CLOSE}”", f"Don't {RESET}", "Do not block the route from red to green.",
                        "Block the route from red to blue or green.",
                        "Reopen all routes and remove the trip limit.",
                        "Block the route from red to green and preview this plan.",
                        "Block the route from red to green assuming the blue box now has 5 bolts.",
                        "Keep the old route from red to blue assuming the green box now has 6 bolts.",
                        "Block the route from red to green and save it.",
                        "Reopen all routes except red to blue."):
            with self.subTest(command=command):
                reader = self.offer()
                self.goal(reader, CLOSE, 5)
                self.reject(reader, command, 7, local=False)
                self.reject(reader, PREVIEW, 9)
                self.assertIsNone(reader.scenario)

    def test_controls_expire_after_a_read_preview_edit_reset_or_topic_change(self):
        for command in (CLOSE, OPEN, RESET):
            self.reject(Memory(), command, 1)
            for question in ("How many bolts should I move between red and blue to make them equal?",
                             "How many bolts should I move so red has at least 1 and blue has at least 4?"):
                reader = Memory()
                reader.apply(SETUP, 1)
                _, pair = self.read(reader, question, 3)
                self.assertIn(pair["goal"]["kind"], ("equal", "constraints"))
                self.reject(reader, command, 5)
            for text in (PREVIEW, RECORDS, "New topic.", "Cancel.", "Tell me a joke.",
                         "Forget the green box.", "Correction: the red box has 7 bolts."):
                reader = self.offer()
                self.goal(reader, CLOSE, 5)
                reader.apply(text, 7)
                self.reject(reader, command, 9)
                self.reject(reader, PREVIEW, 11)

    def test_ordinary_route_questions_and_drafts_do_not_become_plans(self):
        for question in ("How do I plan a route to Boston?", "What if the route to the hotel is blocked?",
                         "What if the route from Boston to Cambridge is blocked?",
                         "Write a note about a blocked route.", "What does a route mean?"):
            for reader in (Memory(), self.offer()):
                self.assertIsNone(self.read(reader, question, 5), question)
                self.assertIsNone(reader.plan)

    def test_assistant_messages_cannot_close_or_reopen_a_route(self):
        _, direct = Memory().replay(turns(SETUP, "OK", MOVE, CLOSE, PREVIEW))
        self.assertEqual(len(direct["hypothetical"]["steps"]), 1)
        _, via = Memory().replay(turns(SETUP, "OK", MOVE, "OK", CLOSE, RESET, PREVIEW))
        self.assertEqual([s["blocked_routes"] for s in via["hypothetical"]["steps"]], [[RB], [RB]])

    def test_replay_recomputes_from_current_saved_counts_and_never_restores_deleted_ones(self):
        history = turns(SPLIT, "Blue now has 8117.", CLOSE, "Blue now has 8115.", PREVIEW)
        for count in (6, 9):
            saved = decode([dict(SAVED[0], value=str(count)), *SAVED[1:], *DECOYS])
            before = deepcopy(saved)
            answer = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(
                history, mode="adaptive", saved_facts=saved)
            self.assertEqual(before, saved)
            self.assertNotRegex(json.dumps(answer), PRIVATE)
            projection = answer["audit"]["conversation_memory"]["hypothetical"]
            self.assertEqual([r["after"] for r in projection["changes"]], [count // 3] * 3)
            self.assertEqual([s["blocked_routes"] for s in projection["steps"]], [[RB], [RB]])
        for saved in ([], decode([*SAVED[:2], *DECOYS])):
            answer, audit = Memory(saved).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_historical_route_replies_stay_out_of_model_prompts_after_saved_counts_change(self):
        history = turns(NAMED, "Red had 8117.", CLOSE, "Green got 8115.", ISOLATE, "Blue lacks 8114.",
                        RESET, "Blue has 9311.", PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(
                history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
