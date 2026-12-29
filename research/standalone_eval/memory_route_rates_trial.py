"""Exercise directed trip prices and times on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_route_rates_trial. Supply
--replay-baseline /path/to/previous/REI to score the same conversations
against the prior release. The reference search enumerates individual
legal trips, independently of the production flow solver.
"""
import argparse
from collections import deque
from dataclasses import dataclass, replace
from functools import cache
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow, itinerary
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import Case, DECOYS, PREVIEW, RECORDED, SPLIT, rows
from .memory_hypothetical_trial import amounts, evidence, no_write
from .memory_limits_trial import CHEAP, QUICK, Limits, blocked, both, budget, deadline
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, ITEMS, NAMED, QUESTION, SAVED,
                                       SCENARIO, SETUP, TRADE, TRANSFERS, cap, feasible)
from .memory_rates_trial import COST, FAST, Rates, cost, time
from .memory_routes_trial import (BINS, BOTH, CHAIN, CLEAR, DELIVER, MIDDLE, NAMES, RB, Edit,
                                  NoRoute, close, optima, relay, reopen, verify_offer)


PREVIOUS = "e7f22b56611e8649d7aaaae087ac421b3ddd1f65"
RUNTIME = "e59ac6b2510f9e6db123c410cecef638cb0568f7cbba9d89e64e0b0d8b95e546"
BASELINE = dict(directions=0, alternatives=0, capacity=0, closures=0, limits=0, changes=0,
                clarification=0, scenarios=0, saved=0, invalid=0, expired=1, controls=7)


@dataclass(frozen=True)
class Price:
    source: int
    destination: int
    cost: int | None = None
    time: int | None = None


def link(i, j, cents=None, seconds=None):
    terms = []
    if cents is not None:
        terms.append("costs " + COST[1].visible(cents))
    if seconds is not None:
        terms.append("takes " + FAST[1].visible(seconds))
    return (f"The route from {NAMES[i]} to {NAMES[j]} " + " and ".join(terms) + " per trip.",
            Price(i, j, cents, seconds))


def joint(b, d, objective=TRANSFERS):
    return Limits(b * 100, d * 60, FLAT[1], CLOCK[1], objective)


def check_both(b, d):
    return (f"Check a budget of ${b} and a deadline of {d} minutes at {DEFAULTS}.", joint(b, d))


