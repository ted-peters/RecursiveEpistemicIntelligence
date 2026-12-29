"""Opt-in native classifier experiment. Ordinary responses never consume it."""
from __future__ import annotations

from threading import Lock

from . import adapt, adapt_review, intent, intent_review, neural, neural_examples, neural_holdout, successor, successor_review
from . import uncertainty, uncertainty_review
from .arithmetic import arithmetic_answer

_HELP = ("Send /neural train to train a small arithmetic classifier on built-in examples. "
         "Try /neural combine 14 with 9, /neural test or /neural reset. "
         "Use /neural improve to build a separate candidate. Compare them with /neural compare. "
         "Use /neural verify to evaluate the next network or /neural verify: Take 3 out of 10. to check a request. "
         "Try /neural adapt for a comparison or /neural adapt: Subtract 55 and 91. to clarify the order. "
         "Use /neural learn to review lessons from missed calculations or /neural learn: What number is 12 less than 75? "
         "It never changes ordinary answers or trains on chat messages.")


def command(text):
    words = text.split(maxsplit=1)
    if words and words[0].casefold() == "/neural":
        return words[1] if len(words) == 2 else ""


def _state(history):
    # Only user commands opt this transcript in. Cache contents, assistant
    # replies and purported scores cannot activate either version.
    active = ready = False
    for entry in history:
        if entry["role"] != "user":
            continue
        arg = (command(entry["content"]) or "").lower()
        if arg in ("train", "reset"):
            active, ready = arg == "train", False
        elif arg == "improve" and active:
            ready = True
    return active, ready


def _baseline(text):
    result = arithmetic_answer(text)
    if result is None:
        return "", ""
    return f'{result["left"]} {result["operator"]} {result["right"]}', result["value"]


def evaluate(model):
    """Score exact operation and order on the same inputs as the rule reader."""
    rows = []
    for group, prompt, expected in neural_holdout.ROWS:
        proposal = model.predict(prompt)
        rules, _ = _baseline(prompt)
        rows.append(dict(group=group, prompt=prompt, expected=expected, neural=proposal.expression,
                         rules=rules, neural_ok=proposal.expression == expected, rules_ok=rules == expected,
                         reason=proposal.reason))
    return dict(total=len(rows), neural_correct=sum(row["neural_ok"] for row in rows),
                rules_correct=sum(row["rules_ok"] for row in rows),
                neural_wrong=sum(not row["neural_ok"] and bool(row["neural"]) for row in rows),
                neural_abstained=sum(not row["neural"] for row in rows),
                missed=sum(bool(row["expected"]) and not row["neural"] for row in rows), rows=rows)


def _comparison(training, evaluation, action):
    if action == "train":
        first = (f'I trained a {training["hidden"]}-unit hidden layer on {training["examples"]} built-in examples. '
                 f'Training loss fell from {training["initial_loss"]:.3f} to {training["final_loss"]:.3f}.')
    else:
        first = "I repeated the same test with the trained network."
    return (f'{first}\nOn {evaluation["total"]} held-out prompts, the network got '
            f'{evaluation["neural_correct"]} right and the arithmetic rules got {evaluation["rules_correct"]} right. '
            'Both scores include correct declines.\n'
            f'The network made {evaluation["neural_wrong"]} wrong suggestions and skipped '
            f'{evaluation["missed"]} solvable prompts. Try /neural combine 14 with 9.')


