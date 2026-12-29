"""Check multi-container planning through both local Adaptive APIs.

Run python -m research.standalone_eval.memory_distribution_trial. With
--replay-baseline /path/to/previous/REI the same prompts and visible
transfers are scored without requiring any of the new plan metadata.
Each conversation runs with isolated profiles and model transport blocked.
"""
import argparse
from dataclasses import dataclass
from functools import cache
import json
from pathlib import Path
import re
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import B, BOXES, GREEN, R, THREE, run
from .memory_clarification_trial import send
from .memory_constraints_trial import HIGH, IS, LOW
from .memory_goals_trial import PAIR, PREVIEW, UNDO, control
from .memory_hypothetical_trial import READ_RED, RECORDED, amounts, evidence, no_write
from .natural_language_trial import BLUE, COLOR, RED


PREVIOUS = "0bc5cedc76871f22d4970b2abd030dd0a8c7aa08"
RUNTIME = "8afd9e78daf4ca40dd87fadc4c06292c352798028f82d8b6d6407d3b508db4bb"
BASELINE = dict(equal=0, uneven=0, routing=0, constraints=0, limits=0, scenarios=0, saved=0, blocked=7, controls=7)
SPLIT = "How can I split the bolts evenly across the red, blue and green boxes?"
BALANCE = "How can I balance all three boxes?"
MOVE = "How many bolts should I move "
EQUAL = MOVE + "to make the red, blue and green boxes equal?"
FOUR = MOVE + "to make the red, blue, green and gold boxes equal?"
FIVE = MOVE + "to make the red, blue, green, gold and black boxes equal?"
NAMED = MOVE + "to make the red box, the blue box and the green box equal?"
ASK = MOVE + "so "
AMONG = MOVE + "among red, blue and green so "
TARGET = ASK + "red has at least 6, blue has at most 6 and green has at least 6?"
RULES = ((0, LOW, 6), (1, HIGH, 6), (2, LOW, 6))
TRADEOFF = ASK + "red has at least 1, blue has at least 2, green has at most 0 and gold has at least 4"
BOUNDS = ((0, LOW, 1), (1, LOW, 2), (2, HIGH, 0), (3, LOW, 4))
DECOYS = (("bolts in the pink box", "3917"), (COLOR, "orchid"))
SAVED = ((RED, "4"), (BLUE, "9"), (GREEN, "5"))
PLACES = (*BOXES, "gold box", "black box")
START = (4, 9, 5)


@dataclass(frozen=True)
class Case:
    question: str
    counts: tuple[int, ...] = START
    rules: tuple[tuple[int, str, int], ...] = ()
    limit: int | None = None
    setup: tuple[str, ...] | None = None
    saved: tuple[tuple[str, str], ...] = ()
    turns: tuple[int | None, ...] = ()
    projected: tuple[int, ...] = ()
    unit: str = "bolts"
    places: tuple[str, ...] = ()
    conflict: tuple[int, ...] = ()

    def inventory(self):
        names = self.places or PLACES[:len(self.counts)]
        return dict(zip(names, self.counts, strict=True))

    def messages(self):
        if self.setup is not None:
            return self.setup
        return (" ".join(f"The {p} has {v} {self.unit[:-1] if v == 1 else self.unit}."
                         for p, v in self.inventory().items()),)


