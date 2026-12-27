"""Demonstrate an interpretation on request using REI's checked rule deductions."""

from collections import Counter
import re

from .certainty import certainty_request, open_rule_example, rule_certainty, rule_variation
from .device_evidence import device_certainty
from .local_ai_router import source_clauses

_DEFINITION = re.compile(
    r"(?:what is understanding|what does understanding mean(?: to you)?|"
    r"what does it mean (?:for you )?to understand(?: something)?|"
    r"do you understand what understanding (?:is|means))[?!.]?", re.I,
)
_REFERENCE = r"(?:(?:my|the|that) (?:original |previous |last |earlier )?(?:question|request|comparison)|what I asked)"
_MEANING = r"(?:meant|was (?:asking(?: about)?|trying to (?:find out|learn))|wanted to (?:find out|know|compare)|wanted counted)"
_READING = (
    rf"(?:how you (?:understood|interpreted|read) {_REFERENCE}|what you took {_REFERENCE} to mean|"
    rf"what you (?:think|thought) I {_MEANING}|your (?:interpretation|reading|understanding) of {_REFERENCE})"
)
_SHOW = (
    rf"(?:(?:please |(?:could|can|would) you (?:please )?)?(?:(?:show|tell) (?:me )?(?:what you understood|"
    rf"your understanding)|explain what you understood|(?:tell me|show me|explain|say) {_READING})|"
    rf"what did you understand(?: from (?:that|{_REFERENCE}))?|how (?:did|do|would) you (?:interpret|read|understand) "
    rf"{_REFERENCE}|what (?:exactly )?was I asking(?: about)?|what did you take {_REFERENCE} to mean|"
    rf"what (?:do|did) you think I {_MEANING})"
)
_SHOW_ALONE = re.compile(_SHOW + r"[?!.]?", re.I)
_SHOW_SUFFIX = re.compile(r"(?<=\?)\s+" + _SHOW + r"[?!.]?\Z", re.I)
# In a follow-up the interpretation, its object, and the requested justification can
# occur in separate clauses. A reference on its own could also be an editing task.
_OWN_QUESTION = re.compile(
    r"\b(?:my (?:original |last |earlier |previous )?(?:question|request|wording|comparison)|"
    r"me to be asking|i (?:meant|was (?:asking|trying to)|wanted)|what i asked)\b", re.I)
_READING_CUE = re.compile(
    r"\b(?:read(?:ing)?|underst(?:and|ood)|interpret\w*|t(?:ake|aking|ook)|th(?:ink|ought)|"
    r"explain\w*|restat\w*|in your (?:own )?words|call(?:ed)? for|asking|meant)\b", re.I)
_JUSTIFY = re.compile(
    r"\b(?:why|evidence|facts?|settled|distinction|grounds|reason(?:s|ing)?|"
    r"what (?:led|made)|how (?:did|does|do)|asking)\b", re.I)
_VARIATION_CUE = re.compile(
    r"\b(?:hypothetical|what if|(?:one|single|smallest) (?:change|edit|detail|fact)|"
    r"(?:flip|reverse|overturn) (?:it|that|the|your)|(?:change|different)\b[^?!.]{0,85}"
    r"\b(?:answer|conclusion|result|assessment|outcome))\b", re.I)
_PRIOR_VERDICT = re.compile(
    r"\b(?:(?:your|that|the original) (?:answer|conclusion|assessment|call|verdict)|"
    r"definite (?:yes|no|answer)|(?:flip|reverse|overturn) (?:it|that)|settled it for you)\b", re.I)
_SEPARATE_TASK = re.compile(
    r"^(?:(?:please|could you|can you) )?(?:repeat|copy|transcribe|translate|rewrite|reword|"
    r"proofread|edit|shorten|spell.check|count the words)\b|"
    r"\b(?:in exactly|in the format|change the title|(?:she|he|they) (?:thinks?|thought)|meant by <quote>)", re.I)
_EVIDENCE_NOUN = re.compile(
    r"\b(?:witness(?:es)?|saw|seen|observe\w*|observation|eyewitness|proof|evidence|"
    r"confirmation|corroborat\w*|documentation|testimony|recording|establish|prove)\b", re.I)
_EVIDENCE_REQUEST = re.compile(
    r"\b(?:what|which|who|how|describe|give|name|tell me|would need|would it take)\b", re.I)
_RESOLVE = re.compile(
    r"\b(?:settle|confirm|establish|prove|show|rule out|resolve|verify|convince|"
    r"need to|would (?:count|demonstrate|be enough)|would (?:you|we) need|definit\w*|sure|certain)\b", re.I)
