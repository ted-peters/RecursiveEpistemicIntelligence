# Run REI without Qwen

**[Open Independent REI](http://127.0.0.1:7863/)** and send `/help`. REI uses its own calculations and rules. It can follow a delivery plan, revise facts in a conversation, calculate times and answer some questions from records you supply. Language model access is disabled on this server. No Ollama installation, model weights or API key are needed.

Run [the optional neural experiment](REI-Native-Neural.md) separately with `/neural train`. The model call count tracks language providers. The local classifier has its own report.

## Start on your Mac

1. Open your REI 1.3.0 checkout or extract the [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). In the project root, the folder containing `pyproject.toml`, double-click `Independent-REI.command`.
2. Leave the Terminal window open and visit [127.0.0.1 on port 7863](http://127.0.0.1:7863/). The first launch needs Python 3.10 or newer and may download Python dependencies. Once set up, chat runs locally.
3. Check that **Independent (no language model)** is selected and locked. Each reply displays its source, outcome, model calls and reported tokens. Press Control-C in that Terminal window to stop the server.

## Three things to try

Use **Clear conversation** before starting each example. Send one line at a time.

### Calculate and follow up

> What is 17 + 28?

> Double that.

REI should give **45**, then **90**. Try `/origin 45` to see which message contained that answer. This command finds wording in the chat. A match says who wrote it and gives no guarantee of accuracy.

### Supply a missing fact

> The meeting is Monday at noon. When and where are we meeting?

> Room Oak.

REI should keep Monday and noon, ask for the missing location and then answer with all three details. If a fact was withdrawn, a later lookup can require a new value.

### Recover a delivery

> The red box has 6 bolts. The blue box has 0 bolts. The green box has 0 bolts. How many bolts should I move so red has exactly 0, blue has exactly 6 and green has exactly 0?

> Set capacity to 2 items per trip.

> I accidentally delivered the bolts to the green box instead of the blue box.

> What are the recorded counts?

After the mistake, REI should show **4 red, 0 blue and 2 green** at the checkpoint. The remaining plan sends two loads from red and one from green to blue. The original records still show **6 red, 0 blue and 0 green**. REI plans and tracks reported events. It takes no physical action.

## Understand the reply

| Display | What it means |
|---|---|
| **Answered** | A local rule produced a result or acknowledged an update. This includes built-in help and a justified UNKNOWN when the evidence cannot decide a question. |
| **Needs input** | The task is recognized. Supply the missing detail, resolve a conflict or choose how to adjust a plan. |
| **Unsupported request** | REI stopped without trying a model. For example, ask it to translate a sentence into French. |

The supported wording is limited. Try stating one fact at a time and asking a specific question. For a new topic, clear the conversation first. REI can decline a familiar question when an earlier instruction makes its meaning unclear. A chat accepts up to 24 user messages and 12,000 characters across questions and replies, with a 3,000-character limit per message.

This version does not train a language model, learn arbitrary new meanings, browse the web or generate general essays and translations. It can make mistakes when interpreting your wording. A zero model count tells you how the answer was produced.

## Choose how to use saved facts

| Local app | Language model access | Saved facts |
|---|---|---|
| [Independent on 7863](http://127.0.0.1:7863/) via `Independent-REI.command` | Disabled across the server, including both chat APIs | This checkout uses `.rei-private/independent-memory.sqlite3`. |
| [Regular preview on 7862](http://127.0.0.1:7862/) via `Preview-REI.command` | Choose **Independent (no language model)** before sending. Other modes can use Ollama. | Adaptive and Independent share the preview profile in `.rei-private/saved-memory.sqlite3`. |
| [Installed Adaptive app on 7861](http://127.0.0.1:7861/) via `scripts/Start-REI.command` | Choose **Independent (no language model)** before sending. Other modes can use Ollama. | Persistent memory is off by default. Chat facts last for the conversation. |

When persistent memory is enabled, use **Save for future chats** only for facts you want to retain. Keep the same browser profile, address and project folder to find them again. Clearing the conversation clears the draft and chat. Use **Saved memory** to edit or delete saved facts. Avoid storing secrets.

In either app that offers multiple modes, sending in Independent mode locks the browser conversation to that mode until you clear it, even if sending fails. On 7862 a later Adaptive chat can recall a saved fact and include it in a model request. Use 7863 for a separate profile without model access. When calling either mixed-mode API directly, specify the mode on every request and keep histories separate.

## Verify the boundary

The dedicated [health check](http://127.0.0.1:7863/health) should report `independent_only: true`, `model: null` and `ollama_connection: disabled`. The chat APIs default to Independent on this server. Requests for Adaptive, Direct or bounded inquiry return HTTP 400. Viewpoint comparison is unavailable.

From the project root after setup, try these commands.

```sh
.venv/bin/python -m rei0.local_ai_cli ask --mode independent --json 'What is 17 + 28?'
curl -sS http://127.0.0.1:7863/api/chat -H 'Content-Type: application/json' -d '{"message":"What is 17 + 28?"}'
```

Look for `audit.independent.status`, `model_access` set to `disabled`, and zero `model_calls` and `model_reported_tokens`. The compatible endpoint at `/v1/chat/completions` uses `rei_audit`. Its `rei-local` identifier names the API.

## What was tested

- **71 scripted turns across 14 areas** produced the same answers and audits on both APIs. Per API, 51 were answered, 9 needed input and 11 were unsupported. The 51 include two help replies, setup messages and two UNKNOWN verdicts. With model access blocked, Adaptive answered 49, needed input on 9 and tried to use a model on 13.
- **1,074 planning scenarios** passed on both APIs. Each handled 7,312 replies, including 676 requests for more input. The scenarios cover capacities, routes, costs, deadlines, reserves, checkpoints and corrected deliveries.
- **Zero model providers were constructed and zero model requests attempted** during the Independent runs. The tests checked for attempted calls separately from the counts displayed in chat.
- **27 focused tests** cover the engine, CLI, server and browser controls.

These are scripted checks of specific capabilities. They do not measure how often REI will understand arbitrary requests. To repeat them, run the following in the project root. The interface tests require Node.js.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_independent*.py'
.venv/bin/python -m research.standalone_eval.independent_trial
.venv/bin/python -m research.standalone_eval.independent_planning_trial
```
