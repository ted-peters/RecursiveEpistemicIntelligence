"""Evaluate the copy rule and its fallback on saved matched inputs."""
import json
from pathlib import Path
from source_parent import explicit_parent

ROOT = Path(__file__).resolve().parent


def main():
    report = {}
    for name in ("corrected", "confirmation", "may_court"):
        data = json.loads((ROOT / f"results/source_parent_{name}.json").read_text())
        rows = data["rows"] if isinstance(data, dict) else data
        results = []
        for row in rows:
            link = explicit_parent(row["statements"], row["target"])
            result = link if link is not None else row["typed"]["parent"]
            results.append(dict(expected=row["expected"], parent=result, used_rule=link is not None))
        report[name] = results
    checks = json.loads((ROOT / "source_copy_controls.json").read_text())
    report["rule_controls"] = [dict(expected=expected, parent=explicit_parent([a, b], target))
                               for a, b, target, expected in checks]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