EVIDENCE_FOLLOWUP_SYSTEM = (
    "Answer the latest user request using the source account. The question_to_settle field is the user's "
    "original wording. State what the existing evidence establishes if asked. If asked for evidence, "
    "give a concrete observation or record that would distinguish the possibilities. In the observation "
    "itself include the exact actor, action, object, place and time constraints that matter to this "
    "question. Reuse the user's words for deadlines and locations. Never invent a clock time for a "
    "named event, names for observers, clothing or additional premises. A later sighting or a promise "
    "alone cannot prove an earlier action. Preserve strict "
    "before/after versus by/at and any requested direction. Make a proposed observation explicitly "
    "hypothetical. If facts already settle part of the question, use them. Treat conflicting accounts as "
    "reports. Answer in two or three sentences unless the user asks otherwise."
)
EVIDENCE_BASIS_SYSTEM = (
    "The user asks about a specific past action. In one or two short sentences identify the question and "
    "what the existing user-supplied evidence establishes. If the account only promises or plans the action, "
    "say performance is unknown. Do not supply a hypothetical or invent event details. A separate sentence "
    "will describe the requested witness observation."
)
_OBSERVABLE_ACTION = re.compile(
    r"Did ([A-Z][\w'-]*(?: [A-Z][\w'-]*)? "
    r"(?:put|place|return|deliver|hand|carry|move|take|bring|leave|drop|sign|enter|exit|touch|"
    r"open|close|lock|unlock|switch|turn|arrive|depart|send|collect|deposit|pick up) [^?!;\n]+)\?")


def supporting_witness(task):
    """Realize a directly observable positive claim without changing any of its modifiers."""
    request = task["follow_up"].casefold()
    if not re.search(r"\b(?:a witness|someone .* seen|eyewitness)\b", request):
        return None
    if not re.search(r"\b(?:in (?:his|her|their|its) favou?r|support (?:a )?yes|establish a yes|prove (?:it|that))\b", request):
        return None
    question = task.get("question_to_settle", "")
    claim = _OBSERVABLE_ACTION.fullmatch(question)
    if not claim or re.search(r"""["“”‘’]|\b(?:not|never|or|if|without|only|first|last|all|every|because|secretly|"""
                              r"deliberately|intentionally|legally|correctly|instead|pretend|your)\b", question, re.I):
        return None
    observed = re.sub(r"\b(?:my|our)\b", "your", claim[1])
    observed = re.sub(r"\b(?:me|us)\b", "you", observed)
    return f"If a witness directly saw {observed}, that observation would support a yes."
REFLECTION_SYSTEM = (
    "Answer the user's follow-up about their original question. Treat the supplied account as the facts of the "
    "example. Earlier assistant replies are unverified. Identify the exact target, then give its answer and the decisive facts briefly. Distinguish what "
    "was requested or reported from what happened. If several answers fit, explain the alternatives. "
    "Demonstrate your reading with one concrete hypothetical edit to a single fact and the resulting changed "
    "conclusion about the SAME target, unless the follow-up asks for a narrower response. Keep the other facts "
    "fixed. For a comparison, calculate both sides again after the edit. If asked only for the target and grounds, "
    "answer those directly. Honor all requested constraints. Never claim "
    "external verification. Use at most a short paragraph unless the user requests another format."
)
_DEFINITION_TEXT = (
    "I demonstrate understanding when I can put your question in my own words, identify what matters, "
    "and use it in a changed example. I should also be able to tell you when the information leaves "
    "more than one answer open."
)
_STATUS = {"supported": "the claim follows", "contradicted": "the opposite follows",
           "undetermined": "the claim stays open", "conflicting": "the premises conflict"}


def certainty_context(messages):
    """Omit standalone explanation requests and their replies from later certainty checks."""
    context = []
    omit = False
    for turn in messages:
        if turn["role"] == "user":
            text = turn["content"]
            omit = bool(_SHOW_ALONE.fullmatch(text) or _DEFINITION.fullmatch(text))
            suffix = _SHOW_SUFFIX.search(text)
            if suffix:
                turn = {"role": "user", "content": text[:suffix.start()]}
        if not omit:
            context.append(turn)
    return context


def _reflection_followup(text):
    if _SHOW_ALONE.fullmatch(text):
        return True
    clauses = source_clauses(text)
    outside = " ".join(" ".join(clauses).split())
    if _SEPARATE_TASK.search(outside):
        return False
    # "I meant the other room" replaces a fact. A question about what
    # the speaker meant remains an interpretation request.
    if "?" not in outside and re.search(r"\bi meant\b", outside, re.I) and not re.search(
            r"\b(?:explain|show|tell|interpret|understand|ask|asked|question|request)\b", outside, re.I):
        return False
    own_reading = _OWN_QUESTION.search(outside) and _READING_CUE.search(outside)
    checks_verdict = _PRIOR_VERDICT.search(outside) and _JUSTIFY.search(outside)
    starts_with_reading = clauses and _SHOW_ALONE.fullmatch(clauses[0])
    return bool(own_reading or ((starts_with_reading or checks_verdict) and _VARIATION_CUE.search(outside)))