FLAT = cost("$1", "$0", 100, 0)
CLOCK = time("2 minutes", "0 seconds", 120, 0)
MONEY = "$1 per transfer and $0 per item"
TIME = "2 minutes per transfer and 0 seconds per item"
DEFAULTS = f"{MONEY}, {TIME}"
EXTRA = ("The route from red to blue costs $8 per trip.", Price(0, 1, 800))
SLOW = ("What if the route from red to blue takes 8 minutes per trip?", Price(0, 1, time=480))
EXPRESS = ("The route from red to blue costs $8 and takes 1 minute per trip.", Price(0, 1, 800, 60))
CHEAPER = CHEAP, "cost"
FASTER = QUICK, "time"
COMPARE = "Compare all plans.", None
CLEAR_ONE = "Clear the rates from red to blue.", Price(0, 1)
CLEAR_ALL = "Clear all route rates.", "clear"
TO_GOLD = link(1, 3, 800)
VIA_GREEN = link(0, 2, 0, 240)
VIA_GOLD = link(0, 3, 200, 0)
# Two legal relays with identical trip and item counts, one cheaper and one faster.
RELAYS = check_both(10, 10), RB, VIA_GREEN, VIA_GOLD
# At capacity three, only a mixture of direct trips and relays meets both limits.
MIXED = THREE, check_both(10, 5), EXPRESS
SCRIPTS = {
    "directions": (
        follow(DELIVER, FLAT, EXTRA), follow(DELIVER, CLOCK, SLOW),
        follow(DELIVER, FLAT, link(1, 0, 800)), follow(DELIVER, CLOCK, link(1, 0, seconds=480)),
        follow(DELIVER, FLAT, link(1, 0, 800), EXTRA, CLEAR_ONE),
        follow(DELIVER, COST, ("The route from the red box to the blue box costs $19 per trip.",
                               Price(0, 1, 1900))),
        follow(BINS, FLAT, ("The route from bin A to bin B costs $8 per trip.", EXTRA[1])),
        follow(Case(SPLIT, (2, 2, 2)), FLAT, EXTRA),
    ),
    "alternatives": (
        follow(CHAIN, *RELAYS), follow(CHAIN, *RELAYS, FASTER),
        follow(CHAIN, *RELAYS, FASTER, CHEAPER), follow(CHAIN, *RELAYS, BY_ITEMS),
        follow(CHAIN, *RELAYS, ("Choose route 2.", "route_2")),
        follow(DELIVER, FLAT, EXTRA, COMPARE, ("Choose route 1.", "route_1")),
        follow(DELIVER, FLAT, link(0, 1, 200)), follow(DELIVER, CLOCK, link(0, 1, seconds=0)),
        follow(DELIVER, FLAT, EXTRA, link(0, 2, 0), link(2, 1, 0)),
        follow(TRADE, COST, TO_GOLD), follow(MIDDLE, both(20, 10), link(2, 0, 800, 45)),
    ),
    "capacity": (
        follow(DELIVER, THREE, FLAT, EXTRA), follow(DELIVER, FAST, SLOW, TWO),
        follow(DELIVER, TWO, COST, link(0, 1, 950), THREE, REMOVE),
        follow(DELIVER, *MIXED), follow(DELIVER, *MIXED, TWO),
        follow(DELIVER, ONE, FLAT, EXTRA, ("Choose route 4.", "route_4")),
        follow(relay(5), TWO, cost("$1.25", "$0.05", 125, 5), link(0, 1, 364)),
        follow(relay(12), ONE, RB, FLAT, EXTRA), follow(relay(13), ONE, FLAT, EXTRA, RB, TWO),
    ),
    "closures": (
        follow(DELIVER, FLAT, EXTRA, close(2, 1)), follow(DELIVER, CLOCK, SLOW, close(0, 2), CLEAR),
        follow(DELIVER, FLAT, EXTRA, BOTH, reopen(0, 1)),
        follow(CHAIN, *RELAYS, close(2, 1)), follow(CHAIN, *RELAYS, CLEAR, FASTER),
        follow(DELIVER, FLAT, EXTRA, RB, close(0, 2)),
        follow(DELIVER, FLAT, EXTRA, BOTH, close(2, 1), reopen(0, 1)),
        follow(cap(DELIVER, 11), FLAT, EXTRA, RB), follow(cap(DELIVER, 12), COST, link(0, 1, 2000), RB),
    ),
    "limits": (
        follow(DELIVER, budget(14), EXTRA), follow(DELIVER, deadline(600), SLOW),
        follow(DELIVER, both(26, 10), EXPRESS), follow(DELIVER, both(19, 9), EXPRESS),
        follow(DELIVER, THREE, check_both(9, 4), EXPRESS),
        follow(DELIVER, THREE, check_both(9, 4), EXPRESS, ("Use the limits for route 2.", joint(10, 5, "route_2"))),
        follow(DELIVER, check_both(20, 10), EXPRESS, FASTER, CHEAPER),
        follow(DELIVER, check_both(20, 10), EXPRESS, ("Set the budget to $1.", joint(1, 10, "cost"))),
        follow(cap(DELIVER, 6), FLAT, EXTRA),
    ),
    "changes": (
        follow(DELIVER, FLAT, EXTRA, link(0, 1, 50)), follow(DELIVER, FLAT, EXTRA, CLEAR_ONE),
        follow(DELIVER, FLAT, EXTRA, link(1, 0, 250), CLEAR_ONE),
        follow(DELIVER, FLAT, EXTRA, link(2, 1, 300), CLEAR_ALL),
        follow(DELIVER, both(26, 10), EXPRESS, CLEAR_ALL),
        follow(DELIVER, check_both(20, 10), EXTRA, SLOW, link(0, 1, 0)),
        follow(DELIVER, FLAT, EXTRA, BY_TRANSFERS), follow(DELIVER, FLAT, EXTRA, BY_ITEMS),
        follow(DELIVER, FLAT, EXTRA, COST),
        follow(DELIVER, FLAT, EXTRA, (DELIVER.question, TRANSFERS)),
    ),
    "clarification": (
        follow(DELIVER, EXTRA, (MONEY + ".", FLAT[1])),
        follow(DELIVER, SLOW, (TIME + ".", CLOCK[1])),
        follow(DELIVER, FLAT, SLOW, (TIME + ".", CLOCK[1])),
        follow(DELIVER, CLOCK, EXTRA, (MONEY + ".", FLAT[1])),
        follow(DELIVER, EXPRESS, (DEFAULTS + ".", Limits(cost=FLAT[1], time=CLOCK[1], objective="cost"))),
        follow(DELIVER, RB, EXTRA, (MONEY + ".", FLAT[1])),
        follow(DELIVER, THREE, EXPRESS, (DEFAULTS + ".", Limits(cost=FLAT[1], time=CLOCK[1], objective="cost"))),
    ),
    "scenarios": (
        follow(SCENARIO, COST, TO_GOLD), follow(SCENARIO, TWO, COST, TO_GOLD, close(1, 3)),
        follow(SCENARIO, both(25, 15), link(2, 0, 300, 35), FASTER),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), FLAT, TO_GOLD),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), TWO, both(14, 9), TO_GOLD),
    ),
    "invalid": (
        (SETUP, QUESTION, "The route from red to pink costs $4 per trip."),
        (SETUP, QUESTION, "The route from red to red costs $4 per trip."),
        (SETUP, QUESTION, "The route from red to blue costs $-4 per trip."),
        (SETUP, QUESTION, "The route from red to blue costs $1.001 per trip."),
        (SETUP, QUESTION, "The route from red to blue takes 0.1 seconds per trip."),
        (SETUP, QUESTION, "The route from red to blue takes $2 per trip."),
        (SETUP, QUESTION, "The route from red to blue costs $2 per trip and save it."),
        (SETUP, QUESTION, "The route from red to blue costs $2 per trip and preview this plan."),
        (SETUP, QUESTION, FLAT[0], EXTRA[0], "Clear the rates from red to pink."),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, EXTRA[0]), (SETUP, QUESTION, RECORDED, SLOW[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", EXPRESS[0]),
        (SETUP, QUESTION, "Start over.", EXTRA[0]),
        (SETUP, QUESTION, FLAT[0], EXTRA[0], PREVIEW, CLEAR_ONE[0]),
        (SETUP, QUESTION, FLAT[0], EXTRA[0], RECORDED, CLEAR_ALL[0]),
    ),
    "controls": (
        follow(DELIVER, RB), follow(DELIVER, THREE, COST, RB), follow(CHAIN, BOTH, reopen(0, 1)),
        follow(MIDDLE, close(2, 0), both(15, 9)), follow(TRADE, TWO, close(1, 3)),
        follow(SCENARIO, close(1, 3), FAST), follow(BINS, ("Block the route from bin A to bin B.", RB[1])),
    ),
}


