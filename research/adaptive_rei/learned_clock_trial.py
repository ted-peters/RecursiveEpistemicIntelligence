"""Replay the frozen trial, or regenerate its two Qwen reader traces with --live."""
import argparse
import json
from urllib.request import urlopen

from independent_notes_trial import MODEL, MODELS, ROOT, URL, read_event_time
from learned_clock import apply

KEYS = {"loom": ("09:57", "10:04"), "raft": ("11:06", "10:57"),
        "kiln": ("14:56", "15:02"), "badge": ("09:03", "08:59")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "results"
    policy = json.loads((folder / "learned_clock_policy.json").read_text())
    cases = {}
    for line in (ROOT / "learned_clock_holdout.tsv").read_text().splitlines():
        group, event, cutoff, base, *tails = line.split("|")
        for i, (tail, key) in enumerate(zip(tails, (*KEYS[group], "unknown"), strict=True)):
            cases[group, i] = (event, cutoff, base + " " + tail, key)
    if args.live:
        with urlopen(URL + "/api/tags", timeout=30) as response:
            if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
                raise ValueError("Unexpected model build")
        for (group, i), (event, cutoff, passage, _) in cases.items():
            readers = [read_event_time(URL, MODEL, event, cutoff, passage, **option)
                       for option in ({"action_order": True}, {"cite_actions": True})]
            print(json.dumps(dict(group=group, index=i, readers=readers)), flush=True)
        return
    scores = {mode: [0, 0] for mode in ("action_order", "citations", "learned")}
    for line in (folder / "learned_clock_holdout.jsonl").read_text().splitlines():
        row = json.loads(line)
        _, _, passage, key = cases.pop((row["group"], row["index"]))
        action, citations = row["readers"]
        guesses = [None if r.get("error") else r["finding"]["time"] for r in (action, citations)]
        guesses.append(apply(policy, passage, citations)["time"])
        for totals, guess in zip(scores.values(), guesses):
            totals[int(key == "unknown")] += guess == key
    if cases:
        raise ValueError("Incomplete replay")
    base, learned = scores["citations"], scores["learned"]
    passed = all(a >= b for a, b in zip(learned, base)) and sum(learned) > sum(base)
    print(json.dumps(dict(columns=["known", "unknown"], scores=scores, accepted=passed), indent=2))


if __name__ == "__main__":
    main()
