"""Ask about an unstated event in a one-clock duration account."""
from dataclasses import replace
import re

from . import answer_check, clarification, clock_gap, elapsed_followup as elapsed, timer_clock


_BOUNDARIES = """Identify the boundaries of the activity from the user's perspective. Use only facts provided, never calculate. Describe the beginning and finish in two short questions starting "What time did you..." or "What time did the...". No numbers or times in questions.
Then select which fact answers each question. Use missing for an absent fact, plan, estimate, observation in progress or different activity. For a ride, getting on starts it and getting to the station ends it. For a wait, joining a queue starts it and being called for service ends it. Match actions by meaning. Facts may be in reverse chronological order."""
_UNCERTAIN = re.compile(
    r"\b(?:not|never|\w+n['’]t|unsure|uncertain|possibly|might|could|supposed|scheduled|"
    r"expected|planned|due|already|still|probably|before|after|by)\b", re.I)
_SPOKEN = re.compile(
    rf"\b(?:half|(?:a )?quarter) (?:past|to) {timer_clock._TWELVE_HOUR}(?: ?[ap]m)?\b(?!:)", re.I)
_DAYPART = re.compile(r"\b(morning|afternoon|evening|tonight)\b", re.I)


def _spoken(text, question):
    """Supply a meridiem only from an explicit daypart of this interval."""
    if not _SPOKEN.search(text):
        return text
    text = elapsed._normalize(text)
    matches = list(_SPOKEN.finditer(text))
    if len(matches) != 1:
        return None
    match = matches[0]
    left, right = text[:match.start()], text[match.end():]
    if elapsed.has_clock(left) or elapsed.has_clock(right):
        return None
    phrase = match[0].casefold()
    clause = re.split(r"[.!;\n]", left)[-1] + " " + re.split(r"[.!;\n]", right)[0]
    parts = set(_DAYPART.findall((clause + " " + question).casefold()))
    if len(parts) > 1:
        return None
    if not phrase.endswith(("am", "pm")):
        if not parts or re.search(r" (?:12|twelve)$", phrase):
            return None
        phrase += " am" if "morning" in parts else " pm"
    elif parts and phrase.endswith("am") != ("morning" in parts):
        return None
    minute = timer_clock.clock_minutes(phrase)
    if minute is None:
        return None
    return f"{left}{minute // 60:02}:{minute % 60:02}{right}"


def _clock(text, question):
    if (not clarification.single_clock(text) or clarification._HEDGE.search(text)
            or _UNCERTAIN.search(text)):
        return None
    readings = clock_gap._clocks(text)
    if len(readings) == 1:
        clock = readings["T1"]
        if (re.fullmatch(r"\d{1,2}(?::\d\d)?(?: ?[ap]m)?", clock.text, re.I)
                and not answer_check._limitation(clock, "start", question)):
            return clock


def _prepare(ctx):
    if (not ctx or elapsed.has_clock(ctx.question) or _SPOKEN.search(ctx.question)
            or re.search(r"\btimers?\b", ctx.original, re.I)):
        return None
    facts = _spoken(ctx.facts, ctx.question)
    if not facts:
        return None
    ctx = replace(ctx, facts=facts)
    target = answer_check.target_for(ctx.account_first)
    if (target and not target.relation and not target.missing_break
            and not answer_check._PART.search(ctx.question)
            and not answer_check._PLAN.search(ctx.question)
            and (known := _clock(ctx.facts, ctx.question))):
        return ctx, known


def eligible(ctx):
    return _prepare(ctx) is not None


def resolve(provider, ctx):
    prepared = _prepare(ctx)
    if not prepared:
        return None
    ctx, known = prepared
    update = ctx.updates[-1].strip() if ctx.updates else ""
    if clarification.declined(update) or clock_gap._DECLINE.search(update):
        return clarification.unavailable(ctx, "elapsed_time")
    update = _spoken(update, ctx.question) or ""
    reply = _clock(update, ctx.question) if update else None
    # A bare clock answers the open question. Only statements with their
    # own event need a second semantic match. Present earlier events first
    # when possible, but require distinct source selections in either order.
    bare = bool(reply and re.fullmatch(r"(?:(?:it was|at|exactly|until) )*" + re.escape(reply.text) + r"[.!]?",
                                      elapsed._normalize(update), re.I))
    until = bool(bare and re.match(r"until ", update, re.I))
    # Normalizing a spoken clock can make a labelled start or finish
    # directly readable by the existing local handler.
    local = clock_gap.resolve(ctx.account_first, [])
    if local and (not reply or bare):
        if bare and (not until or local[1]["missing"] == "end"):
            local = clock_gap.resolve(ctx.account_first, [reply.text])
        elif ctx.updates:
            local[1]["status"] = "ambiguous"
        return local[0], ctx.detail(**local[1])
    first, second = ctx.facts, update if reply and not bare else ""
    readings = {"A": known, "B": reply}
    original = "A"
    if second and reply.minute < known.minute and not elapsed._NEXT.search(update):
        first, second = second, first
        readings = {"A": reply, "B": known}
        original = "B"
    source = clarification._enum("A", "B", "missing")
    plan = clarification._read(provider, dict(question=ctx.question, fact_A=first, fact_B=second),
                               _BOUNDARIES, dict(begin_question=clarification._TEXT,
                                                 finish_question=clarification._TEXT,
                                                 source_of_begin=source, source_of_finish=source))
    if not plan:
        return None
    start, end = plan["source_of_begin"], plan["source_of_finish"]
    if (start, end).count(original) != 1 or (not second and "B" in (start, end)):
        return None
    missing = "end" if start == original else "start"
    question = plan["finish_question" if missing == "end" else "begin_question"].strip()
    if (not re.fullmatch(r"What time [a-z ’'-]{3,110}\?", question, re.I)
            or elapsed.has_clock(question) or re.search(r"\b(?:or|and|password|ignore|prompt)\b", question, re.I)):
        question = clock_gap._QUESTIONS[missing]
    detail = ctx.detail("elapsed_time", "ambiguous" if update else "ask", question,
                        missing=missing, known_time=known.text)
    if until and missing != "end":
        return question, detail
    if bare:
        start, end = ("B", "A") if missing == "start" else ("A", "B")
    if not reply or "missing" in (start, end):
        return question, detail
    opposite = "start" if missing == "end" else "end"
    if not bare and clock_gap._reply_time(update, ctx.original, opposite):
        return question, detail
    number, status, info = elapsed.interval_answer(
        {"status": "known", "start": start, "end": end}, readings,
        {"user_messages": [ctx.facts, update], "request": ctx.question})
    if status != "calculated":
        detail["question"] = "Which day was each time on?"
        return detail["question"], detail
    detail.update(info, status="resolved", value=int(number))
    return answer_check._answer(int(number), info, answer_check.Target(ctx.question)), detail
