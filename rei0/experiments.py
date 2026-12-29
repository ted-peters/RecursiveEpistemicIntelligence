"""One bounded experiment on a user-taught reading rule. No persistent state."""
from __future__ import annotations

from collections import Counter
import re

from . import experiment_lookups, generation, language_chat
from .experiment_cases import Case, arithmetic


def _problems(rule, number):
    if "{a}" in rule["phrase"]:
        return arithmetic(rule, number)
    return experiment_lookups.cases(rule, number)


def _selection(messages, vocab):
    """Replay only user requests. Earlier replies never supply a grade or a lesson."""
    attempts = Counter()
    for turn, entry in enumerate(messages, 1):
        if entry["role"] != "user":
            continue
        text = entry["content"]
        if language_chat.user_lesson(text):
            try:
                vocab.command(text, turn)
            except ValueError:
                pass  # Rejected commands never change the active lessons.
            continue
        target = language_chat.practice_target(text)
        if target is None:
            continue

        names = [*vocab.rules, *vocab.pending]
        selected = None
        ambiguous = []
        if target:
            matches = [key for key in names if key.split()[0] == target]
            if target in names:
                selected = target
            elif len(matches) == 1:
                selected = matches[0]
            elif matches:
                ambiguous = matches
        else:
            # Start with the least tested supported rule, newest chat lesson
            # first for ties. Forgetting and reteaching starts a new series.
            def priority(key):
                latest = vocab.turns.get(key, [0])[-1]
                return attempts[key, latest], -latest

            candidates = [key for key, rule in vocab.rules.items() if _problems(rule, 1)]
            selected = min(candidates or list(vocab.pending) or names, key=priority, default=None)

        number = 0
        if selected in vocab.rules:
            identity = selected, vocab.turns.get(selected, [0])[-1]
            attempts[identity] += 1
            number = attempts[identity]
    return selected, ambiguous, number


def _ask(case, rules, solve):
    # Replay just this problem. Even earlier practice cases are unavailable.
    history = []
    for fact in case.facts:
        history.append(dict(role="user", content=fact))
        result = solve(history, rules)
        history.append(dict(role="assistant", content=result["answer"]))
    history.append(dict(role="user", content=case.prompt if rules else case.interpretation))
    return solve(history, rules)


def _matches(case, response):
    if response["audit"]["independent"]["status"] != case.status:
        return False
    answer = response["answer"]
    if case.exact:
        return answer == case.expected

    def contains(text):
        return re.search(r"(?<!\w)" + re.escape(text) + r"(?!\w)", answer, re.I)

    return bool(case.required) and all(map(contains, case.required)) and not any(map(contains, case.forbidden))


def _check(case, rule, solve):
    response = _ask(case, (rule,), solve)
    reading = response["audit"].get("language", {})
    observed = reading.get("interpretation", "")
    actual = response["answer"]
    if case.boundary:
        actual = observed or ("Matched" if reading else "No match")
        reason = "overmatch" if reading else ""
    elif reading.get("action") != "applied" or observed != case.interpretation:
        reason = "reading"
    elif not _matches(case, response):
        reason = "answer"
    else:
        reason = ""
    return dict(title=case.title, facts=list(case.facts), prompt=case.prompt, interpretation=case.interpretation,
                observed=observed, expected=case.expected, actual=actual, passed=not reason,
                boundary=case.boundary, reason=reason)


def _diagnose(case, row, solve):
    if case.boundary:
        return "The lesson matched extra wording. Use the full standard question until the match is narrower."
    # Only after a mismatch, repeat with the standard question and no rule.
    direct = _ask(case, (), solve)
    row["control"] = dict(prompt=case.interpretation, actual=direct["answer"], passed=_matches(case, direct))
    if not row["control"]["passed"]:
        return ("The standard question also missed the expected result. Check the example and the local "
                "answer before changing the lesson.")
    if generation.request(case.prompt) or language_chat.practice_target(case.prompt) is not None:
        return "This wording triggers a built-in command. Teach a different question to avoid that conflict."
    if len(case.prompt) > 96:
        return "The new question exceeds 96 characters. Try teaching a shorter phrase."
    if row["reason"] == "reading":
        return (f'The standard wording “{case.interpretation}” worked. Check the wording and input order '
                'in /vocabulary before teaching a replacement.')
    return (f'The standard wording “{case.interpretation}” worked. Use it directly and check how the '
            'lesson handles this example.')


def _example(rule):
    phrase = rule["phrase"]
    if "{color}" in phrase:
        color = next(c for c in ("green", "gold", "blue") if c not in rule["examples"][0]["meaning"].split())
        return phrase.replace("{color}", color) + "?"
    words = rule["examples"][0]["phrase"].removesuffix("?").split()
    values = (str(i) for i in range(12, 16) if str(i) not in words)
    return phrase.format(a=next(values), b=next(values))


def run(messages, vocab, solve):
    key, ambiguous, number = _selection(messages, vocab)
    turns = vocab.turns.get(key, [])
    report = dict(phrase=key or "", source=vocab.source.get(key, "chat" if turns else ""),
                  example_turns=turns, round=0, passed=0, total=0, checks=[])

    def finish(status, summary, advice):
        report.update(status=status, recommendation=advice)
        return f"{summary}\n{advice}", report

    if ambiguous:
        return finish("choose", "More than one lesson starts with that word.",
                      "Choose a full command from this list.\n" + "\n".join("/practice " + k for k in ambiguous))
    if not key:
        return finish("unavailable", "I couldn’t find a matching lesson.",
                      'Send /vocabulary to see what I can test, or try /teach huddle = meeting and then /practice.')
    if key in vocab.pending:
        question = _example(vocab.pending[key])
        return finish("needs_example", f'I need one more example before I can test “{key}”.',
                      f'What should “{question}” mean? Send /teach followed by that wording, = and its meaning.')

    rule = vocab.rules[key]
    problems = _problems(rule, number)
    if not problems:
        return finish("unavailable", f'I don’t have a practice test for “{key}” yet.',
                      "Try a supported lesson from /vocabulary, such as a calculation or meeting question.")
    near = problems[0].prompt.removesuffix("?") + " extra?"
    problems.append(Case("Extra wording", (), near, "", "No match", boundary=True))
    rows = [_check(case, rule, solve) for case in problems]
    passed = sum(row["passed"] for row in rows)
    report.update(round=number, checks=rows, passed=passed, total=len(rows))
    score = f'“{key}” · Round {number} · {passed}/{len(rows)} checks passed.'
    for case, row in zip(problems, rows):
        if not row["passed"]:
            advice = _diagnose(case, row, solve)
            mismatch = f'For “{row["prompt"]}” I expected “{row["expected"]}” and got “{row["actual"]}”.'
            if row["reason"] == "reading":
                observed = row["observed"] or "no matching lesson"
                mismatch = f'For “{row["prompt"]}” I expected “{case.interpretation}” and read “{observed}”.'
            return finish("failed", f"{score}\n{mismatch}", advice)
    example = rows[0]
    prompt = " ".join([*example["facts"], example["prompt"]])
    sample = f'Practice only · {prompt} → {example["actual"]}'
    if "{a}" in key:
        advice = "Try one calculation with a result you know to check that the operation matches your intent."
    elif rule["kind"] == "question":
        advice = "I tested the same question with different facts. Try it with a record you can verify."
    else:
        advice = "Try this wording with a fact you can verify, then correct the fact and ask again."
    return finish("passed", f"{score}\n{sample}", advice)
