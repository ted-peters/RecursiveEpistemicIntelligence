"""Stage an allowlisted browser demo from the current checkout."""
from pathlib import Path
import argparse
import shutil


SPACE = Path(__file__).resolve().parent
ASSETS = ("README.md", "LICENSE", "index.html", "driver.py", "activity.js",
          "arithmetic_demo.py", "arithmetic.js")
GRAPH = ("__init__", "graph", "models", "demo")
READER = ("arithmetic", "activity_subgroups", "compound_roles", "event_groups", "event_references",
          "group_knowledge", "linked_knowledge", "local_ai_router", "membership",
          "quantities", "unequal_groups")


def build(destination):
    """Never upload a working tree, Python caches, evaluation data or credentials."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError("Choose an empty directory for the public demo")
    (destination / "rei0").mkdir()
    for path in ASSETS:
        shutil.copyfile(SPACE / path, destination / path)
    for root, modules in ((SPACE, GRAPH), (SPACE.parent, READER)):
        for name in modules:
            path = Path("rei0") / (name + ".py")
            shutil.copyfile(root / path, destination / path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
