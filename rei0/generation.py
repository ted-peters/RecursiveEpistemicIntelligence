"""Grounded English for Independent mode. Keep bare answers unchanged.

A presentation request never asserts a new fact or trains a rule. Resolve a
question with the existing readers, select fields from their structured
result, and realize only the requested information. Replay is bounded by the
chat limit. No model, response-text extraction or durable state is involved.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import generation_math, generation_memory, language, language_chat, neural_chat


_SENTENCE = re.compile(r"(?:put (?:that|it|the answer) (?:in|into) (?:a |one )?(?:full )?sentence|"
                       r"say (?:that|it) in (?:a |one )?sentence|/say)[.!?]?", re.I)
_EXPLAIN = re.compile(r"(?:explain (?:that|it|your answer|the answer|your reasoning)|"
                      r"how did you (?:get|calculate|work out) (?:that|that answer|the answer)|"
                      r"show (?:your|the) work|/explain)[.!?]?", re.I)
_DIRECT = re.compile(r"/(say|explain) +(.+)", re.I)
_SUMMARY = re.compile(r"(?:summari[sz]e|give me a summary of) (the|my|our) ([a-z]+(?:[ -][a-z]+){0,2})[.!?]?", re.I)
_STYLES = ("sentence", "explain")


@dataclass(frozen=True)
class Request:
    style: str
    query: str = ""
    topic: str = ""


@dataclass
class Generated:
    text: str
    status: str
    detail: dict | None = None
    options: tuple = ()


def request(text):
    if _SENTENCE.fullmatch(text):
        return Request("sentence")
    if _EXPLAIN.fullmatch(text):
        return Request("explain")
    if match := _DIRECT.fullmatch(text):
        return Request("sentence" if match[1].lower() == "say" else "explain", match[2].strip())
    if match := _SUMMARY.fullmatch(text):
        return Request("sentence", topic=f"{match[1]} {match[2]}".lower())


def _summary(topic, history, rules):
    article, name = topic.split(" ", 1)
    if name in ("project team", "team", "project"):
        subject = "team" if name == "team" else "project"
        return f"Who leads {article} {subject} and where is their office?", None
    if re.fullmatch(language._EVENT, name):
        return f"When and where is {topic}?", None
    # Apply a vocabulary lesson to the event noun only. A whole-question
    # paraphrase or an unrelated record must not broaden the scope.
    probe = dict(role="user", content=f"When is {topic}?")
    reading = language_chat.prepare(history + [probe], rules)
    detail = reading.audit
    rule = detail.get("rule", {})
    if (detail.get("action") == "applied" and rule["kind"] == "word" and rule["phrase"] == name
            and re.fullmatch(language._EVENT, rule["meaning"])):
        query = f"When and where is {article} {rule['meaning']}?"
        return query, dict(detail, interpretation=query.lower())
    return "", None


def _numbers(turns):
    items = list(map(str, turns))
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _explain_sources(detail):
    turns = detail["source_turns"]
    sources = []
    if detail["saved_sources"]:
        sources.append("your saved facts")
    if turns:
        sources.append(("message " if len(turns) == 1 else "messages ") + _numbers(turns))
    lines = []
    if sources and detail["kind"] != "schedule":
        lines.append("This follows from " + " and ".join(sources) + ".")
    if "interpretation" in detail:
        examples = detail["example_turns"]
        if examples:
            where = ("message " if len(examples) == 1 else "messages ") + _numbers(examples)
            origin = "the wording you taught in " + where
        else:
            origin = "your saved wording"
        phrase = detail["interpretation"]
        if detail.get("subject"):
            lines.append(f'I took “{detail["subject"]}” to mean “{detail["event"]}” based on {origin}.')
        else:
            lines.append(f'I read the request as “{phrase}” using {origin}.')
    return " ".join(lines)


def _operand_sources(audit, messages, solve, ignored):
    """Follow confirmed operands back to their user questions, once per result."""
    sources, pending = {len(messages)}, [audit.get("calculation", {})]
    while pending:
        calc = pending.pop()
        if not isinstance(calc, dict):
            return None
        if "request_turn" in calc:
            sources.add(calc["request_turn"])
        for answer in calc.get("source_answer_turns", []) or [calc.get("source_answer_turn")]:
            if answer is None or answer - 1 in sources:
                continue
            if not 1 < answer < len(messages) or messages[answer - 1]["role"] != "assistant":
                return None
            prior = solve(messages[:answer - 1], ignored)
            if (prior["audit"]["execution_mode"] != "local_arithmetic" or
                    prior["answer"].casefold().removesuffix(".") !=
                    messages[answer - 1]["content"].casefold().removesuffix(".")):
                return None
            sources.add(answer - 1)
            pending.append(prior["audit"]["calculation"])
    return sorted(sources)


def _realize(audit, messages, style, learned, operand_sources):
    turn = len(messages)
    explain = style == "explain"
    lesson = learned or audit.get("language", {})
    rule = lesson.get("rule", {})
    subject = None
    if rule.get("kind") == "word" and re.fullmatch(language._EVENT, rule["meaning"]):
        subject = rule["phrase"]
    result = generation_math.render(audit, explain, operand_sources)
    if not result:
        result = generation_memory.render(audit.get("conversation_memory"), explain=explain, subject=subject)
    if not result:
        return None
    text = result.pop("text")
    detail = dict(result, style=style, request_turn=turn, example_turns=[], saved_wording=False)
    if subject:
        detail.update(subject=subject, event=rule["meaning"])
    if lesson.get("action") == "applied":
        detail.update(interpretation=lesson["interpretation"], example_turns=lesson["example_turns"],
                      saved_wording=lesson["source"] == "saved")
    if (not detail["source_turns"] and not detail["saved_sources"]) or any(
            type(n) is not int or n < 1 or n > turn or messages[n - 1]["role"] != "user"
            for n in detail["source_turns"] + detail["example_turns"]):
        return None
    if explain:
        explanation = _explain_sources(detail)
        # A clarification belongs at the end, where the user can answer it.
        if explanation and text.endswith("?") and ". " in text:
            main, followup = text.rsplit(". ", 1)
            text = f"{main}. {explanation} {followup}"
        elif explanation:
            text = f"{text} {explanation}"
    if len(text) > 3000:
        return None
    return Generated(text, audit["independent"]["status"], detail)


def _forms(response, messages, learned, solve, ignored):
    audit = response["audit"]
    if audit["execution_mode"] not in ("local_memory", "local_arithmetic"):
        return {}
    sources = None
    if audit["execution_mode"] == "local_arithmetic":
        sources = _operand_sources(audit, messages, solve, ignored)
        if not sources:
            return {}
    return {style: form for style in _STYLES if (form := _realize(audit, messages, style, learned, sources))}


def _gap(known=False):
    if known:
        return Generated("I need a current, unambiguous result to put into words. Please check the facts "
                         "or ask the question again.", "needs_input")
    return Generated("I can put a supported lookup or calculation into words. Try “/say 17 + 28” "
                     "or supply a meeting time and ask “Summarize the meeting.”", "unsupported")


def _followup_gap():
    return Generated("I couldn’t confirm a supported answer immediately before this request. "
                     "Ask the question again or use /explain followed by the question.", "needs_input")


def respond(messages, rules, solve):
    """Verify the original result once for each adjacent series of rewrites.

    For later local lookups, replay a verified direct question at its actual
    position. Skip follow-ups without shifting any message references. Use
    the exact submitted transcript for /origin and for normal untouched chats.
    """
    if messages[-1]["content"].split()[0].casefold() == "/origin":
        return solve(messages, ())
    commands = [request(m["content"]) if m["role"] == "user" else None for m in messages]
    history, ignored, forms = list(messages), set(), {}
    for index, command in enumerate(commands):
        if history[index]["role"] != "user":
            continue
        last = index + 1 == len(messages)
        paired = not last and history[index + 1]["role"] == "assistant"
        if not last and (language_chat.practice_target(history[index]["content"]) is not None
                         or neural_chat.command(history[index]["content"]) is not None):
            # Experiments cannot supply a user fact, calculation or source for a rewrite.
            ignored.add(index + 1)
            if paired:
                ignored.add(index + 2)
            forms = {}
            continue
        following = commands[index + 2] if paired and index + 2 < len(messages) else None
        if command is None and not last and not (following and not following.query and not following.topic):
            forms = {}
            continue

        original = messages[index]["content"]
        query, lesson = original, None
        follow = command and not command.query and not command.topic
        response = None
        if follow:
            if index < 2 or history[index - 1]["role"] != "assistant" or history[index - 2]["role"] != "user":
                forms = {}
        else:
            if command:
                query = command.query
                if command.topic:
                    query, lesson = _summary(command.topic, history[:index], rules)
                # Commands cannot be nested or used to submit lessons or facts.
                if (query.startswith("/") or language_chat.is_lesson(query)
                        or re.search(r"[.?!] +[A-Za-z]", query)):
                    query = ""
            forms = {}
            if query:
                context = history[:index] + [dict(role="user", content=query)]
                response = solve(context, ignored)
                operation = response["audit"].get("conversation_memory", {}).get("operation")
                if not command or operation not in ("remember", "learn", "correct", "change", "withdraw"):
                    forms = _forms(response, context, lesson, solve, ignored)
        if not command:
            if last:
                if forms:
                    response["audit"]["generation_options"] = list(forms)
                return response
            if not paired or response["answer"] != history[index + 1]["content"]:
                forms = {}
            continue

        form = forms.get(command.style)
        if last:
            if not form:
                if follow:
                    return _followup_gap()
                missing = response is not None and response["audit"]["independent"]["status"] == "needs_input"
                if missing and command.topic and query.startswith("When and where"):
                    return Generated(f"I need confirmed details before I can summarize {command.topic}. "
                                     f"When and where is {command.topic}?", "needs_input")
                return _gap(missing)
            form.options = tuple(style for style in forms if style != command.style)
            return form
        verified = paired and form and form.text == history[index + 1]["content"]
        if not verified:
            forms = {}
        if verified and not follow:
            history[index] = dict(role="user", content=query)
            history[index + 1] = dict(role="assistant", content=response["answer"])
        else:
            ignored.add(index + 1)
            if paired:
                ignored.add(index + 2)