def predict(model, prompt):
    proposal = model.predict(prompt)
    rule, rule_value = _baseline(prompt)
    exact = arithmetic_answer(proposal.expression) if proposal.expression else None
    data = dict(prompt=prompt, expression=proposal.expression, value=exact["value"] if exact else "",
                score=round(proposal.score, 6) if proposal.score is not None else None,
                reason=proposal.reason, rule_expression=rule, rule_value=rule_value)
    baseline = f"Arithmetic rules alone read {rule} = {rule_value}." if rule else "Arithmetic rules alone found no calculation."
    if not exact:
        message = {
            "other": "This looks like a request outside the six supported calculations.",
            "low_score": "The network’s strongest score was below 70%.",
            "unknown_word": "The wording includes a word outside the training vocabulary.",
            "format": "Use one short English phrase with exactly two whole numbers of up to six digits, separated by spaces.",
        }[proposal.reason]
        return f"I skipped the prediction. {message}\n{baseline}", data
    return (f'The network suggests {proposal.expression}. The calculator gives {exact["value"]}.\n'
            f'{baseline}\nCheck the operation and order before relying on the result.'), data


def _progress(report):
    practice, fresh = report["development"], report["evaluation"]
    count = sum(r["added"] for r in report["rounds"])
    rounds = len(report["rounds"])
    verdict = "Hold" if report["decision"] == "hold" else "Eligible for review"
    lines = [
        f'I generated {count} corrective examples in {rounds} rounds. Practice went from '
        f'{practice["before"]}/{practice["total"]} to {practice["after"]}/{practice["total"]}.',
        f'On {fresh["total"]} separate questions, the original got {fresh["original"]["correct"]} right '
        f'and the candidate got {fresh["candidate"]["correct"]} right, including correct declines.',
        f'{verdict}. {report["reasons"][0]} Version 1 stays in use.',
    ]
    for row in fresh["rows"]:
        if row["candidate"] and not row["candidate_ok"] and row["candidate"] != row["original"]:
            expected = f'expected {row["expected"]}' if row["expected"] else "expected a decline"
            lines.append(f'“{row["prompt"]}” → {row["candidate"]} ({expected}).')
            break
    return "\n".join(lines)


def _compare(original, candidate, prompt):
    def side(model):
        _, suggestion = predict(model, prompt)
        return {field: suggestion[field] for field in ("expression", "value", "score", "reason")}

    def display(item):
        return f'{item["expression"]} → {item["value"]}' if item["expression"] else "Declined"

    old, new = side(original), side(candidate)
    return (f'Original · {display(old)}\nCandidate · {display(new)}\n'
            'These are experimental readings. Check the operation and order.',
            dict(original=old, candidate=new, prompt=prompt))


def checked_answer(model, prompt):
    """Only evaluate a confirmed expression. Declines expose no raw guesses."""
    check = intent.verify(model, prompt)
    value = ""
    if check.expression:
        value = arithmetic_answer(check.expression)["value"]
        answer = f"{check.expression} = {value}\n{check.explanation}"
    else:
        answer = f"I declined to calculate. {check.explanation}"
    detail = dict(prompt=prompt, expression=check.expression, value=value, reason=check.reason,
                  explanation=check.explanation)
    return answer, detail


def _intent_summary(report):
    test = report["evaluation"]
    checked = test["verified"]
    changes = test["vetoes"]
    verdict = "Hold." if report["decision"] == "hold" else "Eligible for review."
    return (f'On {test["total"]} separate requests, version 1 got {test["original"]["correct"]} right, '
            f'the previous candidate {test["previous"]["correct"]}, and the new network {test["raw"]["correct"]}. '
            f'After checking, it got {checked["correct"]} right, including correct declines.\n'
            f'The check blocked {changes["prevented"]} wrong suggestions and {changes["lost"]} correct ones. '
            f'{checked["wrong"]} wrong suggestions passed.\n'
            f'{verdict} Version 1 stays in use.')


def _adapt_summary(report):
    e, d = report["evaluation"], report["development"]
    verdict = "Eligible for review." if report["decision"] == "eligible" else "Hold."
    return (f'I recovered {d["recovered"]} of {d["blocked"]} previously blocked calculations in practice.\n'
            f'On {e["total"]} fresh requests, the strict check got {e["strict"]["correct"]} right and '
            f'the adaptive check got {e["adaptive"]["correct"]} right, including correct decisions to withhold '
            f'a calculation. I asked {e["clarifications"]} clarification questions. '
            'Selections do not count toward the score.\n'
            f'{verdict} Version 1 stays in use.')


