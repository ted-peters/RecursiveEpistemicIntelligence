# Adaptive REI 1.2.0

- Adaptive chat can use evidence in the question to reason about time, records, changing rosters, and groups identified by their activity. For supported questions, the audit shows how the answer follows from the text. A compatible range of answers can yield UNKNOWN.
- The [browser demo](https://huggingface.co/spaces/tedpeters/RecursiveEpistemicIntelligence) now includes a subgroup calculator alongside the evidence graph. It uses the same Python reader as the local app after Pyodide loads. It includes no model weights or chat server.
- On Mac, the [update launcher](scripts/Update-REI.command) checks the official Git origin, local changes and commit history before moving to main. The previous development branch stays available. Restart any running REI session after updating.
- The GitHub workflow tests the demo and builds its public files from the source on main. The [local chat guide](STANDALONE_AI.md) explains how to opt into checking for updates on launch.

# Adaptive REI 1.1.0

This update integrates the standalone local AI application, Adaptive routing, research scripts, regression tests, and recorded evaluations through the action-citation trial. The graph package retains its existing install name. Research readers can be run separately from the chat application. See the [local application guide](STANDALONE_AI.md) and the [latest trial results](research/adaptive_rei/results/action_citation_trial.md).

# REI-1.0.0 Release Notes

## Integrated research platform

- New `rei0.platform`: SQLite immutable artifact index, one-transaction import, canonical SHA-256 artifact and summary IDs, append-only hash-linked ledger, replay validation, optional independent head anchoring.
- New `rei0.platform_cli`: `platform-init`, `platform-demo`, `platform-import`, `platform-run`, `platform-list`, `platform-report`, `platform-verify`, `platform-serve`.
- New `rei0.platform_web`: loopback-only, read-only local dashboard and summary JSON API, HTML escaping, strict browser headers, no raw artifact endpoint.
- Experiment imports require independently supplied held-out keys and reviewer declarations; metrics are recomputed through inherited `verify_experiment` before acceptance. Keys and adjudication manifest are not saved in the workspace.
- The `platform-run` workflow executes frozen v0.9 protocols then imports their independently graded reports; live network calls require explicit operator opt-in and credentials.
- All v0.9 public Python APIs, CLI commands, databases and existing schema formats are preserved.

## Testing

See `RELEASE_TEST_REPORT.json` for the final release verification results. No actual live-model provider calls were performed. Synthetic results are NOT evidence of improved model accuracy or intelligence.

## Remaining research work

Independent source curation and reviewer identity verification; properly matched actual-computation randomized experiments; external replication; third-party timestamping, provider attestation, and production-grade local/remote access controls.
