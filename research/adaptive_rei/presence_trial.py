"""Compare presence and absence questions with identical evidence and model settings."""
import json
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict
from source_dependency import PRESENCE_QUESTION, decide


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        assert any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"])
    rows = []
    opposite = {"yes": "no", "no": "yes", "uncertain": "uncertain"}
    for i, case in enumerate(json.loads((ROOT / "presence_cases.json").read_text()), 1):
        for variant in ("present", "negative"):
            text = case[variant] + " " + case["passage"]
            direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            before = decide(URL, model, text, normalize_presence=False)
            after = decide(URL, model, text, normalize_presence=True) if variant == "negative" else before
            expected = case["expected"] if variant == "present" else opposite[case["expected"]]
            rows.append(dict(pair=i, variant=variant, expected=expected, direct=direct["answer"],
                             previous=before, current=after))
    old_rows = json.loads((ROOT / "results/reporter_origin_trial.json").read_text())["rows"]
    dependency = json.loads((ROOT / "results/dependency_trial.json").read_text())["rows"]
    broader = json.loads((ROOT / "source_dispute_holdout.json").read_text())
    replay = json.loads((ROOT / "results/dependency_replay.json").read_text())["rows"]
    texts = [(r["suite"], r["pair"], r["expected"], r["text"]) for r in dependency]
    for r in replay:
        case = broader[r["pair"] - 1]
        branch = case[r["variant"]]
        texts.append(("broader", r["pair"], branch["label"],
                      " ".join((case["q"], case["shared"], branch["text"]))))
    texts.extend((r["suite"], r["pair"], r["expected"], r["text"]) for r in old_rows
                 if r["suite"] == "confirmation")
    archive = []
    for row, (suite, pair, expected, text) in zip(old_rows, texts, strict=True):
        assert (suite, pair, expected) == (row["suite"], row["pair"], row["expected"])
        matched = bool(PRESENCE_QUESTION.fullmatch(text.partition("?")[0].strip()))
        answer = decide(URL, model, text, normalize_presence=True)["answer"] if matched else row["current"]
        archive.append(dict(suite=suite, pair=row["pair"], expected=row["expected"],
                            previous=row["current"], current=answer, rerun=matched))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows, archive=archive), indent=2))


if __name__ == "__main__":
    main()
