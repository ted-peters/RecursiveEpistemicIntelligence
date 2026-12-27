"""Use a count that identifies its own staff, even outside a full roster proof.

A named observation supplies its own denominator. Other sentences must still
be accounted for. They can establish scope or veto a calculation, but never
supply an informed count for a different group.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from . import compound_time, group_knowledge as g, linked_knowledge as linked, roster_replacement as change
from . import roster_introductions, standing_rosters as staff, subgroup_limits as limits
from .compound_roles import _singular
from .local_ai_router import source_clauses
from .roster_counts import _NAME


_ROSTER = re.compile(
    rf"({staff._OWNER}) (?:had|employed|hired|(?:staffs|staffed) its ({_NAME}) with) (.+)")
_INITIAL_ROSTER = re.compile(
    rf"({staff._OWNER}) (?:(?:(?:originally|initially|once) )?(?:had|employed|hired)|"
    r"(?:started|began) (?:out )?with) (?:an? (?:original |initial )?(?:team|staff|crew|group) of )?"
    rf"(\d{{1,6}}) (?:original |initial )?({_NAME})(?: on (?:its |the )?(?:original |initial )?"
    r"(?:staff|roster|payroll))?")
_PREFIX = re.compile(rf"({change._TIME}), (.+)")
_FRONT = re.compile(r"(?:of|among) the ([^,]+), exactly (\d{1,6}) (.+)")
_COUNT = re.compile(r"exactly (\d{1,6}) of (?:the(?: (\d{1,6}))?|its) (.+?) "
                    r"(knew|did not know|didn['’]t know) (.+)")


def _restricted(text):
    # A profession can share a stem with a sampling method.
    return limits._RESTRICTED.search(re.sub(r"\bsurveyors\b", "workers", text))


def _observation(line, topic):
    """Read the full sentence and retain the exact subject, including employer."""
    prefix = None
    if m := _PREFIX.fullmatch(line) or compound_time.FRONT.fullmatch(line):
        prefix, line = m.groups()
    if front := _FRONT.fullmatch(line):
        line = f"exactly {front[2]} of the {front[1]} {front[3]}"
    m = _COUNT.fullmatch(line)
    if not m:
        return None
    observed, subject = change._time_and_topic(prefix, m[5], direct=True)
    if subject != topic:
        return None
    size, n = int(m[2]) if m[2] else None, int(m[1])
    if size is not None and (not size or n > size):
        return None
    return m[3], size, n, g._negative(m[4]), observed


def _separate(line, jobs, role):
    head = role.split()[-1]
    if staff._separation(line, head):
        return True
    if re.fullmatch(r"(?:no one|nobody) (?:held|worked in|served in) both (?:roles|jobs|positions)", line):
        return True
    if re.fullmatch(r"the (?:two )?(?:groups|crews|teams|roles) (?:were disjoint|had no members in common|did not overlap)", line):
        return True
    if len(jobs) == 2:
        for a, b in (jobs, jobs[::-1]):
            if line == f"none of the {a} worked as {b}" or re.fullmatch(
                    rf"no {re.escape(_singular(a))} (?:was(?: also)?|doubled as) an? {re.escape(_singular(b))}", line):
                return True
    return False


def _roster(lines, role, size, employer, *, intro=None, confirmed_new_name=False):
    """Only a direct title is used here. Relative size never identifies a job."""
    if not lines:
        return employer, {role: size}, ""
    if len(lines) > 2:
        return None
    text, site = lines[0], ""
    if intro:
        # The employer may itself contain a staffing verb ("Field").
        # Keep the parsed boundary and run the common owner and job checks.
        name, count = intro
        if len(lines) != 1 or _restricted(name) or _restricted(role):
            return None
        group = staff._entry(name, role, count, "department", confirmed_new_name=confirmed_new_name)
        if not group or name == "there" or (employer and name != employer) or size not in (None, count):
            return None
        return name, {role: count}, ""
    if _restricted(text) or any(_restricted(line) for line in lines[1:]):
        return None
    if m := _ROSTER.fullmatch(text):
        site = m[2] or ""
        if site and (not linked._clean_label(site) or re.search(r"\b(?:other|original|new|current|former)\b", site)):
            return None
        text = f"{m[1]} has {m[3]}"
    # A single department can itself be the named employer. Do not flatten
    # membership in two different administrative units into one roster.
    rows = staff._staff(text, None, "department")
    if (not rows or len(rows) > 2 or len({name for name, _ in rows}) != 1
            or any((group.name and len(rows) != 1) or not group.people.endswith("s") for _, group in rows)):
        return None
    owner = rows[0][0]
    totals = {group.people: group.size for _, group in rows}
    if (owner == "there" or (employer and owner != employer) or role not in totals
            or len(totals) != len(rows) or (size is not None and totals[role] != size)):
        return None
    if len(totals) == 2:
        # A narrower job title can itself give a subset size. The zero
        # lower bound used here would then be unjustified.
        a, b = totals
        if a.endswith(" " + b) or b.endswith(" " + a):
            return None
    if len(lines) == 2 and (len(totals) != 2 or not _separate(lines[1], list(totals), role)):
        return None
    return owner, totals, site


def _handover(lines, when, role, size, owner, site, single):
    """Check references on both sides of a complete transfer, including quantities."""
    if change._replaced(lines, when, owner, role, size):
        return True
    if len(lines) != 1:
        return False
    body = change._change_body(lines[0], when)
    if not body:
        if not ((when == "at breakfast" and lines[0].startswith("before lunch, "))
                or (when == "at noon" and lines[0].startswith("that afternoon, "))):
            return False
        body = lines[0].partition(", ")[2]
    # A short title is unambiguous only if the story contains just one job.
    job = re.escape(role)
    short = re.escape(role.split()[-1])
    title = rf"(?:{job}|{short})" if single else job
    employer = re.sub(r"^(?:the|an|a) ", "", owner)
    actor = rf"(?:{re.escape(owner)}|the {re.escape(employer.split()[-1])}|the (?:director|manager|supervisor))"
    unit = r"(?:crew|group|staff|team)"
    earlier = r"(?:(?:original|existing|old|former) )?"
    original = rf"(?:all (?:the )?{size} {earlier}{title}|the entire {earlier}{unit} of {size} {title})"
    incoming = rf"{size} (?:(?:new|different|other) (?:{title}|people|ones|workers|hires)|newcomers|others)"
    singular = re.escape(_singular(role))
    # No suffix or extra sentence is silently dropped.
    if re.fullmatch(rf"{actor} (?:replaced|exchanged) {original} (?:with|for) {incoming}", body):
        return True
    if re.fullmatch(rf"{actor} replaced {original} with {size} people who had never worked there before", body):
        return True
    if re.fullmatch(rf"{actor} replaced every {singular} with a new hire,? keeping the total at {size}", body):
        return True
    if re.fullmatch(rf"{actor} (?:dismissed|released) {original} and hired {incoming}", body):
        return True
    # A descriptive suffix may reaffirm the same crew. No second event or
    # additional claim is permitted after it.
    crew_name = job.removesuffix("hands") if job.endswith("hands") else re.escape(role.rpartition(" ")[0])
    crew = rf"(?: who now (?:make up|form) the {crew_name} {unit})?" if crew_name else ""
    if re.fullmatch(rf"{original} (?:were|was) (?:replaced|relieved) (?:by|with) {incoming}{crew}", body):
        return True
    if re.fullmatch(rf"{incoming} took over all {size} {singular} (?:positions|jobs)", body):
        return True
    if re.fullmatch(rf"{original} (?:left(?: the team)?|departed|resigned) and "
                    rf"(?:{incoming} (?:took (?:over|their places)|replaced them)|"
                    rf"{actor} (?:hired {incoming} to replace them|filled their positions with {incoming}))", body):
        return True
    arrivals = rf"(?:a (?:fresh|new|different) {unit} of {size} {title}|{size} (?:new|different) {title})"
    if re.fullmatch(rf"{arrivals} (?:replaced|took over from|took the places? of) {original}", body):
        return True
    if single and re.fullmatch(rf"{arrivals} replaced the entire {unit} of {size}", body):
        return True
    if site and re.fullmatch(rf"{arrivals} replaced every {singular} from the {re.escape(site)}", body):
        return True
    if job.endswith("ers") and re.fullmatch(
            rf"{actor} replaced the entire {job[:-3]}ing {unit} with {size} new {job}", body):
        return True
    return False


# When the history spans several sentences, check its scope separately. The
# vocabulary is closed so that a second employer, a new assertion of knowledge,
# a qualification or a correction cannot disappear into a skipped sentence.
_STAFF_WORDS = frozenset("""
a an the its they them those these their this that of to as by from with at in on for
and who whom are were was is has have had now still then place places here there
crew staff team workforce group positions position jobs job posts post people workers
employees hires newcomers successors replacements members personnel everyone
all each every whole entire entirely completely original previous former
outgoing old existing current incoming new different other fresh outside
left departed resigned transferred out reassigned elsewhere moved away retired
brought hired employed took over replaced replace replacing fill filled changed
dismissed released relieved started joined took hold holds held make up form
appointed recruited arrived came became
""".split())
_TURNOVER = re.compile(r"\b(?:left|departed|resigned|retired|transferred out|reassigned elsewhere|"
                       r"replaced|replace|replacing|filled|dismissed|relieved|released|took over|"
                       r"took (?:their|the) places?)\b")
_NEW_GROUP = re.compile(r"\b(?:new|different|fresh|newcomers|successors|replacements)\b")
_WHOLE = re.compile(r"\b(?:all|each|every|whole|entire|entirely|completely)\b")
_UNSAFE_CONTEXT = re.compile(
    r"\b(?:other (?!people\b|workers\b|employees\b|jobs\b)|former employer|"
    r"replaced (?:the )?(?:new|current|incoming)|(?:new|current) (?:team|crew) left|"
    r"original (?:team|crew|staff|workers|employees) (?:are|is|were) still)\b")


def _context_only(lines, when, role, size, owner, single):
    """Check a narrative around a direct count, without inferring a new headcount."""
    if not 1 <= len(lines) <= 2:
        return False
    body = change._change_body(lines[0], when)
    if not body:
        # The departure itself may carry the time, e.g. "left after noon".
        anchor = re.escape(when.removeprefix("at "))
        m = re.fullmatch(rf"(.+ (?:left|resigned|departed)(?: the {_NAME} for other jobs)?) "
                         rf"after {anchor},?( and .+)?", lines[0])
        if not m:
            return False
        body = m[1] + (m[2] or "")
    text = " ".join([body, *lines[1:]])
    if (not _TURNOVER.search(body) or not _NEW_GROUP.search(text) or not _WHOLE.search(text)
            or _UNSAFE_CONTEXT.search(text) or len(text) > 420):
        return False
    if re.search(r"[^a-z0-9 ,'’-]", text):
        return False
    # Repeated numerals must describe the one verified headcount. Require
    # a complete title when other jobs are present, even if their sizes match.
    numbers = re.findall(r"\b\d+\b", text)
    if not numbers or any(n != str(size) for n in numbers):
        return False
    employer = re.sub(r"^(?:the|an|a) ", "", owner)
    actor = rf"(?:the (?:{re.escape(employer)}|{re.escape(employer.split()[-1])})|{re.escape(owner)})"
    text = re.sub(rf"\b{actor}\b", "OWNER", text)
    titles = {role, _singular(role)}
    if role.endswith("ers"):
        titles.add(role[:-3] + "ing")
    for title in sorted(titles, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(title)}\b", "JOB", text)
    if "JOB" not in text and not single:
        return False
    if re.search(r"\b(?:new|incoming|current) JOB (?:left|departed|resigned|were replaced)\b|"
                 r"\boriginal JOB (?:replaced|are still|took over)\b", text):
        return False
    # Disjointness may be restated explicitly. Arbitrary negatives stay out.
    text = re.sub(r"none of the original JOB (?:is|are) on the current (?:team|crew)", " ", text)
    words = set(text.replace(",", " ").split())
    return not words - _STAFF_WORDS - {"OWNER", "JOB", str(size)}


# No event order is needed to choose between two independently labelled
# observations. In that case check the intervening text only for facts that
# could invalidate, restrict or reassign those observations.
_COMPETING = re.compile(
    r"\b(?:know\w*|knew|aware\w*|unaware|learn\w*|hear\w*|heard|tell\w*|told|inform\w*|"
    r"underst\w*|realiz\w*|remember\w*|answer\w*|exactly|count\w*|claim\w*|alleg\w*|"
    r"report\w*|news|account|record\w*|log\w*|error\w*|retract\w*|withdraw\w*|withdrew|"
    r"correct\w*|disput\w*|deni\w*|wrong|false|mistak\w*|revers\w*|cancel\w*|"
    r"some|except|partial\w*|subset|most|few|many|half|several|only|sample\w*|"
    r"remained|retained|stayed|another|elsewhere|instead|nearly|about|at least|at most|"
    r"would|might|should|could|supposed\w*|not|never|but|unless|possibly|either|or|"
    r"denied|allegedly|rumou?r|dismissed the claim|planned|attempted|neither|few|minus|plus)\b")
_STAFF_EVENT = re.compile(r"\b(?:replac\w*|successor\w*|took|take|turnover|recruit\w*|"
                          r"hir\w*|filled|reliev\w*|appoint\w*|staffed|brought in|new team)\b")
_TIME_WORDS = frozenset("""
at by after before on the later that following next during overnight morning afternoon
evening noon dawn sunrise midday midnight daybreak dusk sunset lunchtime night time
breakfast lunch dinner closing opening yesterday today monday tuesday wednesday
thursday friday saturday sunday am pm when then since immediately just
""".split())
_GENERIC_ACTORS = frozenset("the a an its it they shop company director manager management employer business paper".split())


def _labelled_context(sentences, owner, role, label, size):
    """Veto competing evidence without relying on a particular replacement verb order."""
    if not 1 <= len(sentences) <= 2:
        return False
    text = " ".join(sentences)
    lower = text.lower()
    if (len(text) > 420 or _COMPETING.search(lower) or not _STAFF_EVENT.search(lower)
            or re.search(rf"\b(?:{re.escape(label)}|{re.escape(_singular(label))})\b", lower)):
        return False
    # Do not silently switch employers. Preserve case for proper names and
    # also check lower-case subjects of staffing verbs.
    allowed = set(owner.split()) | set(role.split()) | _TIME_WORDS | _GENERIC_ACTORS
    for sentence in sentences:
        if any(word.lower() not in allowed for word in re.findall(r"\b[A-Z][\w'’-]*", sentence)
               if word.lower() not in _STAFF_WORDS):
            return False
        subject = re.search(r"\bthe ([a-z'’-]+(?: [a-z'’-]+){0,2}) "
                            r"(?:has |had )?(?:hired|staffed|employed|replaced|brought|filled)\b", sentence.lower())
        if subject and not set(subject[1].split()) <= allowed | _STAFF_WORDS:
            return False
    # A second headcount, sampled roster or additional subgroup requires a
    # richer proof. Keep time-of-day numerals separate from headcounts.
    counts = re.sub(r"\b(?:at|by|after|before) \d{1,2}(?::\d{2})? ?[ap]\.?m\.?", "", lower)
    if any(n != str(size) for n in re.findall(r"\b\d+\b", counts)):
        return False
    return not re.search(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) "
                         r"(?:of|people|new|different|more|other|workers|employees)\b", counts)


def _incoming_size(history, role, size):
    """Require a separate incoming headcount when the observation omits it.

    A number attached to the departing people or to the old job alone is
    insufficient. The context check has already ruled out competing numbers.
    """
    job = re.escape(role)
    number = rf"\b{size} "
    incoming = rf"(?:new|different|other) (?:{job}|people|workers|hires|employees|ones)"
    team = r"(?:new|different|fresh) (?:team|crew|group|staff)"
    return bool(re.search(rf"(?:{number}(?:{incoming}|newcomers|replacements|successors)|"
                          rf"{team} of {number}{job})\b", " ".join(history)))


def _named_successors(history, owner, role, size):
    """A dated status can identify a new roster without dating the turnover.

    Check the whole clause, including any negation, before accepting its size.
    This is only used between independently labelled observations.
    """
    if len(history) != 1:
        return False
    line = history[0]
    actor = rf"(?:{re.escape(owner)}|the {re.escape(owner.split()[-1])})"
    job = re.escape(role)
    unit = r"(?:crew|team|staff|group)"
    if re.fullmatch(rf"{actor} (?:later |then |has since )?replaced all (?:the )?{size} "
                    rf"(?:original )?{job} with {size} (?:new|different) {job} "
                    rf"who had never worked there before", line):
        return True
    if re.fullmatch(rf"{actor} now (?:employs|has) {size} {job}, none of whom "
                    rf"belonged to the original {unit}", line):
        return True
    if re.fullmatch(rf"by {compound_time.MONTH}, an? (?:entirely )?new {unit} of {size} {job} "
                    rf"had taken over from the original {unit}", line):
        return True
    if job.endswith("ers"):
        title = job[:-3] + "ing"
        return bool(re.fullmatch(rf"{actor} (?:has )?(?:since )?replaced its entire {title} {unit} "
                                 rf"with {size} people who had never worked there before", line))
    return False


def solve(facts, question):
    """Use a direct observation only at its own time, for its own people."""
    if len(facts) > 1800 or len(question) > 420 or "exactly " not in facts.lower():
        return None
    # Negation in the proposition is part of the topic, not the question.
    head, verb, tail = question.lower().partition(" know ")
    negative = bool(verb and head.endswith(" not"))
    if negative:
        question = head.removesuffix(" not") + verb + tail
    request = change._request(question, direct=True)
    if not request:
        return None
    label, cohort, role, when, topic, test, employer = request
    compound = compound_time.supported(when)
    trainees = compound and label == "trainees" and role.startswith("trainee ")
    if trainees and re.search(r"\b(?:supervisors|managers|instructors|trainers|mentors|coaches|advisors)\b", role):
        return None  # The title may refer to people responsible for trainees.
    whole = label == "people" or trainees
    if (cohort not in ("original", "current") or staff._SCOPE.search(role)
            or _restricted(role)
            or (not compound and (negative or not re.fullmatch(change._TIME, when)))):
        return None
    clauses = source_clauses(facts)
    if not 1 <= len(clauses) <= 6 or any(not c.endswith(".") or "<quote>" in c for c in clauses):
        return None
    lines = [c[:-1].lower() for c in clauses]
    if any(linked._UNSAFE.search(line) for line in lines):
        return None
    records = [(i, record) for i, line in enumerate(lines) if (record := _observation(line, topic))]
    if len(records) not in (1, 2):
        return None
    index, first = records[0]
    end, last = records[-1]
    measured = first[4]
    if measured != last[4] or (when != measured and not compound_time.switched(measured, when)):
        return None
    size = last[1] or first[1]
    suffix = f" at {employer}" if employer else ""
    if first[1] not in (size, None) or (size is None and not index):
        return None
    labelled = (len(records) == 2 and first[0].startswith("original ")
                and last[0] == f"current {role}{suffix}")
    opening = lines[:index]
    intro = None
    strict_transfer = False
    confirmed = False
    if len(opening) == 1:
        # Preserve case for both references to the employer. An explicit
        # change of staff must corroborate a name beginning with "New".
        history = [c[:-1] for c in clauses[index+1:end]]
        intro = roster_introductions.read(clauses[0][:-1], role, history=history)
        strict_transfer = intro is not None
        if labelled and not intro and (m := _INITIAL_ROSTER.fullmatch(opening[0])) and m[3] == role:
            intro = m[1], int(m[2])
        if intro and intro[0].startswith("new "):
            name, count = intro
            if not labelled or not roster_introductions.confirmed_new_name(name, clauses[0], history, role, count):
                return None
            confirmed = strict_transfer = True
    if staff._SCOPE.search(employer) and not confirmed:
        return None
    roster = _roster(opening, role, size, employer, intro=intro, confirmed_new_name=confirmed)
    if not roster:
        return None
    owner, totals, site = roster
    size = totals[role]
    if (label != "people" and change._roster_label(label, totals)) or any(record[2] > size for _, record in records):
        return None
    direct = f"{cohort} {role}{suffix}"
    if len(records) == 1 and first[0] == direct and index == len(lines) - 1:
        if first[1] is None and (cohort != "current" or not staff._STAFF.fullmatch(lines[0])):
            return None
        source, observed = index, first
    else:
        # A bare earlier title needs an actual subsequent change before it
        # can identify the original people. Never assign it to the newcomers.
        if not index or first[0] not in (role, "original " + role, role + suffix, "original " + role + suffix):
            return None
        stop = len(lines)
        if len(records) == 2:
            if end != len(lines) - 1 or last[0] != "current " + role + suffix:
                return None
            stop = end
        history = lines[index+1:stop]
        if strict_transfer:
            # Do not infer an incoming denominator from a shortened job
            # title, a past headcount or a generic one-for-one replacement.
            if not (labelled and len(history) == 1 and
                    (confirmed or roster_introductions.transfer(history[0], owner, role, size))):
                return None
            transfer = True
        else:
            transfer = _handover(history, measured, role, size, owner, site, len(totals) == 1)
        successors = False
        if not transfer and not _context_only(history, measured, role, size, owner, len(totals) == 1):
            # Neither the actor nor the date of the intervening event supplies
            # the answer when the observations already identify both cohorts.
            if len(records) != 2 or len(totals) != 1 or not first[0].startswith("original "):
                return None
            successors = _named_successors(history, owner, role, size)
            if not successors and not _labelled_context(clauses[index+1:stop], owner, role, label, size):
                return None
        if cohort == "original" and first[1] and (not employer or first[0].endswith(suffix)):
            source, observed = index, first
        elif cohort == "current" and len(records) == 2:
            if last[1] is None and not (transfer or successors or _incoming_size(history, role, size)):
                return None
            source, observed = end, last
        elif cohort == "current" and not employer and transfer and measured == when and not (negative or whole):
            # Complete change, no second count. Keep the old observation
            # on the outgoing roster and leave the incoming total unknown.
            old = size - first[2] if first[3] else first[2]
            return change.project(request, owner, totals, old, None, clauses, index, stop)
        else:
            return None

    informed = size - observed[2] if observed[3] else observed[2]
    # A different point leaves knowledge unrestricted. Only the size of the
    # same explicitly named cohort bounds the requested count in that case.
    n = size - informed if negative else informed
    maximum = n if measured == when else size
    minimum = n if whole and measured == when else 0
    decision = g.Bounds(size, minimum, maximum).decide(test)
    population = asdict(linked.Population(size, role, organization=owner))
    context = (dict(observed_time=measured, time_match=measured == when, counted_uninformed=negative)
               if compound else {})
    if strict_transfer:
        context["roster_source"] = clauses[0]
    return decision, dict(source=clauses[source], evidence=clauses[:source] + clauses[source+1:],
                          size_source="observation" if observed[1] else "handover" if len(records) == 2 else "roster",
                          population=population, cohort=cohort, time=when, topic=g._topic(topic),
                          observed_bounds=dict(size=size, minimum=informed, maximum=informed),
                          selected=label, test=asdict(test), **context,
                          target=dict(size=size if whole else None, minimum=minimum, maximum=maximum))
