"""Replay the delivery-planning scenarios through both Independent-only APIs.

Run python -m research.standalone_eval.independent_planning_trial. Reuse
the original conversations and scoring checks unchanged, including profile
isolation, corrections, inventory conservation and route admissibility.
"""
from collections import Counter
from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from .long_term_memory_trial import CHAT, COMPAT, Trial, check


SUITES = ("distribution", "preferences", "limits", "rates", "capacity", "routes",
          "route_rates", "storage", "reserves", "route_capacities", "checkpoint",
          "actual", "destination")


class IndependentClient(Trial):
    def __init__(self, base, counts):
        super().__init__()
        self.base = base
        self.counts = counts

    def post(self, path, key, body, expected=200):
        if path not in (CHAT, COMPAT):
            return super().post(path, key, body, expected)
        data = super().post(path, key, dict(body, mode="independent"), expected)
        audit = data["audit" if path == CHAT else "rei_audit"]
        check(audit["mode"] == "independent" and audit["independent"]["model_access"] == "disabled"
              and audit["model_calls"] == audit["model_reported_tokens"] == 0
              and audit["provenance"]["kind"] == "local", "Unexpected execution path")
        status = audit["independent"]["status"]
        check(status in ("answered", "needs_input"), "Planning task went unrecognized")
        self.counts[path][status] += 1
        return data


def main():
    counts = {CHAT: Counter(), COMPAT: Counter()}
    passed = Counter()
    factory = Mock(side_effect=AssertionError("Provider construction attempted"))
    with TemporaryDirectory() as root, patch.object(
            LocalOllamaModel, "_transport", side_effect=AssertionError("Model request attempted")) as transport:
        with make_server(StandaloneREI(factory), port=0, independent_only=True,
                         memory_db=Path(root) / "trial.sqlite3") as server:
            base = f"http://127.0.0.1:{server.server_port}"
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for name in SUITES:
                    suite = import_module(f".memory_{name}_trial", __package__)
                    for group, scripts in suite.SCRIPTS.items():
                        for number, case in enumerate(scripts, 1):
                            for path in (CHAT, COMPAT):
                                try:
                                    suite.play(IndependentClient(base, counts), path, group, case, False)
                                except Exception as exc:
                                    raise AssertionError(f"{name} {group} #{number} {path}") from exc
                            passed[name] += 1
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    check(counts[CHAT] == counts[COMPAT] and all(passed[name] for name in SUITES), "Incomplete replay")
    print(json.dumps(dict(scenarios=sum(passed.values()), passed_on_both=passed, replies=counts,
                          provider_constructions=factory.call_count, model_requests=transport.call_count),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
