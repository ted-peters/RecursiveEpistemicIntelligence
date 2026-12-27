"""Keep an earlier observation separate from an explicitly replaced staff.

A complete change of personnel preserves headcount only if the account
establishes that size. It never transfers knowledge. Accept a closed account
with one change and, optionally, an independent observation of the new people.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from . import compound_time, group_knowledge as g, linked_knowledge as linked
from . import standing_rosters as staff, subgroup_limits as limits
from .compound_roles import _singular
from .local_ai_router import source_clauses
from .roster_counts import _NAME, _WORD


_TARGET = re.compile(rf"(?P<label>{_NAME}) among the (?P<cohort>current|original|former|incoming|replacement) "
                     rf"(?P<role>{_NAME})")
_TIME = (rf"(?:at (?:{limits._CLOCK}|noon) on {limits._DAY}(?: morning| afternoon| evening)?|"
         rf"at {limits._CLOCK} (?:this|that|in the) (?:morning|afternoon|evening)|"
         rf"on {limits._DAY} (?:morning|afternoon|evening)|{limits._TIME})")
_TIMED = re.compile(rf"({_TIME}) (that .+)")
_OBSERVATION = re.compile(
    rf"(?:(?P<when>{_TIME}), )?exactly (?P<count>\d{{1,6}}) of the (?P<size>\d{{1,6}}) "
    rf"(?P<who>{_NAME}(?: {_WORD})?(?: (?:in|on) the (?:larger|smaller) {_WORD})?) "
    r"(?P<verb>knew|did not know|didn['’]t know) (?P<topic>.+)")
_FRONT_COUNT = re.compile(rf"of the (\d{{1,6}}) ((?:current|incoming|replacement|new) {_NAME}), "
                          r"exactly (\d{1,6}) (.+)")
_CLOCK = re.compile(rf"at (noon|{limits._CLOCK})(?: on ({limits._DAY})| (?:that|in the|this) (morning|afternoon|evening))?")
_HOURS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _time_and_topic(when, topic, *, direct=False):
    # Prefer the complete dated phrase so "that morning on Friday" cannot
    # become the start of the proposition following a shorter clock time.
    if match := (direct and compound_time.TIMED.fullmatch(topic)) or _TIMED.fullmatch(topic):
        if when:
            return None, None
        when, topic = match.groups()
    if not when or not topic.startswith("that ") or linked._MIXED_TOPIC.search(topic):
        return None, None
    return re.sub(r" that (morning|afternoon|evening)$", r" in the \1", when), topic


def _clock(text):
    """Return minutes, date and clock convention only for comparable times."""
    if text == "at midday":
        text = "at noon"
    text = re.sub(r"(?<=\d) ?([ap])m$", r" \1.m.", text)
    if not (match := _CLOCK.fullmatch(text)):
        return None
    clock, day, period = match.groups()
    if clock == "noon":
        return (720, day, "day") if not period else None
    value, _, suffix = clock.partition(" ")
    hours, _, minutes = value.partition(":")
    hour = int(hours) if hours.isdigit() else _HOURS.index(hours)
    if suffix and period:
        return None
    half = suffix or period
    if half:
        hour = hour % 12 + (0 if half in ("morning", "a.m.") else 12)
    return 60 * hour + int(minutes or 0), day, "day" if half else "unspecified"


def _later(before, after):
    if before in ("at dawn", "at sunrise", "at daybreak") and after in ("at noon", "at midday", "at sunset"):
        return True
    day = re.search(rf"\bon ({limits._DAY})(?: morning| afternoon| evening)?$", before)
    if day and after == "on " + _DAYS[(_DAYS.index(day[1]) + 1) % 7]:
        return True
    if before.startswith("on ") and before.endswith(" morning"):
        day = before.removesuffix("morning")
        return after in (day + "afternoon", day + "evening")
    a, b = _clock(before), _clock(after)
    if not a or not b or a[1] != b[1]:
        return False
    if a[2] != b[2]:
        # A bare hour is ambiguous across noon unless the weekday and order
        # in the account anchor a morning observation and a noon turnover.
        return bool(a[1] and a[2] == "unspecified" and b[0] == 720 and a[0] < 720)
    return a[0] < b[0]


def _change_body(line, when):
    clock = _clock(when)
    morning = (clock and clock[2] == "day" and clock[0] < 720)
    if (morning or when in ("at dawn", "at daybreak", "at sunrise")) and line.startswith("later that morning, "):
        return line.removeprefix("later that morning, ")
    anchor = re.sub(r"^(?:at|on|during) ", "", when)
    if anchor.startswith("the start of the "):
        anchor = rf"(?:{re.escape(anchor)}|{re.escape(anchor.removeprefix('the start of '))})"
    else:
        anchor = re.escape(anchor)
    interval = rf"(?:an hour|one (?:hour|day)|(?:two|three|four|[1-9]\d?) (?:hours|minutes|days))"
    prefix = (rf"(?:(?:just |immediately |{interval} |shortly )?after (?:{anchor}|that)|"
              r"afterwards?|since then|later(?: (?:that|the same) day)?|"
              rf"{interval} later|the (?:next|following) (?:day|morning|afternoon|evening))")
    if m := re.fullmatch(rf"{prefix},? (.+)", line):
        return m[1]
    if m := re.fullmatch(rf"({_TIME}),? (.+)", line):
        if _later(when, m[1]):
            return m[2]


def _staffing(lines, who, role, size):
    """Check the employer, the two jobs if present, and the observed role."""
    if len(lines) not in (1, 2) or any(limits._RESTRICTED.search(line) for line in lines):
        return None
    head = role.split()[-1]
    kind = staff._separation(lines[1], head) if len(lines) == 2 else None
    teaching = (len(lines) == 2 and who == role and head in ("teachers", "instructors", "coaches")
                and re.fullmatch(rf"no {_singular(head)} (?:teaches|coaches) both (?:sports|courses|subjects)", lines[1]))
    if teaching:
        kind = "group"
    if len(lines) == 2 and not kind:
        return None
    place = staff._LOCATED.fullmatch(lines[0])
    text = place["rest"] if place else lines[0]
    entries = staff._staff(text, None, kind)
    if not entries or len(entries) != len(lines) or len({owner for owner, _ in entries}) != 1:
        return None
    owner = entries[0][0]
    if place:
        owner = place["place"]
        if entries[0][0] != "there" or staff._SCOPE.search(owner) or staff._TIME_OR_CHANGE.search(owner):
            return None
    if owner == "there" or any(group.name for _, group in entries):
        return None
    totals = {group.people: group.size for _, group in entries}
    if len(totals) != len(entries) or totals.get(role) != size:
        return None
    if teaching and not all(job.endswith(" " + head) for job in totals):
        return None
    if len(totals) == 2:
        a, b = totals
        if a.endswith(" " + b) or b.endswith(" " + a):
            return None
    if who not in (role, "original " + role):
        relative = re.fullmatch(rf"{head} (?:on|in) the (larger|smaller) ({_WORD})", who)
        if (not relative or kind not in ("group", relative[2]) or len(set(totals.values())) != 2
                or any(not job.endswith(" " + head) for job in totals)):
            return None
        if (max if relative[1] == "larger" else min)(totals.values()) != size:
            return None
    return owner, totals


def _replaced(changes, when, owner, role, size):
    """Match the whole transition, including the counts on both sides."""
    if not changes or not (body := _change_body(changes[0], when)):
        return False
    if len(changes) == 2 and changes[1] in ("no one stayed on", "nobody stayed on", "none stayed on"):
        return bool(re.fullmatch(rf"a (?:different|new) crew of {size} {role} took over from the original crew", body))
    if len(changes) != 1:
        return False
    employer = re.sub(r"^(?:a|an|the) ", "", owner)
    names = {employer, employer.split()[-1]}
    if employer == "newspaper":
        names.add("paper")
    subjects = "|".join(map(re.escape, sorted(names)))
    subject = rf"(?:the (?:{subjects})|{re.escape(owner)}|it)"
    job, head = re.escape(role), re.escape(role.split()[-1])
    singular = re.escape(_singular(role))
    # A title can name the team directly, or by the corresponding activity.
    name = role.rpartition(" ")[0]
    activities = {name} if name else set()
    if head.endswith("ers"):
        activities.add((name + " " + head[:-3] + "ing").strip())
    units = [rf"(?:team|crew|staff|group) of (?:{size} )?{job}"]
    units.extend(rf"{re.escape(n)} (?:team|crew|staff|group)" for n in sorted(activities))
    unit = "(?:" + "|".join(units) + ")"
    outgoing = rf"(?:(?:original|existing) )?{job}"
    everyone = (rf"(?:all (?:the |its )?(?:{size} (?:of the )?)?{outgoing}|(?:the |its )?entire {unit}|"
                rf"every one of the (?:{size} )?{outgoing}|every (?:original )?{singular})")
    incoming = (rf"{size} (?:entirely |completely )?(?:new|different|other|replacement) "
                rf"(?:people|hires|workers|employees|ones|{head}|{job})")
    maintain = (rf"(?:one for one|one-for-one|keeping the (?:team )?(?:size unchanged|the same size|same size)|"
                rf"leaving the total at {size})")
    # When the newcomers are the subject, require their full job title.
    arrivals = rf"(?:a (?:new|different) (?:team|crew|group) of {size} {job}|{size} (?:new|different) {job})"
    if re.fullmatch(rf"{arrivals} (?:replaced|took the places? of|took over from) {everyone}", body):
        return True
    if re.fullmatch(rf"{subject} (?:has )?replaced {everyone} with {incoming}(?:,? {maintain})?", body):
        return True
    if re.fullmatch(rf"{everyone} (?:were|was) replaced (?:by|with) {incoming}", body):
        return True
    if re.fullmatch(rf"{subject} (?:has )?replaced {everyone},? {maintain}", body):
        return True
    individual = rf"{subject} replaced every {singular} with a new hire"
    if re.fullmatch(rf"{individual}(?:,? (?:{maintain}|bringing in {incoming}))?", body):
        return True
    if re.fullmatch(rf"{subject} filled all {size} {singular} (?:positions|jobs) with new hires", body):
        return True
    return bool(re.fullmatch(rf"{subject} brought in {incoming} to replace {everyone}", body))


def _observation(line, when, topic):
    if front := _FRONT_COUNT.fullmatch(line):
        line = f"exactly {front[3]} of the {front[1]} {front[2]} {front[4]}"
    match = _OBSERVATION.fullmatch(line)
    if not match or _time_and_topic(match["when"], match["topic"]) != (when, topic):
        return None
    size, count = int(match["size"]), int(match["count"])
    if not size or count > size:
        return None
    return match["who"], size, size - count if g._negative(match["verb"]) else count


def _request(question, *, direct=False):
    """Read the requested cohort separately from a possible roster change."""
    if len(question) > 420 or "among " not in question.lower():
        return None
    prefix = ""
    if direct and (front := compound_time.FRONT.fullmatch(question)):
        prefix, question = front[1].lower(), front[2]
    query, opposite = linked._question(question)
    if not query or opposite or query["verb"].lower() != "know":
        return None
    group = (query["group"] or "").lower()
    employer = ""
    if direct and " at " in group:
        group, _, employer = group.rpartition(" at ")
        if not re.fullmatch(staff._OWNER, employer) or not linked._clean_label(employer):
            return None
    target = _TARGET.fullmatch(group)
    if not target:
        return None
    label, cohort, role = target.groups()
    head = g._head_time(query)
    if prefix and head:
        return None
    when, topic = _time_and_topic(prefix or head, query["topic"].lower(), direct=direct)
    whole = direct and label == "people" and when and compound_time.FULL.fullmatch(when)
    if (not linked._clean_label(label) or not linked._clean_label(role) or not role.endswith("s")
            or limits._RESTRICTED.search(label.removeprefix("temporary ") if direct else label)
            or linked._UNSAFE.search(label)
            or (label == "people" and not whole)
            or label in ("person", "employee", "employees", "worker", "workers",
                         "new hire", "new hires", "replacement", "replacements")
            or re.search(r"\b(?:of|for|from|on|in|at|to|among|original|current|former|replacement|"
                         r"incoming|newcomers?|newly)\b", label)):
        return None
    test = g._test(query["quant"])
    if not when or test.value is None or test.kind not in {"at least", "at most", "exactly", "more than", "fewer than"}:
        return None
    return label, cohort, role, when, topic, test, employer


def _roster_label(label, totals):
    """A named job can have its own size or be disjoint from the target."""
    title = label.removeprefix("new ")
    return (title in {"people", "workers", "employees", "staff", "members"}
            or any(title in (job, _singular(job), job.split()[-1], _singular(job.split()[-1]))
                   for job in totals))


def solve(facts, question):
    """Bound the selected subset only by evidence about its own cohort."""
    if len(facts) > 1800 or "exactly " not in facts.lower() or not (asked := _request(question)):
        return None
    label, cohort, role, when, topic, test, _ = asked
    clauses = source_clauses(facts)
    if not 3 <= len(clauses) <= 6 or any(not c.endswith(".") or "<quote>" in c for c in clauses):
        return None
    lines = [c[:-1].lower() for c in clauses]
    if any(linked._UNSAFE.search(s) for s in lines):
        return None
    index = 1 if _OBSERVATION.fullmatch(lines[1]) else 2
    original = _observation(lines[index], when, topic)
    if not original:
        return None
    who, size, old = original
    staffing = _staffing(lines[:index], who, role, size)
    if not staffing:
        return None
    owner, totals = staffing
    if _roster_label(label, totals):
        return None
    end, new = len(lines), None
    if incoming := _observation(lines[-1], when, topic):
        names = {p + role for p in ("current ", "incoming ", "replacement ", "new ")}
        if incoming[0] not in names or incoming[1] != size:
            return None
        end, new = end - 1, incoming[2]
    if not _replaced(lines[index+1:end], when, owner, role, size):
        return None
    return project(asked, owner, totals, old, new, clauses, index, end)


def project(request, owner, totals, old, new, clauses, index, end):
    """Use the entire roster as the outer bound when nobody counted the incoming group."""
    label, cohort, role, when, topic, test, _ = request
    size = totals[role]
    cohort = "original" if cohort in ("original", "former") else "current"
    known = old if cohort == "original" else new
    maximum = size if known is None else known
    decision = g.Bounds(size, 0, maximum).decide(test)
    population = asdict(linked.Population(size, role, organization=owner))
    detail = dict(population=population, totals=totals, cohort=cohort, time=when, topic=g._topic(topic),
                  selected=label, original_informed=old, current_informed=new, test=asdict(test),
                  target=dict(size=None, minimum=0, maximum=maximum), evidence=clauses[:index],
                  original_source=clauses[index], replacement=clauses[index+1:end],
                  current_source=clauses[end] if new is not None else None)
    return decision, detail
