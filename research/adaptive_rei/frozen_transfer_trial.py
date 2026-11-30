"""Run the frozen transfer comparison locally and resume completed passages."""
import json
from unittest.mock import patch
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS, predict
from shared_contents import read_contents
from source_dependency import decide

MODEL = "qwen3:4b-instruct"
FOLDER = ROOT / "transfer60"
LABEL = {"type": "string", "enum": ["yes", "no", "uncertain"]}
DIRECT = ("Read the evidence, account for later corrections and dependent reports, and answer each question. "
          "Use uncertain if the passage does not establish the answer.")
REVIEW = ("Recheck your first answer(s) against the passage. Check the item, time, question wording, "
          "and whether reports repeat a mistaken source. Return your final answer(s).")


def direct_read(qs, passage, cap):
    keys = [f"answer{i}" for i in range(1, len(qs) + 1)]
    schema = dict(type="object", properties=dict.fromkeys(keys, LABEL), required=keys, additionalProperties=False)
    text = "\n".join(qs) + "\n" + passage
    first, cost = predict(URL, MODEL, DIRECT, text, max_tokens=cap, output_format=schema)
    final, extra = predict(URL, MODEL, REVIEW, text + "\nFirst answer(s): " + json.dumps(first),
                           max_tokens=128, output_format=schema)
    return ([first.get(k) for k in keys], cost, 1), ([final.get(k) for k in keys], cost+extra, 2)


def rei_read(domain, target, when, qs, passage):
    calls = []
    def capture(*args, **kwargs):
        result = predict(*args, **kwargs)
        calls.append(result)
        return result
    if domain == "contents":
        reader, module, args, option = read_contents, "shared_contents", (target, when, passage), "verify"
        keys = ["empty", "contains_anything"]
    else:
        reader, module, args, option = decide, "source_dependency", (qs[0] + " " + passage,), "review_discarded"
        keys = ["answer"]
    with patch(module + ".predict", side_effect=capture):
        final = reader(URL, MODEL, *args, **{option: True})
    with patch(module + ".predict", return_value=calls[0]):
        first = reader(URL, MODEL, *args)
    return ([first[k] for k in keys], first["tokens"], 1), ([final[k] for k in keys], final["tokens"], len(calls))


def questions(domain, target, when):
    if domain == "contents":
        return [f"Was the {target} empty {when}?", f"Did the {target} contain anything {when}?"]
    if domain == "timing":
        return [f"Is it true that {target} before {when}?",
                f"Is it true that {target} at or after {when}?"]
    return [f"Did {target} receive {when} that day?", f"Did the day end without {target} ever receiving {when} that day?"]


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    cases = [s.split("|") for s in (FOLDER / "cases.tsv").read_text().splitlines()]
    for domain in ("contents", "timing", "receipt"):
        selected = [c for c in cases if c[0] == domain]
        assert len(selected) == 20
        dest = FOLDER / f"{domain}.jsonl"
        done = [json.loads(s) for s in dest.read_text().splitlines()] if dest.exists() else []
        for n, (_, target, when, label, passage) in enumerate(selected, 1):
            qs = questions(domain, target, when)
            if n <= len(done):
                assert done[n-1]["questions"] == qs
                continue
            modes = {k: dict(answers=[], tokens=0, calls=0) for k in ("direct", "direct_checked", "rei", "rei_checked")}
            batches = [qs] if domain == "contents" else [[q] for q in qs]
            for batch in batches:
                direct = direct_read(batch, passage, 256 if domain == "contents" else 768)
                rei = rei_read(domain, target, when, batch, passage)
                for mode, (answers, cost, calls) in zip(modes.values(), (*direct, *rei), strict=True):
                    mode["answers"].extend(answers)
                    mode["tokens"] += cost
                    mode["calls"] += calls
            other = {"yes": "no", "no": "yes", "uncertain": "uncertain"}[label]
            row = dict(id=n, questions=qs, expected=[label, other], modes=modes)
            with dest.open("a") as f:
                f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