def trip(price, cost, time, n):
    """Rate overrides replace only the base charge. Zero is a valid override."""
    def total(rate, override):
        if not rate:
            return None
        base = rate.transfer if override is None else override
        return base + rate.item * n

    return dict(cost=total(cost, price.cost), time=total(time, price.time))


def admit(frontier, score):
    """Keep unique, nondominated four-dimensional scores."""
    def dominates(a, b):
        return a[0] <= b[0] and a[1] <= b[1] and a[2] <= b[2] and a[3] <= b[3]

    if any(dominates(other, score) for other in frontier):
        return False
    frontier[:] = [other for other in frontier if not dominates(score, other)]
    frontier.append(score)
    return True


@cache
def search(case, capacity, closed, prices, cost, time):
    """Walk the inventory graph one load at a time, including all partial loads.

    Any continuation from identical stock is possible at no higher expense
    from a dominating prefix, including under movement and trip limits.
    Once an inventory meets the goal, extra trips cannot improve any metric.
    """
    initial = case.projected or case.counts
    n = len(initial)
    rates = {(p.source, p.destination): p for p in prices}
    choices = []
    for i in range(n):
        for j in range(n):
            if i == j or (i, j) in closed:
                continue
            price = rates.get((i, j), Price(i, j))
            for load in range(1, (capacity or sum(initial)) + 1):
                bill = trip(price, cost, time, load)
                choices.append((i, j, load, bill["cost"] or 0, bill["time"] or 0))
    zero = (0, 0, 0, 0)
    queue = deque([(initial, zero)])
    reached = {initial: [zero]}
    results = []
    while queue:
        stock, score = queue.popleft()
        if score not in reached[stock]:
            continue
        if feasible(stock, case.rules):
            admit(results, score)
            continue
        steps, moved, money, seconds = score
        if steps == 24:
            continue
        for i, j, load, charge, duration in choices:
            if load > stock[i] or (case.limit is not None and moved + load > case.limit):
                continue
            state = list(stock)
            state[i] -= load
            state[j] += load
            state = tuple(state)
            candidate = (steps + 1, moved + load, money + charge, seconds + duration)
            if admit(reached.setdefault(state, []), candidate):
                queue.append((state, candidate))
    if not results:
        reason = optima(case, closed, capacity)
        check(isinstance(reason, NoRoute), "Reference searches disagree on reachability")
        return reason
    return sorted(results)