SCRIPTS = {
    "equal": (
        Case(SPLIT), Case(EQUAL), Case(BALANCE), Case(NAMED),
        Case(EQUAL, (0, 0, 0)), Case(BALANCE, (2, 2, 2)),
        Case("How many clips should I move to make bin A, bin B and bin C equal?",
             (3, 0, 0), unit="clips", places=("bin a", "bin b", "bin c")),
        Case(EQUAL, setup=(THREE + " The gold box has 72 bolts. The red box has 7 nuts.",)),
    ),
    "uneven": (
        Case(SPLIT, (4, 9, 4)), Case(EQUAL, (0, 2, 2)), Case(BALANCE, (2, 3, 2)),
        Case(FOUR, (1, 1, 8, 1)), Case(FIVE, (0, 1, 6, 1, 0)),
    ),
    "routing": (
        # Pairing senders with recipients in input order would take three moves instead of two.
        Case(FOUR, (5, 6, 2, 3)), Case(FIVE, (8, 7, 1, 0, 4)),
        Case(FOUR, (0, 0, 0, 8)), Case(FIVE, (0, 0, 10, 0, 0)),
        Case(FIVE, (0, 0, 1, 5, 4)),
        # Moving from one sufficient donor beats exhausting the smaller donor first.
        Case(AMONG + "red has at least 4?", (0, 1, 5), ((0, LOW, 4),)),
        # A two-transfer solution moves five items. Moving only four would take three transfers.
        Case(TRADEOFF + "?", (0, 5, 2, 1), BOUNDS),
    ),
    "constraints": (
        Case(TARGET, rules=RULES),
        Case(AMONG + "red has at least 6?", rules=((0, LOW, 6),)),
        Case(ASK + "red has exactly 2 and blue has 11 and green has 5?",
             rules=((0, IS, 2), (1, IS, 11), (2, IS, 5))),
        Case(ASK + "red has between 5 and 7, blue has at most 5 and green has at least 6?",
             rules=((0, LOW, 5), (0, HIGH, 7), (1, HIGH, 5), (2, LOW, 6))),
        Case(ASK + "red has at least 7 and blue has at least 5 and green has at least 1?",
             rules=((0, LOW, 7), (1, LOW, 5), (2, LOW, 1))),
        Case(ASK + "red has at least 4, blue has at most 9 and green has exactly 5?",
             rules=((0, LOW, 4), (1, HIGH, 9), (2, IS, 5))),
        Case(ASK + "red has exactly 2, blue has exactly 3, green has at most 2 and gold has at least 4?",
             (1, 1, 4, 5), ((0, IS, 2), (1, IS, 3), (2, HIGH, 2), (3, LOW, 4))),
        Case(ASK + "red has at least 2, blue has exactly 1, green has at most 2, gold has at least 1, "
             "black has at least 1 and red has at most 3?", (0, 0, 4, 0, 4),
             ((0, LOW, 2), (1, IS, 1), (2, HIGH, 2), (3, LOW, 1), (4, LOW, 1), (0, HIGH, 3))),
    ),
    "limits": (
        Case(EQUAL[:-1] + " if I can move at most 3 bolts?", limit=3),
        Case(TARGET[:-1] + " if I can move at most 4 bolts?", rules=RULES, limit=4),
        Case(AMONG + "red has at least 4 if I can move at most 0 bolts?", rules=((0, LOW, 4),), limit=0),
        Case(TRADEOFF + " if I can move at most 4 bolts?", (0, 5, 2, 1), BOUNDS, limit=4),
    ),
    "scenarios": (
        Case(TARGET, rules=RULES, setup=(THREE, SPLIT, PREVIEW), projected=(6, 6, 6)),
        Case(ASK + "red has exactly 8, blue has exactly 5 and green has exactly 5?",
             rules=((0, IS, 8), (1, IS, 5), (2, IS, 5)), setup=(THREE, SPLIT, PREVIEW), projected=(6, 6, 6)),
        Case(EQUAL, setup=(THREE, SPLIT, PREVIEW, "Then move one back."), projected=(6, 7, 5)),
        Case(SPLIT, setup=(THREE, EQUAL, PREVIEW, "Then add 3 bolts to green."), projected=(6, 6, 9)),
    ),
    "saved": (
        Case(NAMED, setup=(), turns=(None, None, None), saved=(*DECOYS, *SAVED)),
        Case(NAMED, setup=(PAIR,), turns=(1, 1, None), saved=(*DECOYS, (GREEN, "5"))),
        Case(NAMED, setup=("The red box now has 4 bolts.",), turns=(1, None, None),
             saved=(*DECOYS, (RED, "21"), (BLUE, "9"), (GREEN, "5"))),
        Case(BALANCE, saved=DECOYS),
    ),
    "blocked": (
        Case(NAMED, setup=(PAIR,)),
        Case(EQUAL, setup=(THREE, "The blue box has 12 bolts.")),
        Case(TARGET, setup=(THREE, "Forget the green box.")),
        Case(NAMED, setup=(PAIR, "The green box has some bolts.")),
        Case(BALANCE, setup=(PAIR,), saved=(*DECOYS, (GREEN, "3916"))),
        Case(ASK + "red has at least 6 bolts, blue has at most 6 nuts and green has at least 6 bolts?"),
        Case(ASK + "red has at least 7, blue has at least 6 and green has at least 6?", conflict=(19, 18)),
        Case(ASK + "red has at most 5, blue has at most 5 and green has at most 5?", conflict=(15, 18)),
        Case(ASK + "red has at least 8, red has at most 5, blue has at most 6 and green has at least 6?",
             conflict=(8, 5)),
        Case(TARGET[:-1] + " if I can move at most 2 bolts?", conflict=(3, 2)),
        Case(MOVE + "to make the red, blue and blue boxes equal?"),
    ),
    "controls": ("real correction", "actual addition", "ordinary projection", "assistant plan", "reset",
                 "pair goal", "pair conflict"),
}


