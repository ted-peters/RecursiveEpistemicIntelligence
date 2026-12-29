# REI 1.3.0 on your computer

## Start without a language model

Download and extract [the project](https://github.com/ted-peters/RecursiveEpistemicIntelligence/archive/refs/heads/main.zip) or use your updated checkout. The first setup needs Python 3.10 or newer and downloads dependencies. Open `Independent-REI.command` and visit [Independent REI](http://127.0.0.1:7863/). Send `/help` to see examples. This launcher disables language model access on the server and uses its own saved facts. The regular [preview](http://127.0.0.1:7862/) also offers **Independent (no language model)** for a single conversation. See [Independent mode](REI-Independent-Mode.md) for sample tasks, memory settings, tests and API details.

### Learn from missed calculations

Choose **Train network**, then **Learn from misses**. Send each draft with **Ask REI**. Open a practice group to see the original mistake and its lessons. Use **Try a lesson** for a new question. See [Learning from missed calculations](REI-Uncertainty-Learning.md) for results and limitations.

### Ask before calculating an ambiguous request

After `/neural train`, choose **Ask about order** and press **Ask REI**. Select one expression or cancel, then send the draft. See [Adaptive verification and clarification](REI-Adaptive-Verification.md) for the command examples, limits and separate test results.

### Check intent and number order

After `/neural train`, choose **Verify intent** or send `/neural verify: Divide 9 into 54.` The checked network runs separately from ordinary answers. See [Check what a calculation request means](REI-Intent-Verification.md) for examples, evaluation and offline commands.

### Compare a candidate with the original network

In Independent mode send `/neural train` and then `/neural improve`. Choose **Inspect new error** and press **Ask REI** to see why the candidate is on hold. [Review the two versions](REI-Controlled-Improvement.md) for the results, training limits and offline checks.

### Train a local arithmetic classifier

Open **Train a local neural network** in Independent mode and choose **Train network**. Review the draft and press **Ask REI**. The report compares the classifier with the arithmetic rules. See [Train REI’s first native neural network](REI-Native-Neural.md) for results, limits and the reusable weight file.

### Test what REI learned

In Independent mode, teach a lesson and choose **Test this wording**. Press **Ask REI** to run the draft. Use `/practice` for automatic lesson selection or `/practice tally` for a specific pattern. See [Let REI test what it learned](REI-Self-Experiments.md) for examples of a successful round and a failed check.

### Compose a sentence or explain an answer

Ask “How many minutes are in 3 hours?” and choose **Explain answer**. Review the draft and press **Ask REI**. You can also use `/say 17 + 28`, `/explain 17 + 28` or “Summarize the meeting.” See [Ask REI to explain an answer](REI-Language-Generation.md) for examples with learned wording and source links.

### Teach wording in Independent mode

Open **Teach REI new wording**. Send each of the two tally examples, then try a new sum. Use **Save wording for future chats** to keep a confirmed rule. See [Teach REI your wording](REI-Language-Learning.md) for supported meanings, examples, tests and deletion controls.

### Use an optional model

The default model for generation is **Qwen3 4B Instruct**. Ollama downloads the model once and runs it on your machine under the tag `qwen3:4b-instruct`. Local inference requires no paid API key. [Default model on Ollama](https://ollama.com/library/qwen3:4b-instruct)

Direct mode sends your question to the configured model in one call. In bounded inquiry mode, REI organizes claims and reasons in an evidence graph and asks the model to draft a response using the inquiry results. Adaptive mode can also answer supported evidence questions locally, with the calculation recorded in the audit.

## Plan and revise deliveries

### Recover a delivery sent to the wrong place

In an Adaptive delivery plan, open **Report trip results**. Select the next trip or an earlier one, then select **Actual destination**. Choose **Fill draft**, review it and press **Ask REI**. The report keeps the original source and uses the new destination. If you already reported a trip, select **Correct trip** to avoid advancing again.

You can also say “I accidentally delivered the bolts to the green box instead of the blue box.” REI checks that the earlier destination matches and replays the other completed trips before planning a recovery.

### Report a different load, cost or duration

Choose **Report trip results** on the current delivery plan. Select the next trip or a completed trip. Fill in just the fields you know, choose **Fill draft**, then review the message and press **Ask REI**. Enter the total cost and time for that trip. Use zero for a trip that moved nothing.

You can also say “I delivered one bolt instead of two” or “Trip 1 took 4 minutes.” REI rechecks the completed trips in order, updates what remains and asks before raising a limit. A report applies to the active delivery in this chat. It leaves your saved inventory unchanged.

### Replan after a completed trip

In Adaptive mode, select a feasible delivery plan for three to five containers. After the first trip, choose **Complete next trip** and send the draft. REI tracks the reported load, cost and time, updates the counts for this delivery and replans the remaining trips. Send route changes or new prices separately. The **Delivery progress** table separates completed work, remaining work and full totals.

Completion applies to the current conversation. It never changes recorded inventory. **Preview this plan** shows a possible outcome and ends the active offer. Report progress before previewing if you want to keep replanning. See the earlier route closure example for a delivery that follows the planned loads.

### Give each route its own carrying limit

Ask Adaptive REI to plan a transfer among three to five named containers. Choose **Set route capacity**, check the direction and load, then press **Ask REI**. “The route from red to blue can carry at most 2 bolts per trip” limits only that direction. Use “between red and blue” for both. A separate overall trip limit still applies, so the smaller limit wins.

REI can split the load, use a stop with more capacity, or do both. **Route capacities** shows the allowed and largest loads on the selected plan. Choose **Edit route capacity** or **Clear route capacity** to recalculate the alternatives.

### Keep stock on hand during a delivery

In Adaptive mode, request a transfer plan across three to five containers. Choose **Set reserve**, check the draft and press **Ask REI**. You can also say “Keep at least 1 bolt in the green box at all times.” The **Minimum reserves** table shows the starting count, the lowest count along the selected route and the minimum you set.

A final target applies when the delivery ends. A reserve applies from the start through every trip. If green can hold two and must keep one, only one bolt can pass through at a time. Choose **Edit reserve** or **Clear reserve** to recalculate the offer.

### Keep each container within its storage limit

In Adaptive mode, ask for a transfer plan across three to five containers. Choose **Set storage limit**, edit the draft and press **Ask REI**. For example, “The green box can hold at most 2 bolts.” applies to the start, each intermediate step and the final count. A final target of zero still permits green to hold two bolts temporarily.

If a direct route is blocked, REI can alternate trips into and out of a small container. It can also move existing stock out first to make space. The table shows the starting count, the highest count on the proposed route and the limit.

### Compare prices and travel times by route

After planning a transfer across three to five containers in Adaptive mode, choose **Set route rate** or **Set route time**. Try “The route from red to blue costs $8 and takes 1 minute per trip.” If REI asks for defaults, reply “$1 per transfer and $0 per item, 2 minutes per transfer and 0 seconds per item.” REI can recommend a cheaper detour through green even while the direct route is open. Each trip still incurs the per-item handling charge.

Choose **Check limits** to see which routes meet both your budget and your deadline.

### Plan around a closed route

After a transfer plan in Adaptive mode, choose **Block route**. Check the direction in the draft, then press **Ask REI**. “Block the route from red to blue.” closes one direction. “Block the route between red and blue.” closes both. You can add closures one at a time and reopen a route in the next message.

REI can transfer items through an intermediate container. Moving six bolts from red through green to blue counts as twelve bolt movements. Each leg also counts against the per-trip capacity, rates and deadline. When only an intermediate option meets your budget and deadline, REI can select it. If a group is cut off, REI explains the shortfall and keeps the route controls available.

### Set a load limit for each trip

In Adaptive mode, ask for a transfer plan across three to five containers, then choose **Set capacity**. Edit “Set capacity to 2 items per trip.” and press **Ask REI**. Each trip has one source and one destination. REI can change which containers supply the items to save trips. It recalculates any estimates, budget and deadline checks for the new route.

**Edit capacity** and **Remove capacity** keep the original goal and any limit on the total number of items moved. A preview shows the individual loads and leaves recorded counts unchanged. The planner compares routes up to 24 trips.

### Check a budget and a deadline together

In Adaptive mode, try the four-box example below. Choose **Check limits**, edit the draft and press **Ask REI**. Each plan must meet every limit using its own cost and duration. You can check just one limit or use both.

With the sample rates, two transfers cost $12 and take 6 minutes 30 seconds. Three cost $11 and take 8 minutes. Neither fits an $11 budget and a seven-minute deadline. Choose **Increase budget by $1.00** or **Extend deadline by 1m** and send the draft to try that adjustment. REI offers a preview only when a plan fits. The original counts stay unchanged.

If both plans fit, you can choose the cheapest or fastest plan. The current limits still apply when rates change. For worked examples, API fields and verification,

### Compare time and cost

After asking for a transfer plan across three to five containers, choose **Estimate time** or **Estimate cost**. Edit the draft rates before pressing **Ask REI**. Each transfer adds a fixed amount and each item moved adds a handling charge or duration. REI compares the totals, shows the savings and explains when changing the transfer rate would reverse the choice. It uses the same counts and limits for both plans.

In the example below, send “Which plan is cheaper at $1 per transfer and $2 per item?” Moving four bolts in three transfers costs $11. Then ask “What if each transfer costs $3?” Moving five bolts in two transfers now costs $16 and saves $1. If you ask “Which plan is faster?” REI requests both time rates. Reply “2 minutes per transfer and 30 seconds per item.” The two-transfer plan takes 6 minutes 30 seconds.

Rates apply to the current offer. An exact tie selects fewer transfers. For more examples, verification and API fields,

### Choose what matters in a transfer plan

In Adaptive, send “The red box has 0 bolts. The blue box has 5 bolts. The green box has 2 bolts. The gold box has 1 bolt.” Then ask “How many bolts should I move so red has at least 1, blue has at least 2, green has exactly 0 and gold has at least 4?”

REI shows two ways to meet the requirements. Two transfers move five bolts. Three transfers move four. Choose **Compare outcomes** and send the draft to see where the extra bolt would end up. To change the recommendation, choose **Prefer fewer items** and send the draft. Only the selected plan is available for preview.

This choice applies to the current group plan. A new request defaults to fewer transfers. The item cap and final counts you requested still apply under either priority.

### Plan transfers across three to five containers

In Adaptive, send “The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts.” Then ask “How can I split the bolts evenly across the red, blue and green boxes?” REI proposes moving two bolts from blue to red and one from blue to green. Each box would have six.

Use **Preview this plan** and send the draft. You can compare with step 1, undo a single transfer or return to the recorded counts. A preview leaves your facts unchanged.

For different targets, ask “How many bolts should I move so red has at least 6, blue has at most 6 and green has at least 6?” You can also cap the total number of items moved. By default, REI chooses the fewest transfers that fit your limits, then the fewest items for that number of transfers.

### Plan a transfer with several requirements

In Adaptive, send “The red box has 4 bolts. The blue box has 9 bolts.” Ask “How many bolts should I move so red has at least 7 and blue has at least 5?” Moving three from blue to red leaves 7 and 6. That is the smallest transfer that meets both minimums.

Try “How many bolts should I move so red has at least 8 and blue has at least 6?” The minimums now require 14 bolts, and the total is 13. REI suggests lowering the red minimum to 7. Choose **Use suggested limits** and send the draft to request a revised plan. **Preview this plan** prepares a separate request to try the transfer in a hypothetical scenario. The recorded counts stay at 4 and 9.

REI supports up to six minimum, maximum or exact count requirements for a single item across two containers. A specified transfer direction and move limit stay fixed.

### Find a transfer that meets a goal

In Adaptive, send “The red box has 4 bolts. The blue box has 9 bolts.” Ask “How many bolts should I move to make them equal?” REI explains why the odd total prevents an exact split. Moving two bolts from blue to red leaves six in red and seven in blue. Moving three would also leave a gap of one, so REI recommends moving two.

Choose **Preview this plan** and send the draft to try the transfer as a hypothetical step. Then ask “How many bolts should I move so red has 8?” REI recommends two more from blue. Ask “What are the recorded counts?” to see the original four and nine.

REI can also plan for a specific lead, a fixed direction or a maximum number of items to move. It uses the selected two containers or a pair you name in the question.

### Explore a sequence of changes

In Adaptive, send “The red box has 4 bolts. The blue box has 9 bolts.” Ask “What if I moved two bolts from blue to red?” The projected counts are 7 in blue and 6 in red. Follow up with “Then move one bolt back.” The counts become 8 and 5. Try “Then add three bolts to red.” Both would now have 8.

Ask “What changed since step 1?” to see the difference for each box. Use “Undo the last step.” to return to 8 and 5, or “What are the recorded counts?” to end the scenario and see 9 and 4. The links under the table lead to the messages that proposed each change. Buttons prepare a draft for you to review and send.

Use “Then” to continue with the same item and containers. A fresh “What if” starts from the records.

### Try a change without updating the records

In Adaptive, send “The red box has 4 bolts. The blue box has 9 bolts.” Then ask “What if I moved two bolts from blue to red?” REI shows recorded and projected counts side by side. The blue box would have 7 and the red box would have 6. Ask “Which would have more?” or “What’s the difference?” to keep exploring the same change.

Select **Show recorded counts**, review the draft and press **Ask REI** to see the original 9 and 4. A new what-if starts from the recorded values. A direct lookup like “How many bolts are in the blue box?” also returns to the records. A real update applies to the recorded count.

This feature supports one transfer, addition or removal at a time. REI needs confirmed counts and a whole number of items. A proposed change never creates a saved fact. If you state starting counts before the question in the same message, the confirmed statements are eligible to save.

## Memory and answer sources

### Optional saved memory on your Mac

Run `Preview-REI.command` from the same extracted folder each time and reopen [the local preview](http://127.0.0.1:7862/) in the same browser profile. Give Adaptive a supported fact, then choose **Save for future chats** under the reply. Typing “Remember” alone keeps a fact in this chat. The **Saved memory** panel lets you review, edit, pause or delete saved facts. **Clear conversation** starts a fresh chat while keeping saved facts. A typed correction or “Forget” applies within that conversation.

The preview enables `serve --memory-db` for loopback only. With that flag omitted, saved memory stays disabled. Each browser profile keeps a random key in site storage. The local SQLite file holds encrypted snapshots of selected labels and values. Losing the browser key or the database makes that profile inaccessible. Keep the preview directory private, and avoid storing secrets.

### Conversational memory in the Adaptive preview

Try “The launch date is Friday. The backup date is Monday.” Then send “Correction: the launch date is Tuesday.” Ask “When is the launch?” or “What is the backup date?” REI keeps the two dates separate. Open **Memory for this reply** for links to the messages used, earlier versions and any calculation.

REI rebuilds these facts from the user messages in the current conversation. A chat statement takes precedence over a saved default. Two different values given in this chat without a correction create a conflict. Resolve it by choosing one of the values or giving an explicit correction. “Forget the launch date” withdraws the value from this chat. The earlier messages and their audits remain visible. Only the separate save and management controls change long-term memory.

The web chat allows up to 24 user messages in Adaptive and Independent, and six in the other modes. Adaptive and Independent requests accept up to 47 entries including earlier replies. Other modes accept up to 13 entries. Each entry allows 3,000 characters and the total is limited to 12,000 characters. The HTTP request body must fit in 25,000 bytes.

For API use, send the relevant history on each request and select `adaptive`. The memory record is in `audit.conversation_memory` on the chat endpoint and `rei_audit.conversation_memory` on the compatible endpoint. Message numbers start at 1 and include replies. An operation of `context` means REI passed the current chat fact summary to the model. Check `provenance` for who produced the final reply. Direct model, explicit bounded inquiry and viewpoint comparison bypass this reader.



### How a reply was produced

In the development preview, each reply shows the source, model calls and reported tokens for that turn. Open **Where did this answer come from?** to see which parts REI and the model handled. The same text can come from a local calculation, a model-assisted decision or a model-written answer. REI marks a fallback separately when a model attempt yields no usable result. These labels describe how the reply was made. They do not establish whether it is correct.

API clients can read `audit.provenance` on `/api/chat` and `rei_audit.provenance` on `/v1/chat/completions`. The `kind` field is `local`, `assisted`, `model` or `fallback`. The `model_role` field describes the model's contribution, and `failed_attempts` counts failed calls within the turn. A local answer has `provenance.model` set to `null` even if the outer response names a configured model. Treat missing attribution from older versions as unknown.

### People identified by an activity

Try this example in Adaptive mode.

> Exactly eight volunteers packed boxes together at the food bank, with exactly three working at the front table. Of the eight, six knew that the truck was due at noon. Did any of the three people at the front table know that the truck was due at noon? Answer only YES, NO or UNKNOWN.

REI answers YES. Only five volunteers worked elsewhere, so at least one of the six who knew worked at the front table. Change “six knew” to “five knew” and the answer becomes UNKNOWN. All five could have been working elsewhere.

The same calculation handles subgroups identified by a position, an object or a role. For example, “sang tenor” can identify the tenors in a rehearsal. “Brought spare rackets” gives no count of players who used those rackets.

When the story gives an exact total and subgroup size, then repeats the full denominator in a tally, REI reads “of the eight, six knew” as six. Explicit bounds like “at least six” stay bounds. The evidence audit records this convention in `references.implicit_exact`, the action in `selected` and the feasible counts in `target`.

## Earlier Qwen3 4B smoke test

The REI local chat runtime completed a real model inference smoke test on
GitHub Actions:
[successful run #43650863646](https://github.com/ted-peters/RecursiveEpistemicIntelligence/actions/runs/43650863646).

- Direct Qwen mode: **one model call, 108 server-reported tokens**.
- REI mode: a genuine Qwen-generated claim, **two validated bounded inquiry
  expansions**, an auditable typed REI graph, and final Qwen synthesis,
  totaling **four model calls and 2,090 server-reported tokens**.
- The signed-review system was not invoked: this was provisional
  model-origin reasoning and **not verified external evidence**.
- Localhost Host/Origin checks passed. No model weights or credentials
  were published in the results.
- The independent standalone integration suite and full REI regressions
  passed on the research implementation branch as well.

Earlier real-model runs failed because the original 256-token JSON
expansion was truncated. The current compact, JSON-schema-constrained
expansion uses a larger **bounded** 512-token output allowance while
retaining strict graph and structured-response validation.

The test computer and model server shut down when GitHub Actions completes.
This is not a hosted persistent AI service. Start the local application
using the Docker or Ollama setup below to use it yourself.

## Updating REI on a Mac

After the update, restart the server and open its `/health` endpoint. Look for `"version":"1.3.0"`. The Independent server also reports `"independent_only":true`. For a model-free install you can run `Independent-REI.command` directly from the updated folder.

For an existing Git installation in `~/RecursiveEpistemicIntelligence`, stop the running server with Ctrl+C. Open `scripts/Update-REI.command` to update once, or use `scripts/Start-REI-with-Updates.command` to update and launch together. You can run either script from a separate download. It checks the official GitHub origin, preserves the old development branch, and stops if local work could be overwritten. A custom install location can be selected with `REI_INSTALL_DIR`.

To run the copy you already have, including an extracted release, open `scripts/Start-REI.command` inside it. The app uses your existing Ollama model store. Installing dependencies or a missing model requires network access.

## Apple Silicon with Ollama

On an Apple Silicon Mac (M-series), native Ollama can use Apple's Metal
acceleration. The repo includes a small, inspectable Bash launcher, which
checks Python and Ollama, creates a project-only Python virtual environment,
downloads the chosen model if absent, and runs the localhost web UI.

First install [Ollama for macOS](https://ollama.com/download/mac) and
**Python 3.10 or newer**. Then, in Terminal:

```bash
git clone --branch main \
  https://github.com/ted-peters/RecursiveEpistemicIntelligence.git
cd RecursiveEpistemicIntelligence
bash scripts/start_rei_mac.sh
```

Open **http://127.0.0.1:7861/** in Safari once Terminal says the server is
running. You can use `Ctrl+C` in Terminal to stop it. Later sessions from
the same folder only need `bash scripts/start_rei_mac.sh`.
The script does not need Docker, run a downloaded shell installer,
publish any public port, or require paid model API keys. It is not a
signed/notarized macOS application bundle. If your Python is old, the
launcher will tell you to install a supported version instead of silently
changing the system Python installation.

**Quality gate:** There is an optional direct-vs-REI comparison suite under
`research/standalone_eval/`, with six public objective questions and an
independent, rule-based grader. Its fixture run is software-only; the live
run requires a local Qwen model. This is a development check, not evidence
of general intelligence or model quality superiority.

## Adaptive REI — experimental cost-aware chat mode

The standard Mac launcher starts in Adaptive mode. It answers supported requests locally and can route other questions to the configured model for a direct reply or bounded inquiry. Choose **Independent** to keep that conversation model-free. To disable model access across the server, use the dedicated launcher. Audit details show which path supplied an answer and whether REI tried to call a model.

When Adaptive chooses inquiry, it also uses REI's existing **REI 1.1
selective inquiry controller**. That deterministic graph-based policy
may stop expanding low-priority questions early, reserving tokens and
keeping uninvestigated questions visible. The graph-audit metadata
includes the selective controller's per-question score, threshold and
remaining budget. Those heuristics **are not model-estimated confidence,
actual expected information gain, or a learned utility function**.
They do not establish the factual reliability of any answer. Explicit
REI mode still runs the original fixed-bounded InquiryEngine unchanged.
Requests that run Direct do not create REI graph nodes; inquiry results
are provisional, unverified model-generated claims as before.

**Try on your Mac:** stop the running script with Ctrl+C, then from
your cloned repository folder:

```bash
git pull --ff-only origin main
bash scripts/start_rei_mac.sh
```

In the UI, select **Adaptive (experimental)**. For a CLI audit:

```bash
.venv/bin/python -m rei0.local_ai_cli ask \
  "Translate this into Spanish: good morning" --mode adaptive --json
.venv/bin/python -m rei0.local_ai_cli ask \
  "Investigate what evidence could disprove this claim." --mode adaptive --json
```

The six-question real-Qwen baseline previously measured **6/6 correct**
for both Direct and REI, but Direct used **2,241 tokens / 6 calls** while
REI used **15,638 tokens / 24 calls**. On this specific development set,
Adaptive v1's narrow four-choice rule selects Direct for all six: a
**deterministic routing replay**, not a new six-question real-model trial.
Use the independent benchmark gate to compare model quality after routing;
do not claim this policy improves accuracy. Results depend on model and
workload. The routed answer can still be wrong.

## Independent mode in Docker

From the project folder, run the following command with Docker Compose.

```sh
docker compose -f compose.independent.yaml up --build
```

Open [Independent REI](http://127.0.0.1:7863/). Stop any Mac launcher using that port first. This stack runs one local service and has no Ollama dependency. Saved memory stays disabled. Run `docker compose -f compose.independent.yaml down` to stop it.

## Option A — Adaptive with Docker Desktop

Prerequisites: Docker Engine or Docker Desktop with Compose support,
sufficient disk/RAM to run a ~2.5 GB Qwen3 4B model, and an internet
connection **for the initial model download**.

From the checked-out repository directory:

```bash
docker compose up --build
```

The Compose stack starts a private Ollama model server, downloads
`qwen3:4b-instruct` to a persistent Docker volume if needed, then starts
REI's web application. Open **http://127.0.0.1:7861/**.

All three containers run locally. The UI is bound to
`127.0.0.1:7861` on the host. The Ollama port is not published; it is
available only to the other containers. The application deliberately has
no login/authentication or TLS, so **do not publish it to the internet**.
The first model download may be several gigabytes. Subsequent starts reuse
the persistent model volume.

Stop: `Ctrl+C` (when run attached), or `docker compose down` from another
terminal. `down` preserves the downloaded model volume; **do not use
`down -v`** unless you intend to delete the weights.

Docker Desktop on macOS may run local inference on the CPU rather than
using Apple's Neural Engine/Metal acceleration. If performance is poor,
use the native Ollama setup below.

## Option B — native Ollama, better performance on some Macs

1. Install [Ollama](https://ollama.com/download) on your device, start it,
   and download the open-weight model using `ollama pull qwen3:4b-instruct`.
2. Install Python 3.10 or newer. In this repository:
   `python -m pip install .`
3. Verify access: `rei-local-ai doctor`
4. Start the UI: `rei-local-ai serve`
5. Open **http://127.0.0.1:7861/**.

The commands also work without an installed console script:

```bash
python -m rei0.local_ai_cli doctor
python -m rei0.local_ai_cli serve
python -m rei0.local_ai_cli ask "What assumptions must I test before trusting this claim?"
python -m rei0.local_ai_cli ask --mode direct "Give me a short explanation of Bayes' theorem."
```

The default local model is `qwen3:4b-instruct`. Choose another
Ollama-installed model with `REI_MODEL` (or `--model` placed **before**
the subcommand). For example:

```bash
rei-local-ai --model qwen3:8b doctor
rei-local-ai --model qwen3:8b serve
```

The model must be available in Ollama first. RAM/VRAM requirements vary
with model, context length and inference engine.

## Using REI as the engine of your own application

The API accepts four modes. Choose one explicitly for each request.

- `independent` runs local reasoning without a model call. It is the only mode on the dedicated Independent server, where it is also the default.
- `adaptive` can combine local reasoning with optional model assistance.

- `rei` (default): a local model proposes a tentative claim and a small
  challenge frontier. **The real `rei0.inquiry.InquiryEngine`** pursues
  up to two questions, building a typed audit graph. The local model
  synthesizes a conversational answer from that *explicitly unverified*
  scaffold. Costs about 2–4 model requests depending on the question.
- `direct`: the same underlying model answers without REI, typically
  in one model request. It is useful as a cost/quality baseline.

The local AI provides a **minimal non-streaming OpenAI-compatible endpoint**:

```bash
curl -s http://127.0.0.1:7861/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"rei-local","stream":false,"mode":"rei","messages":[{"role":"user","content":"How could I test the key assumption in this idea?"}]}'
```

The reply includes a normal `choices[0].message.content`, a `usage`
record with **total tokens only**, and an extra `rei_audit` object with
model calls, measured tokens, unanswered questions, stop reason and graph
audit digest. This is **not a full OpenAI API implementation**. Streaming,
tool calls, images, system messages supplied by clients, and other advanced
provider settings are unsupported and rejected.

You can also use it as a Python library without HTTP:

```python
from rei0.local_ai import StandaloneREI

assistant = StandaloneREI(
    model="qwen3:4b-instruct",
    endpoint="http://127.0.0.1:11434",
)

result = assistant.answer(
    [{"role": "user", "content": "What evidence would falsify this claim?"}],
    mode="rei",
)
print(result["answer"])
print(result["audit"])
```

To customize it, build a subclass implementing the tiny model contract
(`initial`, `expand`, `complete`), then pass
`StandaloneREI(provider_factory=your_factory)`. The runtime uses the
same invariant-checking `InquiryEngine` and keeps the user interface,
model inference, and REI graph separate. This is a starting point for
a domain-specific assistant, not a new trained foundation model.

## Safety and evidence integrity

- All model-origin arguments, objections and conclusions remain
  **provisional/unverified**. The runtime does not fabricate a signed
  source approval, and it does **not** silently treat a graph's
  `NEITHER` status as proof that a proposition is false.
- No browsing, shell execution, external search, arbitrary plugins or
  background agents are exposed to model text. They can be added later
  only through explicit, permissioned tool adapters.
- Local Ollama connections are restricted to loopback, or the
  dedicated `ollama` Compose hostname; the client does not follow HTTP
  redirects and never sends remote API credentials.
- The browser/API binds to loopback by default, validates its Host and
  Origin, requires bounded JSON requests, and limits concurrent
  generations to one. **Do not expose it publicly without a separate
  authentication, network and security review.** Docker's
  `--allow-remote-bind` is used only inside its container, while the
  host port remains explicitly loopback-only.
- Conversation history is kept in the browser session and sent with each
  request. The two preview launchers optionally save selected facts or wording using a browser profile key. The standard launcher and Docker stacks leave this storage disabled.
- Audit hashes detect accidental local modification, not external
  timestamping or authentic model execution; use signed evidence ledgers
  in the existing REI research modules when trusted reviewers exist.
- Server-reported token usage is required, not silently replaced with
  zero. A failed model call can have unreported usage, so the runtime
  makes no claim to have metered incomplete attempts perfectly.

## Development and tests

```bash
python -m pip install .
python -m unittest discover -s tests -p test_local_ai_standalone.py -v
python -m unittest discover -s tests -v
```

The new tests fake the model to verify **real REI graph construction,
independent direct-mode baseline, model failure semantics, response
formatting, token accounting, loopback protection and browser/API
integration**. These tests require neither Ollama nor model downloads.

### What is still unproven?

This is a functional standalone **REI-based assistant**, not a claim that
a trained REI-native neural model exists or that the REI reasoning pass
consistently improves answer quality. The 12-case research experiment
compared conventional exact Bayesian planning to Qwen self-critique on
a public synthetic investigation task: 12/12 versus 10/12 realized
decisions, with 48 model calls for Qwen. That planner itself is a standard
mathematical algorithm. A full research evaluation must compare
this `rei` chat runtime to `direct` and a capable self-critique
baseline on independent, held-out factual and user tasks with matched
actual inference costs and verified external facts.