def rank(answer, scores, limits):
    """Independently compute all overruns, minimal repairs, ties and recommendations."""
    gaps = [(max(0, c - limits.budget) if limits.budget is not None else 0,
             max(0, t - limits.deadline) if limits.deadline is not None else 0) for _, _, c, t in scores]
    fits = [g == (0, 0) for g in gaps]
    repairs = []
    result = dict(objective=limits.objective, fits=fits, adjustments=repairs)
    lines = [line for line in answer.splitlines() if line.startswith("Route ") and " (" in line]
    check(len(lines) == len(scores), f"Expected {len(scores)} options: {answer}")
    for i, ((steps, amount, c, t), line) in enumerate(zip(scores, lines, strict=True), 1):
        label = (f"Route {i} ({steps} trip{'s' if steps != 1 else ''}, "
                 f"{amount} item movement{'s' if amount != 1 else ''}) — ")
        values = [rate.visible(x) for rate, x in ((limits.cost, c), (limits.time, t)) if rate]
        suffix = "." if fits[i - 1] else " (over limit)."
        check(line == label + ", ".join(values) + suffix, f"Incorrect route score: {line}")
    for name, rate, limit, column in (("cost", limits.cost, limits.budget, 2),
                                       ("time", limits.time, limits.deadline, 3)):
        result[name] = None
        if not rate:
            continue
        totals = [s[column] for s in scores]
        result[name] = dict(per_transfer=rate.transfer, per_item=rate.item, limit=limit, totals=totals)
        if limit is not None:
            cap = "Budget" if name == "cost" else "Deadline"
            check(f"{cap} {rate.visible(limit)}." in answer, f"Incorrect {cap}: {answer}")
    if any(fits):
        objective = limits.objective
        if objective.startswith("route_"):
            index = int(objective[6:]) - 1
            check(fits[index], "The requested repair was not feasible")
        else:
            column = (TRANSFERS, ITEMS, "cost", "time").index(objective)
            index = min((i for i, fit in enumerate(fits) if fit), key=lambda i: scores[i][column])
        check(f"I recommend route {index + 1}." in answer, f"Wrong recommendation: {answer}")
        return index, result
    check("No plan fits" in answer and "I recommend" not in answer, f"Expected conflict: {answer}")
    for i, (b, d) in enumerate(gaps):
        if not any(x <= b and y <= d and ((x, y) != (b, d) or j < i) for j, (x, y) in enumerate(gaps)):
            repairs.append(dict(preference=f"route_{i + 1}", budget=b, deadline=d))
            actions = []
            if b:
                show = limits.cost.visible
                actions.append(f"raise the budget by {show(b)} to {show(b + limits.budget)}")
            if d:
                show = limits.time.visible
                actions.append(f"extend the deadline by {show(d)} to {show(d + limits.deadline)}")
            check(f"For route {i + 1}, " + " and ".join(actions) + "." in answer.splitlines(),
                  f"Wrong suggested repair: {answer}")
    return None, result