def reflection_task(messages):
    """Recover a self-contained user example for a single model reading when local checks do not apply."""
    text = messages[-1]["content"]
    suffix = _SHOW_SUFFIX.search(text)
    history = certainty_context(messages[:-1])
    evidence_request = False
    if suffix:
        original, request = text[:suffix.start()], suffix.group().strip()
    else:
        clauses = " ".join(source_clauses(text))
        evidence_request = (_EVIDENCE_NOUN.search(clauses) and _EVIDENCE_REQUEST.search(clauses)
                            and _RESOLVE.search(clauses) and not _SEPARATE_TASK.search(clauses))
        if not evidence_request and not _reflection_followup(text):
            return None
        while history and history[-1]["role"] != "user":
            history.pop()
        if not history:
            return None
        original, request = history.pop()["content"], text
    # The immediately preceding user task must identify a question and a scenario.
    # Include earlier turns for references, preserving their speaker roles.
    original_clauses = source_clauses(original)
    if not any("?" in clause for clause in original_clauses[1:]):
        return None
    task = {"original_user_message": original, "follow_up": request}
    if evidence_request:
        # Use the user's intact wording, including quoted names and deadlines.
        question = re.search(
            r'(?:^|(?<=[.!?”"])\s+|\n)((?:did|does|do|is|are|was|were|has|have|had|'
            r'can|could|will|would|who|what|where|when|which|how)\b[^?\n]*\?)\s*$', original, re.I)
        task["question_to_settle"] = question[1].strip() if question else original
    if history:
        task["earlier_context"] = history
    return task


def _quotes(statements):
    counts = Counter(statements)
    quotes = []
    for statement, count in list(counts.items())[:3]:
        text = statement.removesuffix(".")
        if len(text) > 160:
            text = text[:159] + "…"
        quote = f'“{text}”'
        quotes.append(f"{quote} ({count} copies)" if count > 1 else quote)
    if len(counts) > 3:
        quotes.append(f"{len(counts) - 3} more from the audit")
    return ", ".join(quotes[:-1]) + " and " + quotes[-1] if len(quotes) > 1 else "".join(quotes)


def _device_demonstration(finding, claim):
    facts = finding["account"]
    status = finding["claim_status"]
    source, device, state = finding["source"], finding["device"], finding["claim_state"]
    kind = "entry" if source else "stated_fact"
    relevant = [i for i, f in enumerate(facts, 1)
                if (f["device"], f["source"], f["kind"]) == (device, source, kind)]
    given = [f["text"] for f in facts]
    added, withheld = [], []
    if status == "undetermined":
        fact = f"the {device} is {state}"
        added = [f"The {source} says {fact}." if source else f"I can see that {fact}."]
    else:
        opposing_state = "off" if state == "on" else "on"
        withdraw_state = opposing_state if status == "contradicted" else state
        withheld = [i for i in relevant if facts[i - 1]["state"] == withdraw_state]
    edited = [s for i, s in enumerate(given, 1) if i not in withheld] + added
    # Preserve the original target, including whether it asks about a named record.
    hypothetical = "\n".join([*edited, f"Can we be certain {claim}?"])
    _, changed = device_certainty([{"role": "user", "content": hypothetical}])
    basis = [given[i-1] for i in relevant]
    if not basis:
        basis = [f["text"] for f in facts if f["device"] == device]
    return given, basis, {"added": added, "withheld": withheld, "claim_status": changed["claim_status"]}


def understanding_reply(messages):
    text = messages[-1]["content"]
    if _DEFINITION.fullmatch(text):
        return _DEFINITION_TEXT, {"operation": "definition"}
    if not (_SHOW_ALONE.fullmatch(text) or _SHOW_SUFFIX.search(text)):
        return None
    chat = certainty_context(messages)
    while chat and chat[-1]["role"] != "user":
        chat.pop()
    if not chat:
        return "Give me a question and the facts you want me to use, and I can show you how I read it.", {
            "operation": "clarification"}
    request = certainty_request(chat[-1:])
    if request is None:
        return None
    claim = request[1]
    interpreted = f"You asked whether the supplied information guarantees that {claim}."
    device_result = device_certainty(chat)
    if device_result:
        _, finding = device_result
        premises, basis, change = _device_demonstration(finding, claim)
    else:
        result = rule_certainty(chat)
        if result is None:
            return (f"{interpreted} I couldn’t check every part of that account with my rule checker.",
                    {"operation": "unchecked", "claim": claim})
        _, finding = result
        premises = finding["premises"]
        basis = [premises[i-1] for i in finding["decisive_premises"]]
        change = rule_variation(finding)

    status = finding["claim_status"]
    if status == "undetermined" and finding["scope"] == "stated_rules":
        explanation = open_rule_example(finding)
    elif status == "undetermined":
        explanation = (f"The available information about the device is {_quotes(basis)}. " if basis else "")
        explanation += "That leaves the requested claim open."
    else:
        explanation = f"Given {_quotes(basis)}, {_STATUS[status]}."
    if change["added"]:
        adjustment = "added " + _quotes(change["added"])
    else:
        adjustment = "withheld " + _quotes([premises[i-1] for i in change["withheld"]])
    result_text = {"undetermined": "the claim would be open", "supported": "the claim would follow",
                   "contradicted": "the opposite would follow", "conflicting": "the premises would conflict"}
    answer = f"{interpreted} {explanation} If we {adjustment}, {result_text[change['claim_status']]}."
    return answer, {"operation": "demonstration", "claim": claim, "scope": finding["scope"],
                    "claim_status": status, "premises": premises, "basis": basis, "hypothetical": change,
                    **({"examples": finding["examples"]} if "examples" in finding else {})}
