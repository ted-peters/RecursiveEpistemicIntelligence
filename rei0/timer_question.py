"""Recognize the requested quantity or decision in a timer deadline question."""

import re


_SUBJECT = r"(?:it|(?:this|that|the|my) (?:(?:current|existing) )?(?:timer|setting|plan|run)(?: setting)?)"
_LIMIT = r"(?:the (?:deadline|cutoff)|then)"
_SUCCESS = rf"(?:work|(?:finish|be (?:off|done)) (?:on time|in time|by {_LIMIT})|(?:meet|make) {_LIMIT})"
_MISS = rf"(?:miss {_LIMIT}|finish (?:late|after {_LIMIT})|(?:run|go) (?:over|past) {_LIMIT}|run late|still be (?:on|running) after {_LIMIT})"
_BOTH = (r"(?:either way|in both cases|for (?:either|both) (?:start|start time)s?|with either start(?: time)?|"
         r"(?:whichever|regardless of which|no matter which) start(?: time)? (?:i get|happens|it gets)|"
         r"regardless of (?:the start time|when it starts)|no matter when it starts|"
         r"even (?:with the later start|if it starts late))")
_BOUND = (rf"(?: (?:so (?:even the later start works|it (?:works|finishes on time) {_BOTH})|"
          rf"to (?:be sure|guarantee (?:it|that)|meet {_LIMIT}(?: {_BOTH})?)|{_BOTH}))?")
_AMOUNT = r"(?:how much(?: time)?|how many minutes)"
_RUN = r"(?:it|the (?:current )?(?:run|timer|run time))"
_REMOVE = r"(?:cut(?: off)?|shave off|trim(?: off)?|take off|knock off|remove)"
_CUT = rf"(?:{_REMOVE}(?: (?:from|off) {_RUN})?|(?:take|shave|knock) off {_RUN})"
_ASK = r"(?:must i|should i|do i (?:have|need) to)"
_CHANGE = r"(?:change (?:it|anything|the timer)|(?:shorten|adjust) (?:it|the timer|the run))"
_START = r"(?:which start(?: time)? i get|when it (?:actually )?starts|the (?:actual )?start time)"
_QWORD = r"what(?:'s| is)"

