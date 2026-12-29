# Ask REI to explain an answer

**[Open Independent REI](http://127.0.0.1:7863/)** and ask `How many minutes are in 3 hours?` REI gives you the short answer, **180 minutes**. Two buttons under a supported answer let you choose how much detail you want.

| Choose | Then press **Ask REI** to see |
|---|---|
| **Put in a sentence** | “3 hours equal 180 minutes.” |
| **Explain answer** | “Each hour has 60 minutes, so 3 × 60 = 180 minutes. This follows from message 1.” |

The buttons fill a draft for you to review. You can also type `Put that in a sentence.` or `Explain that.` immediately after an eligible reply. The current question and its sources appear as links. Select a link to return to the original message.

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies. The dedicated app runs without Qwen or Ollama.

## Combine facts and use a word you taught

Select **Clear conversation**, then send each line separately. The first line teaches the meaning of “huddle”. The next two provide the facts.

```text
When I say "huddle", I mean "meeting".
The meeting is Monday at noon.
The meeting is in Cedar.
Summarize the huddle.
Explain that.
```

REI should write **“The huddle is on Monday at noon in Cedar.”** The explanation cites message 3 for the day and time, message 5 for the location and message 1 for the lesson. Message 7 is the original summary request. Numbers include both sides of the conversation.

Now send `Correction: the meeting is in Maple.` and then `Summarize the huddle.` The new summary should use **Maple**. The earlier message stays visible in chat.

If you give only the day and time, REI can give a partial summary and ask where the meeting is. If you withdraw a location or give conflicting locations, it asks for confirmation before using one. If no supported fact is available, it asks for details.

## Ask directly for a sentence or explanation

Start a fresh conversation for each example. Use `/say` for a sentence or `/explain` for an explanation. These commands work with supported questions and calculations. Supply facts separately.

### Relate a role to a person

```text
Mira leads the project.
Mira's office is Birch.
Summarize the project team.
Explain that.
```

REI should say **“Mira leads the project, and their office is Birch.”** It connects the project lead’s name to the office record.

### Check a total

```text
The red box has 4 bolts.
The blue box has 8 bolts.
/explain How many bolts are in both boxes?
```

The explanation identifies each box, shows **4 + 8 = 12** and links to the counts. This is a reading of the recorded inventory. It leaves plans, saved facts and the recorded quantities unchanged.

### Use a calculation you taught

```text
/teach remove 8 from 5 = 5 - 8
/teach remove 3 from 7 = 7 - 3
/say remove 6 from 20
Explain that.
```

REI should answer **“Subtracting 6 from 20 gives 14.”** Its explanation shows the order **20 - 6 = 14** and distinguishes your teaching examples from the question that supplied 6 and 20.

## How the feature works

REI reads the current facts or recomputes the exact calculation, selects a sentence structure, and fills it with the relevant names, values and relationships. It labels the result **REI · local composition**. If you request an explanation of a previous reply, REI checks that it can reproduce the reply. A changed reply or deleted source can make an explanation unavailable.

The feature supports specific English sentence structures for schedules, project and team roles, some personal preferences, inventory lookups and comparisons, totals, basic arithmetic and time conversions. It can use a taught event name in a summary. Other learned expressions are explained through the supported question or operation they map to. It does not train a neural model, write arbitrary prose or verify whether the original statements are true.

### Privacy and saved information

- The dedicated server on 7863 disables language model access and keeps a separate profile from 7862. In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.
- If an answer uses stored information, **Saved facts** or **Saved wording** identifies the source. Generating a reply does not save new facts or lessons. To retain something, use the explicit save control beneath the original fact or lesson.
- Generated text counts toward the 24-user-message and 12,000-character conversation limits. Start a fresh conversation if you reach a limit.

## Verification

Both chat APIs passed **88 scripted cases in both styles**. Each case also checked the underlying short answer. The tests ran with model access blocked and measured **zero provider constructions and zero model requests**.

| Cases | Number |
|---|---:|
| Schedules using a standard or taught event name | 24 |
| Project lead and office | 12 |
| Inventory totals | 12 |
| Arithmetic with standard wording | 16 |
| Arithmetic with learned wording | 24 |

The evaluation also included 15 checks for missing, withdrawn or conflicting details, altered replies, saved information, arithmetic references, unit conversions and division by zero. Both APIs handled 505 messages each. These results cover the tested cases and should not be interpreted as a general writing benchmark.

After setup, run these commands from the project root to reproduce the focused tests. The interface tests use Node.js.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_generation*.py'
.venv/bin/python -m research.standalone_eval.generation_trial
```

For the local APIs, pass questions as user messages with `mode` set to `independent`. Preserve the transcript for follow-ups. Inspect `audit.generation` on `/api/chat` or `rei_audit.generation` on `/v1/chat/completions`. The record includes the answer style, original question number, supporting user messages, teaching examples and saved source indicators.
