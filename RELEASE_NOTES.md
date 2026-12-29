# Adaptive REI 1.3.0

Independent mode runs supported tasks locally without a language model. On a Mac, open `Independent-REI.command`. For Docker, run `docker compose -f compose.independent.yaml up --build`. Both use [port 7863](http://127.0.0.1:7863/). The existing Adaptive launchers and Compose stack remain on port 7861.

## What changed

- **Conversation and planning.** Track facts, corrections, ambiguity and follow-up questions. Plan transfers under budgets, deadlines, capacity and reserve constraints. Replan after an actual delivery.
- **Memory controls.** Save selected facts or wording in the Mac previews and manage them separately from the current conversation. The standard launcher and Docker leave persistent memory disabled.
- **Learning.** Teach supported wording, run practice questions and ask for explanations. The optional arithmetic network can train, compare predictions, clarify number order and generate lessons from labelled mistakes. It never trains on chats or replaces the default network.
- **Browser demo.** Try a calculation that needs a choice of order alongside the subgroup and evidence examples. The demo has no access to the local chat database.
- **API.** Both HTTP chat interfaces support Independent mode. The dedicated server rejects modes that need a language model. Check `/health` for the installed version and model access.

## Evidence and limits

The two-API planning replay covers 1,074 scripted scenarios. On a separate test of 96 arithmetic requests the checked candidate scored 78 correct first responses, up from 77. It answered 30 of 48 solvable questions, skipped 18 and correctly withheld arithmetic on the other 48. All 18 targeted practice misses were recovered. The one additional success on fresh requests gives limited evidence of generalization. See [the full report](REI-Uncertainty-Learning.md).

See [setup and upgrade instructions](STANDALONE_AI.md). Back up local data before moving a preview. Keep the same browser profile and preview folder for saved facts. The public release excludes personal memory, credentials and unpublished research archives.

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