# Every pattern consumes the entire question. Extra constraints and changed
# numbers must stay visible to the ordinary chat router.
_FORMS = {
    "current_duration": [
        r"what(?:'s| is) (?:my|the) current (?:run time|run length|timer setting|setting|duration)",
        r"what is (?:my|the) timer set to(?: now)?",
    ],
    "guarantee": [
        r"is (?:my|the) current plan guaranteed to work",
        r"(?:will|does) (?:my|the) current (?:plan|setting) work",
        rf"(?:will|can) {_SUBJECT} {_SUCCESS} {_BOTH}",
        rf"does {_SUBJECT} (?:work|meet {_LIMIT}) {_BOTH}",
        rf"will {_SUBJECT} (?:always|definitely) {_SUCCESS}",
        rf"can i count on {_SUBJECT} (?:being off (?:in time|by {_LIMIT})|finishing on time)(?: {_BOTH})?",
        rf"(?:are (?:we|you) sure|can (?:we|i) be sure) (?:that )?{_SUBJECT} will {_SUCCESS}(?: {_BOTH})?",
    ],
    "possible_miss": [
        rf"(?:could|can|might) (?:{_SUBJECT}|either start(?: time)?) (?:ever )?{_MISS}",
        rf"is it possible for {_SUBJECT} to {_MISS}",
        rf"is there (?:any |a )?(?:chance|risk) (?:that )?{_SUBJECT} (?:will|could|might) {_MISS}",
    ],
    "possible_finish": [
        rf"(?:could|can|will) {_SUBJECT} {_SUCCESS} (?:for|with) at least one start(?: time)?",
        rf"is it possible for {_SUBJECT} to {_SUCCESS}",
    ],
    "scope_question": [rf"(?:can|could) {_SUBJECT} {_SUCCESS}"],
    "minimum": [
        rf"{_QWORD} the smallest change that guarantees (?:it|that)",
        rf"{_QWORD} the least i need to shorten the timer",
        rf"how much (?:do i need to|must i) shorten the (?:timer|run) to guarantee (?:it|that)",
    ],
    "cut": [
        rf"{_AMOUNT} {_ASK} {_CUT}{_BOUND}",
        rf"{_AMOUNT} {_ASK} (?:shorten|trim|reduce) {_RUN}(?: by)?{_BOUND}",
        rf"{_QWORD} the (?:smallest|minimum) (?:cut|reduction)(?: (?:in|to) (?:the )?run time)?{_BOUND}",
        rf"by {_AMOUNT} {_ASK} shorten {_RUN}{_BOUND}",
        rf"{_AMOUNT} (?:should|must) (?:come off|be cut from) {_RUN}{_BOUND}",
        rf"{_AMOUNT} shorter does {_RUN} need to be{_BOUND}",
    ],
    "allowed_cut": [rf"{_AMOUNT} (?:can|may) i {_CUT}{_BOUND}"],
    "retain": [
        rf"{_AMOUNT}(?: of (?:the|my) (?:current )?run)? can i (?:keep|retain)"
        rf"(?: and still (?:make|meet) {_LIMIT})?{_BOUND}",
        rf"{_QWORD} the (?:most|maximum) (?:time|number of minutes) i can keep{_BOUND}",
        rf"how many of (?:those|the current) minutes can i keep{_BOUND}",
    ],
    "maximum": [
        rf"{_QWORD} the (?:longest|maximum) (?:safe )?(?:run time|run|duration)"
        rf"(?: (?:that works|i can (?:set|use)))?{_BOUND}",
        rf"{_QWORD} the longest {_SUBJECT} can run{_BOUND}",
        rf"how long can i (?:leave it on|run it) and still (?:meet|make) {_LIMIT}{_BOUND}",
    ],
    "actual": [
        rf"do i (?:personally |actually )?need to {_CHANGE}",
        rf"for the run that actually happens when can i leave (?:it|the timer) alone"
        rf"(?: and when (?:would|do) i need to {_CHANGE})?",
    ],
    "which_start": [
        rf"when can i leave (?:it|the timer) alone(?: and when (?:would|do) i need to {_CHANGE})?",
        rf"(?:at )?which (?:of the two )?start(?: time)?s? (?:would|will) (?:require a change|mean i (?:need|have) to {_CHANGE})",
        r"which (?:of the two )?start(?: time)?s? (?:needs?|requires?) (?:a change|shortening)",
    ],
    "depends_on_start": [rf"does (?:whether i (?:need|have) to {_CHANGE}|the need to {_CHANGE}) depend on {_START}"],
    "quantity_question": [
        rf"{_AMOUNT}(?: (?:is that|is it|are we talking about|would that be))?",
        r"how long",
    ],
}
_QUESTIONS = [(intent, re.compile("|".join(forms))) for intent, forms in _FORMS.items()]
_THIS_RUN = r"for (?:this run|the actual run|(?:the|my) (?:actual|confirmed) start(?: time)?)"
_DURATION_INTENTS = {"cut", "minimum", "maximum", "retain", "allowed_cut"}
_CHOICES = {
    "quantity_question": {
        "cut": r"(?:the )?(?:cut|reduction|amount to (?:cut|remove)|(?:minutes|time) to (?:cut|remove))|how much to cut",
        "retain": r"(?:the )?(?:amount|minutes|time) (?:to keep|i can keep)|how much (?:to keep|i can keep)",
    },
    "scope_question": {
        "guarantee": r"both(?: starts| start times)?|either way|a guarantee",
        "possible_finish": r"(?:just |at least )?one(?: start| start time)?(?: is enough)?",
    },
}


def _clarification_choice(text, previous_intent):
    return next((intent for intent, pattern in _CHOICES.get(previous_intent, {}).items()
                 if re.fullmatch(pattern, text)), None)


def timer_question(text, device, duration, previous_intent=None):
    text = text.rstrip("?.").replace("it'll", "it will")
    if prefix := re.fullmatch(rf"({_BOTH}), (.+)", text):
        text = f"{prefix[2]} {prefix[1]}"
    text = text.replace(", ", " ")
    if choice := _clarification_choice(text, previous_intent):
        return choice
    for name in (device, device.split()[-1]):
        text = re.sub(rf"\bthe {re.escape(name)}\b", "it", text)
    text = re.sub(rf"\bthe {duration}[- ]minute run\b", "the current run", text)
    return next((intent for intent, pattern in _QUESTIONS if pattern.fullmatch(text)), None)


def scoped_question(text, device, duration, previous):
    """Keep explicit single-run scope and the question's comparison separate from its intent."""
    text = text.rstrip("?.")
    if previous and (choice := _clarification_choice(text, previous["intent"])):
        return choice, previous["scope"] == "this_run", previous["deadline_relation"], previous["goal"]
    scope = re.fullmatch(rf"{_THIS_RUN},? (.+)|(.+) {_THIS_RUN}", text)
    if scope:
        text = scope[1] or scope[2]
        if re.search(rf"\b{_BOTH}\b", text):
            return None
    boundary = re.search(rf"\b(before|by|after|past|over) {_LIMIT}\b", text)
    relation = None
    if boundary:
        # Finishing strictly after a clock time excludes equality, even when
        # the underlying plan itself requires finishing strictly before it.
        relation = "before" if boundary[1] == "before" else "by"
        if relation == "before":
            text = text[:boundary.start()] + "by" + text[boundary.end(1):]
    intent = timer_question(text, device, duration)
    if intent is None or (scope and intent not in _DURATION_INTENTS | {"actual", "quantity_question"}):
        return None
    goal = "work" if re.search(r"\bworks?\b", text) else "shorten" if re.search(r"\bshorten(?:ing)?\b", text) else "deadline"
    return intent, bool(scope), relation, goal
