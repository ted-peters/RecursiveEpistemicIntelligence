"""Learn when to abstain on a two-candidate clock reading from graded examples."""
import argparse
import json
import re
from pathlib import Path

from independent_notes_trial import MODEL, ROOT, URL, read_event_time

ARCHIVE = ROOT / "results/action_citation_trial.json"
SUITES = ("action_order_fresh", "action_order_confirmation", "action_citation_controls")


def words(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def eligible(result):
    candidates = result.get("candidates") or {}
    return (not result.get("error") and len(set(candidates.values())) == 2
            and result["finding"]["time"] in candidates.values())


def fit():
    archive = json.loads(ARCHIVE.read_text())
    examples = {}
    for suite in SUITES:
        for line in (ROOT / (suite + ".tsv")).read_text().splitlines():
            group, _, _, expected, condition, passage = line.split("|")
            examples[group, condition] = expected, words(passage)
    rows = []
    for row in archive["rows"]:
        expected, tokens = examples[row["group"], row["condition"]]
        if expected != row["expected"]:
            raise ValueError("Archive and key disagree")
        result = row["after"]
        if eligible(result):
            rows.append((row["group"], tokens, expected == "unknown",
                         result["finding"]["time"] == expected))
    # Select cues recurring across distinct scenarios. Protect every previously
    # correct exact minute. Resolve equal gains by fewer affected cases, then spelling.
    cues = []
    while rows:
        proposals = []
        for word in set.union(*(row[1] for row in rows)):
            matches = [row for row in rows if word in row[1]]
            gains = {group for group, _, unknown, _ in matches if unknown}
            if len(gains) >= 2 and not any(correct for _, _, _, correct in matches):
                proposals.append((-len(gains), len(matches), word))
        if not proposals:
            break
        cue = min(proposals)[2]
        cues.append(cue)
        rows = [row for row in rows if cue not in row[1]]
    return dict(version=1, model=archive["model"], digest=archive["digest"], cues=cues)


def apply(policy, passage, result):
    if result.get("error"):
        return dict(time=None, error=result["error"])
    matched = sorted(words(passage).intersection(policy["cues"])) if eligible(result) else []
    return dict(time="unknown" if matched else result["finding"]["time"], matched=matched)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("fit")
    train.add_argument("policy", type=Path)
    ask = commands.add_parser("ask")
    ask.add_argument("policy", type=Path)
    for arg in ("event", "cutoff", "passage"):
        ask.add_argument(arg)
    args = parser.parse_args()
    if args.command == "fit":
        args.policy.write_text(json.dumps(fit(), indent=2) + "\n")
    else:
        from urllib.request import urlopen
        policy = json.loads(args.policy.read_text())
        with urlopen(URL + "/api/tags", timeout=30) as response:
            models = json.load(response)["models"]
        if policy["model"] != MODEL or not any(
                m["name"] == MODEL and m["digest"] == policy["digest"] for m in models):
            raise ValueError("Policy requires its original Qwen model build")
        baseline = read_event_time(URL, MODEL, args.event, args.cutoff, args.passage, cite_actions=True)
        print(json.dumps(apply(policy, args.passage, baseline)))


if __name__ == "__main__":
    main()
