"""Score complementary questions on identical passages with frozen labels."""
import json
from unittest.mock import patch
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict
from source_dependency import decide


def scores(rows):
    scores_by_reader = {}
    for reader in ("direct", "ordinary", "reviewed"):
        pairs = {}
        for row in rows:
            answer = row[reader]["answer"] if reader == "reviewed" else row[reader]
            pairs.setdefault(row["container"], []).append(answer == row["expected"])
        if any(len(pair) != 2 for pair in pairs.values()):
            raise ValueError("Each container requires two questions")
        scores_by_reader[reader] = dict(answers=sum(sum(pair) for pair in pairs.values()),
                                        pairs=sum(all(pair) for pair in pairs.values()))
    return scores_by_reader


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    opposite = {"yes": "no", "no": "yes", "uncertain": "uncertain"}
    rows = []
    cases = json.loads((ROOT / "contents_pairs.json").read_text())
    for suite, container, time, passage, empty in cases:
        questions = [(f"Was the {container} empty {time}?", empty),
                     (f"Did the {container} contain anything {time}?", opposite[empty])]
        for question, expected in questions:
            text = question + " " + passage
            direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            reviewed = decide(URL, model, text, review_discarded=True)
            with patch("source_dependency.predict", return_value=(reviewed["graph"], 0)):
                ordinary = decide(URL, model, text)
            rows.append(dict(suite=suite, container=container, question=question, expected=expected,
                             direct=direct["answer"], ordinary=ordinary["answer"], reviewed=reviewed))
    result = dict(model=model, digest=MODELS[model], rows=rows,
                  fresh=scores([row for row in rows if row["suite"] == "fresh"]), overall=scores(rows))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