def splits(total, size):
    if size == 1:
        yield (total,)
    else:
        for first in range(total + 1):
            for rest in splits(total - first, size - 1):
                yield (first, *rest)


@cache
def moves(delta):
    """Settle the first deficit by trying every donor and every positive payment.

    Sending directly suffices. A relay can always be shortened by sending the
    overlapping quantity directly to its final destination.
    """
    if not any(delta):
        return 0
    destination = next(i for i, value in enumerate(delta) if value > 0)
    best = len(delta)
    for source, value in enumerate(delta):
        for payment in range(1, min(-value, delta[destination]) + 1):
            remaining = list(delta)
            remaining[source] += payment
            remaining[destination] -= payment
            best = min(best, 1 + moves(tuple(remaining)))
    return best


def best(case, before):
    """Enumerate final inventories, then minimize transfers and total items moved."""
    results = []
    for after in splits(sum(before.values()), len(before)):
        if not case.rules and max(after) - min(after) > 1:
            continue
        if any({LOW: after[i] < v, HIGH: after[i] > v, IS: after[i] != v}[relation]
               for i, relation, v in case.rules):
            continue
        delta = tuple(b - a for a, b in zip(before.values(), after, strict=True))
        amount = sum(d for d in delta if d > 0)
        if case.limit is None or amount <= case.limit:
            results.append((moves(delta), amount))
    return min(results)


def rows(changes, start, end):
    check(len(changes) == len(start) and
          {r["place"]: (r["before"], r["after"]) for r in changes} ==
          {place: (start[place], end[place]) for place in start}, f"Wrong trajectory: {changes}")


def read_moves(answer, unit, before):
    """Read the proposed transfers from the visible answer independently of the audit."""
    pattern = r"\bmove (\d+) ([a-z]+) from the ([a-z ]+?) to the ([a-z ]+)\."
    states, transfers = [before], []
    for n, noun, src, dst in re.findall(pattern, answer.casefold()):
        count = int(n)
        check(noun == (unit[:-1] if count == 1 else unit), f"Wrong item: {answer}")
        check(src in before and dst in before and src != dst and 0 < count <= states[-1][src],
              f"Impossible transfer: {answer}")
        step = states[-1].copy()
        step[src] -= count
        step[dst] += count
        states.append(step)
        transfers.append(dict(source=src, destination=dst, amount=count))
    return states, transfers