def _learning_summary(report):
    e = report["evaluation"]
    diagnoses = report["diagnoses"]
    counts = {k: sum(d["kind"] == k for d in diagnoses) for k in uncertainty.KINDS}
    fixed = sum(report["development"]["fixed"].values())
    checked = e["candidate"]
    verdict = "Eligible for review." if report["decision"] == "eligible" else "Hold."
    return (f'Of {len(diagnoses)} missed calculations, the previous network skipped {counts["missing"]}, '
            f'misread {counts["misread"]}, and had {counts["blocked"]} correct proposals blocked.\n'
            f'I generated {len(uncertainty.examples(diagnoses))} lessons and corrected {fixed} practice misses.\n'
            f'On {e["total"]} fresh requests the previous check got {e["baseline"]["correct"]} right '
            f'and the new candidate got {checked["correct"]} right, including correct declines. '
            f'It skipped {checked["missed"]} calculations and offered {checked["wrong"]} wrong ones.\n'
            f'{verdict} Version 1 stays in use.')


def _adaptive_reply(prompt, result, status):
    """Options are expressions only. Do not compute their values until chosen."""
    value = ""
    if result.choices:
        first, second = result.choices
        answer = (f"{result.explanation}\n1. {first}\n2. {second}\n"
                  "Reply with /neural choose: 1 or /neural choose: 2. To stop, send /neural choose: cancel.")
    elif result.expression:
        value = arithmetic_answer(result.expression)["value"]
        answer = f"{result.expression} = {value}\n{result.explanation}"
    else:
        answer = result.explanation
    return answer, dict(status=status, prompt=prompt, expression=result.expression, value=value,
                        explanation=result.explanation, reason=result.reason, choices=list(result.choices))


def adaptive_answer(model, prompt, *, checker=adapt.check):
    result = checker(model, prompt)
    return _adaptive_reply(prompt, result, "clarify" if result.choices else "checked")


def _choose(model, selection, history):
    # Only a direct reply to a matching question can resolve a choice. Rebuild
    # from the user text. No answer, number or expression is parsed from an
    # assistant message and there is no shared pending-conversation state.
    if (selection in ("1", "2", "cancel") and len(history) >= 2 and
            history[-2]["role"] == "user" and history[-1]["role"] == "assistant"):
        arg = command(history[-2]["content"]) or ""
        # Both modes use the same wording-only choice generator before
        # any network-specific recovery. Recheck it with the parent.
        if arg.lower().startswith(("adapt:", "learn:")):
            prompt = arg.partition(":")[2].strip()
            reading = adapt.check(model, prompt)
            if reading.choices and history[-1]["content"] == _adaptive_reply(prompt, reading, "clarify")[0]:
                if selection == "cancel":
                    return _adaptive_reply("", adapt.Reading("", "cancelled", "Cancelled. I left both choices uncomputed."),
                                           "cancelled")
                expr = reading.choices[int(selection) - 1]
                return _adaptive_reply(prompt, adapt.Reading(expr, "choice",
                                       f"You selected option {selection}. I used that expression."), "resolved")
    return _adaptive_reply("", adapt.Reading("", "no_choice",
                           "No matching choice is open. Send the request again with /neural adapt: and choose 1 or 2."),
                           "no_choice")