def replay(moves, before, case, capacity, closed, prices, limits, expected):
    """Check every candidate's stock conservation, direction, load and price."""
    stock = before.copy()
    names = tuple(stock)
    bills = []
    for move in moves:
        a, b, n = move["source"], move["destination"], move["amount"]
        check(a in names and b in names and a != b, "Unknown or repeated endpoint")
        i, j = names.index(a), names.index(b)
        check((i, j) not in closed and type(n) is int and 0 < n <= stock[a] and (not capacity or n <= capacity),
              f"Impossible trip: {move}")
        stock[a] -= n
        stock[b] += n
        bills.append(trip(prices.get((i, j), Price(i, j)), limits.cost, limits.time, n))
    actual = (len(moves), sum(m["amount"] for m in moves), sum(b["cost"] or 0 for b in bills),
              sum(b["time"] or 0 for b in bills))
    check(actual == expected and feasible(tuple(stock.values()), case.rules),
          f"Wrong option itinerary: {actual} instead of {expected}, final {stock}")
    return bills


def verify(answer, goal, fields, before, case, limits, closed, capacity, prices, baseline):
    names = tuple(before)
    routes = [dict(source=names[i], destination=names[j]) for i, j in sorted(closed)]
    overrides = [dict(source=names[i], destination=names[j], cost=p.cost, time=p.time)
                 for (i, j), p in sorted(prices.items())]
    scores = search(case, capacity, frozenset(closed), tuple(prices.values()), limits.cost, limits.time)
    if not baseline:
        fields["route_rates"] = overrides
    labels = []
    for link in overrides:
        values = [rate.visible(link[k]) for k, rate in (("cost", limits.cost), ("time", limits.time))
                  if link[k] is not None]
        labels.append(f"{link['source']} → {link['destination']} " + ", ".join(values))
    check("Per trip — " + " · ".join(labels) + "." in answer, f"Missing directed rates: {answer}")
    check(goal.get("blocked_routes") == (routes or None) and goal.get("capacity") == capacity,
          "Stale or missing restrictions")
    check("estimate" not in goal, "Retained a uniform estimate")
    states, moves = itinerary(answer, case.unit, before, capacity or max(1, sum(before.values())))
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        check("limits" not in goal and "options" not in goal, "Offered an inaccessible route")
    else:
        selected, fields["limits"] = rank(answer, scores, limits)
        if selected is None:
            fields["status"] = "conflict"
        else:
            uneven = not case.rules and sum(before.values()) % len(before)
            fields["status"] = "already" if not scores[selected][0] else "closest" if uneven else "exact"
        if not baseline:
            options = goal["options"]
            check(len(options) == len(scores), "Incorrect number of distinct price alternatives")
            for i, (option, score) in enumerate(zip(options, scores, strict=True), 1):
                check(option["preference"] == f"route_{i}" and (option["steps"], option["amount"]) == score[:2],
                      "Wrong route order or score")
                replay(option["transfers"], before, case, capacity, closed, prices, limits, score)
    check(all(k in goal and goal[k] == v for k, v in fields.items()), f"Wrong audit: {goal}, expected {fields}")
    if selected is None:
        check(not moves and not any(k in goal for k in ("transfers", "amount", "leg_totals", "changes", "preference"))
              and goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
              "Infeasible offer exposed a projection")
        return None
    score = scores[selected]
    bills = replay(moves, before, case, capacity, closed, prices, limits, score)
    check(goal["transfers"] == moves and goal["amount"] == score[1]
          and goal["preference"] == f"route_{selected + 1}", "Visible route and audit differ")
    if not baseline:
        check(goal["leg_totals"] == bills and goal["options"][selected]["transfers"] == moves,
              "Selected trips or item handling charges differ")
    rows(goal["changes"], before, states[-1])
    amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
    return states, moves, routes, overrides


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(before)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    prior_steps = None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for text, change in requests:
        if text == case.question:
            request_turn = len(history) + 1
            limits, capacity, closed, prices = Limits(cost=None, time=None), None, set(), {}
            priority = TRANSFERS
        if isinstance(change, Price):
            key = change.source, change.destination
            if change.cost is None and change.time is None:
                del prices[key]
            else:
                prev = prices.get(key, change)
                prices[key] = Price(*key, change.cost if change.cost is not None else prev.cost,
                                    change.time if change.time is not None else prev.time)
                limits = replace(limits, objective="cost" if change.cost is not None else "time")
                missing = [name for name in ("cost", "time")
                           if getattr(change, name) is not None and not getattr(limits, name)]
                if missing:
                    answer, memory = send(client, path, history, text)
                    no_write(memory)
                    goal = memory.get("goal", {})
                    check("default " + " and ".join(missing) + " rates?" in answer
                          and goal.get("status") == "blocked" and not memory.get("calculation")
                          and not any(k in goal for k in ("changes", "options", "leg_totals", "transfers")),
                          f"Missing defaults invented: {answer}")
                    continue
        elif change == "clear":
            prices.clear()
        elif isinstance(change, Edit):
            if change == Edit():
                closed.clear()
            closed.update(change.close)
            closed.difference_update(change.reopen)
        elif isinstance(change, int):
            capacity = change
        elif change == "remove":
            capacity = None
        elif isinstance(change, Rates):
            name = "cost" if change.unit == "cents" else "time"
            limits = replace(limits, **{name: change}, objective=name)
            priority = change
        elif isinstance(change, Limits):
            priority = limits = change
        elif change is not None:
            priority = change
            limits = replace(limits, objective=change)
        if not prices and (change == "clear" or isinstance(change, Price)):
            capped = limits.budget is not None or limits.deadline is not None
            priority = limits if capped else getattr(limits, limits.objective)
        answer, memory = ask(text)
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if prior_steps is None:
                prior_steps = scenario["steps"]
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Route prices changed a previous step")
        else:
            check("hypothetical" not in memory, "Changing prices triggered a preview")
        fields = dict(kind="distribution", goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn, unit=case.unit, constraints=rules,
                      comparison=text == COMPARE[0], limit=case.limit)
        goal = memory["goal"]
        if prices:
            offer = verify(answer, goal, fields, before, case, limits, closed, capacity, prices, baseline)
        else:
            check("route_rates" not in goal and "leg_totals" not in goal, "Uncleared rate data")
            scores = optima(case, frozenset(closed), capacity)
            unpriced = verify_offer(answer, goal, fields, before, case, priority, scores,
                                    capacity, closed, False)
            offer = (*unpriced, []) if unpriced else None

    if not offer:
        return blocked(client, path, history, PREVIEW)
    states, moves, routes, overrides = offer
    if moves:
        answer, memory = ask(PREVIEW)
        final = states[-1]
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, final)
        steps, old = scenario["steps"], prior_steps or []
        check(steps[:len(old)] == old and len(steps) == len(old) + len(moves), "Wrong preview length")
        for i, (step, move) in enumerate(zip(steps[len(old):], moves, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            check(step.get("capacity") == capacity and step.get("blocked_routes") == (routes or None),
                  "Lost load limit or closure in preview")
            if not baseline:
                check(step.get("route_rates") == (overrides or None), "Lost or stale prices in preview")
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if group in ("invalid", "expired"):
        for text in script[:-1]:
            send(client, path, history, text)
        blocked(client, path, history, script[-1])
        blocked(client, path, history, PREVIEW)
    else:
        case, requests = script
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        for text in case.messages():
            send(client, path, history, text)
        evaluate(client, path, history, case, requests, baseline)
    check(client.profile(client.primary) == profile and not client.profile(client.other)["facts"], "Profile changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay-baseline", type=Path, metavar="REI")
    args = parser.parse_args()
    if args.replay_baseline:
        sys.path.insert(0, str(args.replay_baseline.resolve()))
    from .runtime_digest import runtime_digest

    runtime = runtime_digest()
    if args.replay_baseline:
        check(runtime == RUNTIME, f"Expected source tree from {PREVIOUS}")
    passed, failures, replies, requests = run(SCRIPTS, bool(args.replay_baseline), play=play)
    totals = {group: len(scripts) for group, scripts in SCRIPTS.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=requests)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Previous score changed")
    else:
        check(not failures and not requests and passed == totals, "Route rate checks failed")


if __name__ == "__main__":
    main()