def plan(client, path, history, case, baseline):
    records = case.inventory()
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {p}", str(v), t) for (p, v), t in zip(records.items(), turns, strict=True))
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    prior_turn = len(history) - 1 if case.projected else None
    rules = [dict(place=tuple(records)[i], relation=r, value=v) for i, r, v in case.rules]

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved value exposed")
        return answer, memory

    answer, memory = ask(case.question)
    states, transfers = read_moves(answer, case.unit, before)
    final = states[-1]
    amount = sum(move["amount"] for move in transfers)
    check((len(transfers), amount) == best(case, before), f"Not an optimal plan: {answer}")
    check(all({LOW: final[r["place"]] >= r["value"], HIGH: final[r["place"]] <= r["value"],
               IS: final[r["place"]] == r["value"]}[r["relation"]] for r in rules),
          f"Unmet requirement: {answer}")
    gap = max(final.values()) - min(final.values())
    check(rules or gap <= 1, f"Unbalanced: {answer}")
    if not rules and gap:
        check("closest" in answer.casefold() and str(sum(before.values())) in answer,
              f"Missing non-divisible total: {answer}")
    amounts(answer, case.unit, final, final.values(), projected=True)
    if not amount:
        check("no move" in answer.casefold() or "no transfer" in answer.casefold(), "Missing no-op explanation")
    prior = memory.get("hypothetical")
    if case.projected:
        check(prior, "Active scenario lost during planning")
        rows(prior["changes"], records, before)
        check(prior["scenario_turn"] == prior_turn, "Planning advanced the scenario")
    else:
        check(not prior, "Unrequested preview")
    if not baseline:
        status = "already" if not amount else "closest" if not rules and gap else "exact"
        goal = memory["goal"]
        expected = dict(kind="distribution", mode="constraints" if rules else "equal", status=status,
                        goal_turn=len(history) - 1, scenario_turn=prior_turn, unit=case.unit,
                        limit=case.limit, amount=amount, transfers=transfers, constraints=rules)
        check(all(k in goal and goal[k] == v for k, v in expected.items()), f"Wrong plan metadata: {goal}")
        rows(goal["changes"], before, final)
    if amount:
        answer, preview = ask(PREVIEW)
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = preview["hypothetical"]
        rows(scenario["changes"], records, final)
        steps = scenario["steps"]
        old = prior["steps"] if prior else []
        check(len(steps) == len(old) + len(transfers) and steps[:len(old)] == old, "Damaged preview history")
        for i, move in enumerate(transfers):
            step = steps[len(old) + i]
            rows(step["changes"], states[i], states[i + 1])
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["amount"] == move["amount"] and
                  (baseline or step["destination"] == move["destination"]), "Plan and preview disagree")
        if len(steps) > 1:
            answer, comparison = ask("What changed since step 1?")
            check(comparison["hypothetical"]["compare_step"] == 1 and
                  comparison["hypothetical"]["steps"] == steps, "Comparison changed the plan")
            for row in steps[0]["changes"]:
                place, first = row["place"], row["after"]
                last = final[place]
                change = f"still have {last}" if first == last else f"({first} to {last})"
                check(place in answer and change in answer, f"Wrong comparison for {place}: {answer}")
            answer, undone = ask(UNDO)
            amounts(answer, case.unit, states[-2], states[-2].values(), projected=True)
            check(undone["hypothetical"]["steps"] == steps[:-1], "Undo should remove exactly one transfer")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to records")


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if group == "controls":
        if case in ("pair goal", "pair conflict"):
            send(client, path, history, THREE)
            conflict = case == "pair conflict"
            question = "red has at least 8 and blue has at least 6?" if conflict else "red has at least 7?"
            # Name both boxes so the pair remains explicit with an unrelated third box.
            _, memory = send(client, path, history, MOVE + "between red and blue so " + question)
            evidence(memory, (R, B))
            check(memory["goal"]["kind"] == "constraints" and
                  memory["goal"]["status"] == ("conflict" if conflict else "exact"), "Pair behavior changed")
        else:
            control(client, path, case)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        for text in case.messages():
            send(client, path, history, text)
        if group == "blocked":
            answer, memory = send(client, path, history, case.question)
            no_write(memory)
            goal = memory.get("goal", {})
            check(answer and not memory.get("calculation") and not memory.get("hypothetical") and
                  not goal.get("changes") and not goal.get("transfers"), "Unexpected partial plan")
            check(not any(v in answer + json.dumps(memory) for _, v in case.saved), "Saved value exposed")
            check(all(re.search(rf"\b{n}\b", answer) for n in case.conflict), "Missing reason for conflict")
            if not baseline:
                check(goal.get("status") == "blocked", "Did not reject this request")
            _, actual = send(client, path, history, READ_RED)
            evidence(actual, (R,))
        else:
            plan(client, path, history, case, baseline)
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
        check(not failures and not requests and passed == totals, "Distribution checks failed")


if __name__ == "__main__":
    main()