class Lab:
    """Cache deterministic models trained only on built-in material."""
    def __init__(self):
        self._lock = Lock()
        self._trained = self._candidate = self._intent = self._learning = None

    def run(self, messages):
        # Multiple HTTP conversations can share this deterministic cache.
        # A simultaneous reset must not clear a model while it is in use.
        with self._lock:
            return self._run(messages)

    def _run(self, messages):
        arg = command(messages[-1]["content"])
        action = arg.lower()
        active, ready = _state(messages[:-1])
        if action in ("", "help"):
            return _HELP, dict(action="help", status="help", active=active, candidate_ready=ready)
        if action in ("train", "reset"):
            self._trained = self._candidate = self._intent = self._learning = None
            ready = False
        if action == "reset":
            return ("The neural experiment is off in this chat. Send /neural train to start again.",
                    dict(action="reset", status="reset", active=False, candidate_ready=False))
        # A colon separates the experiment from ordinary prediction text
        # such as “Compare 55 and 91.”, which still belongs to version 1.
        if action == "compare" or action.startswith("compare:"):
            action = "compare"
        elif action == "verify" or action.startswith("verify:"):
            action = "verify"
        elif action == "adapt" or action.startswith("adapt:"):
            action = "adapt"
        elif action == "learn" or action.startswith("learn:"):
            action = "learn"
        elif action.startswith("choose:"):
            action = "choose"
        elif action not in ("train", "test", "improve"):
            action = "predict"
        if action != "train" and not active:
            return ("Train the network in this chat first. Send /neural train to use only built-in examples.",
                    dict(action=action, status="needs_training", active=False, candidate_ready=False))
        if action == "compare" and not ready:
            return ("Send /neural improve to build a separate candidate in this chat first.",
                    dict(action=action, status="needs_improvement", active=True, candidate_ready=False))

        # Reconstruct from the same fixed seed after a restart or another
        # chat clearing the cache. Never accept client weights or grades.
        if self._trained is None:
            self._trained = neural.fit(neural_examples.examples())
        model, training = self._trained
        if action in ("improve", "compare", "verify", "adapt", "learn", "choose"):
            if self._candidate is None:
                self._candidate = successor.build(model)
            if action in ("verify", "adapt", "learn", "choose"):
                if self._intent is None:
                    self._intent = intent.train(self._candidate)
                raw, summary = self._intent
                if action in ("adapt", "learn", "choose"):
                    arg_value = arg.partition(":")[2].strip()
                    if action == "choose":
                        answer, detail = _choose(raw, arg_value.lower(), messages[:-1])
                    elif action == "learn":
                        if self._learning is None:
                            self._learning = uncertainty.train(self._candidate, raw)
                        if ":" in arg:
                            answer, detail = adaptive_answer(self._learning.model, arg_value, checker=uncertainty.check)
                        else:
                            report = uncertainty_review.review(self._candidate, raw, self._learning)
                            answer, detail = _learning_summary(report), dict(status="evaluated", **report)
                    elif ":" in arg:
                        answer, detail = adaptive_answer(raw, arg_value)
                    else:
                        report = adapt_review.review(self._candidate, raw)
                        answer, detail = _adapt_summary(report), dict(status="evaluated", **report)
                    return answer, dict(action=action, active=True, candidate_ready=ready, **detail)
                if ":" in arg:
                    answer, detail = checked_answer(raw, arg.partition(":")[2].strip())
                    return answer, dict(action=action, status="checked", active=True, candidate_ready=ready, **detail)
                report = intent_review.review(model, self._candidate, raw, summary)
                return (_intent_summary(report), dict(action=action, status="verified", active=True,
                                                      candidate_ready=ready, **report))
            if action == "improve":
                report = successor_review.review(model, self._candidate)
                return (_progress(report), dict(action=action, status="evaluated", active=True,
                                                 candidate_ready=True, **report))
            prompt = arg.partition(":")[2].strip() or "From 156 subtract 81."
            answer, detail = _compare(model, self._candidate.model, prompt)
            return answer, dict(action=action, status="compared", active=True, candidate_ready=True, **detail)
        if action in ("train", "test"):
            evaluation = evaluate(model)
            return (_comparison(training, evaluation, action),
                    dict(action=action, status="trained" if action == "train" else "tested", active=True,
                         candidate_ready=ready, training=training.copy(), evaluation=evaluation))
        answer, detail = predict(model, arg)
        return answer, dict(action="predict", status="suggested" if detail["expression"] else "abstained",
                            active=True, candidate_ready=ready, **detail)
