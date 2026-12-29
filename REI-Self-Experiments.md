# Let REI test what it learned

**[Open Independent REI](http://127.0.0.1:7863/)** and send `/practice`. REI picks one supported lesson, makes up new problems and checks how it handles them. You can expand each result to see the inputs, expected answer and actual reply. No Qwen or Ollama is needed.

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies.

## Try a calculation

Start a fresh conversation and send each line separately. The first two messages teach REI how to read “tally”. The next two use it in different ways.

```text
/teach tally 8 and 5 = 8 + 5
/teach tally 3 and 7 = 3 + 7
tally 4 and 6
/practice tally
Double that.
```

You should get **10** for your own calculation. The first practice round gives **7/7**. It tries new numbers, swaps their order, uses equal inputs, tests a six-digit number, puts zero in each position and checks that extra wording prevents a match. Open **Swapped inputs** to see `tally 30 and 31` and compare both answers of 61.

“Double that” should return **20**. Practice results stay out of your calculation history.

You can also open **Teach REI new wording** and send **Tally example 1** followed by **Tally example 2**. Choose **Test this wording** immediately after the second lesson. After an experiment, choose **Try fresh examples** to run the same lesson again. Each button fills a draft. Review it and press **Ask REI**.

## Check whether a lesson follows changing facts

Start a new conversation. If you previously saved “huddle”, skip the first line.

```text
/teach huddle = meeting
The meeting is in Orchid.
/practice huddle
Where is the huddle?
```

The five checks cover two different questions, a correction, a missing detail and extra wording. In **Corrected record**, the invented meeting moves from Tuesday to Wednesday. The expected answer follows the correction. When you return to your own question, the meeting is still **in Orchid**.

## See how REI diagnoses a mistake

In a fresh chat, deliberately give a built-in command a second meaning.

```text
/teach Explain that? = Where is the meeting?
/practice
```

Expect **1/5** in a chat with just that lesson. The built-in explanation command takes precedence. Only the extra-wording check passes. Expand the first failure and look at **Standard wording**. REI asked the original question against the same made-up facts without the lesson and got the correct location. It recommends choosing different wording.

To try the fix, send these three lines in the same chat.

```text
/forget explain that?
/teach Where do we gather? = Where is the meeting?
/practice where do we gather?
```

Now expect **5/5**. If the standard question also fails, check the underlying example and answer before changing the lesson. REI never rewrites your lesson automatically.

## Choose what to test

| Request | What REI does |
|---|---|
| **Run experiment**, `/practice` or “Test what you learned.” | Picks a supported, confirmed lesson with the fewest rounds in this chat. A tie favors the latest chat lesson. |
| `/practice tally` | Chooses the named lesson or a unique first word. |
| `/practice tally {a} and {b}` | Identifies the full pattern when two lessons start with “tally”. |
| `/vocabulary` | Shows the wording REI knows and any examples still awaiting confirmation. |
| `/forget tally` | Removes the lesson from this chat. A saved copy stays on your device until explicitly removed. |

A single definition can teach a word or a fixed question. A calculation or color pattern needs two consistent examples with different inputs. If you try to test a pending pattern, REI suggests new inputs and asks what they mean. It gives no score until you provide the missing example.

## What a score tells you

- REI checks both the interpretation and the answer. A reversed reading can fail even if addition gives the same number. The extra-wording check asks only whether the lesson stayed within its scope.
- Arithmetic checks derive the operation and input order from the examples and calculate reference results with exact fractions. Probes avoid the original teaching numbers. Division tests include repeating and terminating results, and a zero divisor when zero was absent from training.
- Lookup checks use separate synthetic records for each case. They cover supported schedules, roles, preferences and inventories. A fixed question keeps its wording while the facts change. A color pattern uses other colors. Missing or conflicting information should produce a request for clarification.
- Some accepted lessons have no practice generator. Examples include the standalone terms “location” and “deadline”, certain names outside the sample set, and totals that repeat one color. REI reports these as unavailable. Fixed lookup values and questions can recur across rounds.
- A passing score shows consistency with your examples on the displayed cases. Only you can verify that you taught the intended meaning. Practice runs on request, uses predefined problem types and leaves the code and learned rules unchanged. It does not train a neural model or run in the background.

## Privacy and verification

The dedicated server on 7863 disables language model access and keeps a separate profile from 7862. In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

Practice can use an enabled saved lesson. Each problem runs with just the chosen lesson and its own synthetic records. Your private facts stay out of those problems. The practice summary stays in the chat and counts toward the 24-message user limit and 12,000-character conversation limit. A fresh chat restarts round numbers. Saving wording is a separate action.

Both chat APIs return the same checks under `audit.experiment` or `rei_audit.experiment`. Completed rounds are marked `passed` or `failed`. An ambiguous, pending or unavailable lesson receives zero checks. For a reproducible test, run these commands in the project root after setup.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_experiment_*.py'
.venv/bin/python -m research.standalone_eval.experiment_trial
```

The evaluation passed 17 experiments with 113 checks and 14 separate controls on both APIs. It counted each problem once across the two interfaces. It recorded zero model requests and zero model-provider constructions. The 25 focused tests also exercise deliberate mistakes, command conflicts, memory isolation and the browser controls. The browser script tests require Node.js.
