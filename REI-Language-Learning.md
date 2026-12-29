# Teach REI your wording

**[Open Independent REI](http://127.0.0.1:7863/)** and choose **Teach REI new wording**. Teach it a word, an equivalent question or a pattern. It shows the interpretation it used, then looks up the facts or computes an answer locally. Qwen and Ollama are unnecessary.

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies.

In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

## Try a calculation in under a minute

Choose the three buttons in this order. Each fills the draft. Press **Ask REI** after each one.

| Button | Draft | What to look for |
|---|---|---|
| **Tally example 1** | `When I say "tally 8 and 5", I mean "8 + 5".` | REI proposes a pattern and asks for a different example. |
| **Tally example 2** | `When I say "tally 3 and 7", I mean "3 + 7".` | REI confirms that “tally {a} and {b}” means “{a} + {b}”. |
| **Try a new sum** | `tally 14 and 9` | REI shows “14 + 9” and answers **23**. |

Now ask `Double that.` The answer should be **46**. The two examples taught REI how to read the operands. It computes the result each time.

## Teach a word and a question

Start a fresh conversation. Send each line separately.

```text
When I say "huddle", I mean "meeting".
When I say "Where do we gather?", I mean "Where is the meeting?".
The meeting is Monday at noon.
The meeting is in Cedar.
When is the huddle?
Where do we gather?
```

Look for **Monday at noon** and **Cedar**. A word can appear inside several supported questions. The full question must match the taught wording. REI ignores differences in case and extra spaces. If the meeting location is missing, it asks for that fact. A lesson supplies no location of its own.

## Teach a relationship

Start a fresh conversation. This example uses a box color that never appears in the lessons.

```text
/teach how full is red? = how many bolts are in the red box?
/teach how full is blue? = how many bolts are in the blue box?
The green box has 11 bolts.
How full is green?
```

REI should read the last question as “How many bolts are in the green box?” and answer **11 bolts**. You can test the same pattern with a gold box. A color has to match on both sides of a lesson.

For a different relationship, send `/teach remove 8 from 5 = 5 - 8`, then `/teach remove 3 from 7 = 7 - 3`. The new question `remove 6 from 20` should give **14**. REI checks the order of the numbers, including when the second number comes first in the calculation.

## Keep, inspect or forget a lesson

| What you want | How to do it |
|---|---|
| See what REI can use now | Send `/vocabulary` or choose **Review vocabulary** and submit the draft. It marks chat, saved and pending lessons. |
| Keep a meaning for future chats | Click **Save wording for future chats** under the confirmed lesson. This saves just the examples in a separate local database. |
| Start fresh | **Clear conversation** removes chat lessons, drafts and messages. Saved wording remains available. |
| Stop using one rule in this chat | Send `/forget huddle` or `/forget tally`. For similar patterns, copy the full phrase from the list, including placeholders. |
| Pause all saved wording | In **Saved memory**, turn off **Use saved facts for local lookups and calculations**. This pauses both saved facts and saved wording. |
| Remove a saved rule | Open **Teach REI new wording**, review **Saved wording**, choose **Delete** for the rule and confirm. Clear the chat as well if you taught that rule in it. |

The dedicated app on 7863 and the regular preview on 7862 keep separate local profiles. Each uses the same browser profile key for saved facts and saved wording, with a separate encrypted file for wording in `.rei-private`. Keep the same project folder, browser profile and address. Clearing site data may remove access. Avoid secrets in examples. Other modes may send ordinary chat text to a model.

## What REI can learn here

- Explicit definitions map new wording to supported questions about schedules, project or team roles, offices, preferences and named inventory. Examples include “huddle” for “meeting” and “skipper” for “project lead”. Supply factual statements in REI’s usual wording.
- Two consistent examples can teach a calculation with two whole numbers or a count question with one changing color. Use different inputs in each example. Both numbers must differ from one another during teaching. New questions may repeat a number or use zero. Operations are addition, subtraction, multiplication and division. Input numbers range from 0 to 999999.
- REI checks one learned interpretation at a time. It rejects inconsistent lessons and asks for clarification when the original wording also points to a separate record. It will not chain lessons, run commands as meanings, or turn a definition into a fact.
- Use up to 16 active rules and up to 96 characters on each side of a definition. The grammar covers a limited set of English phrases. Keep questions and answers within the existing 24-user-message and 12,000-character chat limits.

This is local learning from examples. It adds explicit reading rules to REI’s existing abilities. It does not train neural weights or provide general language understanding, writing or translation.

## What was verified

Both chat APIs returned equivalent results across **578 replies each**, with zero model provider constructions and zero model requests.

| Scripted checks | Results after teaching |
|---|---:|
| Word use across different facts | 20 of 20 |
| Equivalent questions | 10 of 10 |
| New box colors | 4 of 4 |
| New arithmetic inputs | 32 of 32 |
| New inputs with reversed operand order | 16 of 16 |

The same **82** cases produced **0** correct answers before teaching. REI asked for input in 10 cases and reported 72 unsupported requests. All **52** new-input cases stayed unanswered after just one example. The second example enabled the pattern. These results measure the tested phrases and relationships. They do not estimate success on arbitrary English.

Separate checks cover conflicting and withdrawn lessons, altered facts, missing inputs, profile isolation, restarts, stale edits and deletion. In the browser, the tally rule survived a reload, solved a new sum and stopped applying after deletion and a fresh chat.

To repeat the focused tests from the project root after setup, run the following. The UI tests use Node.js.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_language*.py'
.venv/bin/python -m research.standalone_eval.language_trial
```

For chat clients, send lessons as ordinary user messages in Independent mode. Keep the transcript in sequence. Inspect `audit.language` on `/api/chat` or `rei_audit.language` on `/v1/chat/completions` for the interpretation, rule source and example message numbers. Persistent changes use the separate versioned `/api/language` endpoint and require the profile key. Chat requests never save wording automatically.
