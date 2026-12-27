"""Deterministic, zero-model-call routing for the REI standalone assistant.

This is an explicit first-generation *cost policy*, NOT a model of
epistemic confidence, an empirical evidence detector, or a proof that
inquiry improves accuracy. It uses one-call replies for ordinary single-turn requests and reserves
bounded inquiry for investigative, long, or multi-turn requests. Users can always override the decision.

Distinct from rei0.adaptive, which governs question selection INSIDE the
original inquiry engine.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

POLICY_VERSION = "local-ai-adaptive-rules-v8"
_ROUTE_NOTE = ("Static intent patterns only; no model call or trained "
               "confidence estimate was used to make this decision.")

_DELIBERATE_INQUIRY = re.compile(
    r"\b(?:investigat\w*|critiqu\w*|challenge\w*|counterargument\w*|"
    r"assumptions?|uncertaint\w*|verify\b|verification\b|validate\b|"
    r"reliab\w*|trustworth\w*|evidenc\w*|fact.check\w*|"
    r"decide\b|impact\b|verified\b|trade.off\w*|risk assessment|is there proof|"
    r"alternative explanations?|competing hypotheses|"
    r"how (?:would|could|do) (?:we|i|you) test|"
    r"should i|compare (?:the|these|two|several))\b", re.IGNORECASE)

_OPTION_LINE = re.compile(r"(?m)^\s*([ABCD])[.)]\s+\S")
_SOURCE_QUOTE = re.compile(
    r'(?im)^ *>[^\n]*|\b(?:says?|said|reads?|states?|stated|wrote)\s*[:,]?\s*'
    r'(?:"[^"\n]+"|“[^”\n]+”)'
)
_TEXT_TASK = re.compile(
    r"(?:^|[.!?]\s+|\n\s*)(?:please\s+)?(?:extract|transcribe|quote|copy|list|"
    r"translate|rewrite|rephrase|proofread|summari[sz]e|return|give (?:only|just))\b",
    re.IGNORECASE,
)
_MORE_THAN_TEXT = re.compile(
    r"\b(?:assess|evaluat\w*|analy[sz]\w*|audit\w*|follow|execute|carry out|"
    r"do (?:that|so|what)|both readings)\b",
    re.IGNORECASE,
)
_SHORT_FORMAT = re.compile(
    r"\b(?:digits only\b"
    r"|if\b[^.!?\n]{1,100}\b(?:reply|return|output)\s+(?-i:[A-Z][A-Z_]{1,30})\s*[.!]?\s*$)",
    re.IGNORECASE,
)
_QUOTED_FORMAT_EXAMPLE = re.compile(r'```[\s\S]*?```|`[^`\n]*`|"[^"\n]*"|“[^”\n]*”')
_COUNT_OR_FALLBACK = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:give|return|report) the "
    r"(?:(?:[\w'-]+ ){0,5}count(?: (?:in|of|across|for|on|at|from) (?:[\w'-]+ ){0,5}[\w'-]+)?"
    r"|total across both [\w'-]+(?: at [\w'-]+)?) "
    r"if (?:known|it can be determined)\.\s*otherwise,? (?:reply|return|output) "
    r"(?P<fallback>(?-i:[A-Z][A-Z_]{1,30}))[.!]?\s*\Z", re.I,
)
_OTHER_VALUE_REQUEST = re.compile(
    r"(?:^|[.!?]\s+|\n\s*)(?:please )?(?:give|return|report|list|show|copy|name|describe|write|include|use|say|tell|summari[sz]e)\b|\?",
    re.I,
)
_EXPLANATION_REQUEST = re.compile(
    r"\b(?:explain|justify|give (?:a|your) reason|show (?:the |your )?(?:work|steps))\b", re.IGNORECASE,
)
_COPY_IDENTIFIER = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:which|what) (?P<field>tag|code|id) should i (?:copy|transcribe)"
    r"(?: now)?\?\s*(?:reply with the (?P=field) alone|if unknown, reply (?-i:[A-Z][A-Z_]{1,30}))[.!]?\s*\Z",
    re.I,
)
_WRITTEN_RECORD = re.compile(r"\b(?:sheet|form|slip|label|ticket|sticker|manifest|record|ledger)\b", re.I)
_PAIR_FORMAT = re.compile(r"\b(?:use|as|format:)\s+(?:exactly\s+)?[\w-]+/[\w-]+[.!]?\s*$", re.I)
_ORDERED_COUNTS = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:use (?P<missing>(?-i:[A-Z][A-Z_]{1,30})) for "
    r"(?:an? |any )?(?:uncounted|missing|unknown|unrecorded) [\w-]+\.\s+)?"
    r"(?:put|list|give|return) the (?P<first>[a-z-]+) count before the "
    r"(?P<second>[a-z-]+) count\.\s*use (?P=first)/(?P=second)[.!]?\s*\Z", re.I,
)
_COUNT_PAIR_TASK = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:give|return|report) the (?:two )?counts "
    r"(?:now as (?P<left>[a-z-]+)/(?P<right>[a-z-]+)|in (?P<first>[a-z-]+)/(?P<second>[a-z-]+) order,"
    r" using (?P<missing>(?-i:[A-Z][A-Z_]{1,30})) for an uncounted group)[.!]?\s*\Z", re.I,
)
_PAIR_NUMBER = r"[+-]?\d+(?:\.\d+)?"
_PAIR_SLOT = rf"(?:{_PAIR_NUMBER}|(?-i:[A-Z][A-Z_]{{1,30}}))"
_PAIR_VALUE = rf"{_PAIR_SLOT}/{_PAIR_SLOT}"
_FINAL_PAIR = re.compile(
    rf"(?:^|\n)[ \t]*(?:final answer|answer)[ \t]*:\s*(?:\*\*({_PAIR_VALUE})\*\*|({_PAIR_VALUE}))[ \t]*\.?\s*\Z",
    re.I,
)
_COUNT_VALUE = r"(?:[+-]?[0-9]+|[A-Z][A-Z_]{1,30})"
_FINAL_COUNT = re.compile(
    rf"(?:^|\n)[ \t]*(?i:(?:final )?answer)[ \t]*:[ \t]*"
    rf"(?:\*\*({_COUNT_VALUE})\*\*|({_COUNT_VALUE}))[ \t]*\.?[ \t]*\Z"
)
_PREPEND_INQUIRY = re.compile(
    # A polite *explicit instruction* must not be silently downgraded to
    # Direct just because four answer-option lines follow it. Do not scan
    # arbitrary option text for epistemic words: that would turn routine
    # questions ABOUT evidence into expensive inquiry.
    r"^(?:(?:please|can you|could you|would you|"
    r"i want you to|i would like you to)\s+)?"
    r"(?:critique|investigate|verify|challenge|audit|analyze the assumptions|"
    r"explore competing explanations)\b", re.IGNORECASE)

_FAST_INTENTS = re.compile(
    r"^(?:hi|hello|hey|good (?:morning|afternoon|evening)|thanks|thank you)[!.? ]*$"
    r"|^(?:translate\b|rewrite\b|rephrase\b|proofread\b|fix (?:the )?"
    r"(?:grammar|spelling)\b|summari[sz]e (?:this|the following|these)\b|"
    r"calculate\b|compute\b|what is \d+\s*[-+*/]\s*\d+\b|"
    r"define\b|what does \w+ mean\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Route:
    selected_mode: str
    reason_code: str

    def audit(self) -> dict:
        return {
            "requested_mode": "adaptive",
            "selected_mode": self.selected_mode,
            "policy_version": POLICY_VERSION,
            "reason_code": self.reason_code,
            "basis": "deterministic_intent_rules",
            "additional_router_model_calls": 0,
            "confidence_estimate": None,
            "note": _ROUTE_NOTE,
        }


def _mask_source(match: re.Match) -> str:
    source = match[0]
    # A sentence-ending mark can sit inside the closing quotation mark.
    if source.endswith(('"', '”')) and source[-2:-1] in ('.', '!', '?'):
        return source[-2] + " "
    return " "


@dataclass(frozen=True)
class CountOrFallback:
    fallback: str

    def final_value(self, text: str) -> str:
        match = _FINAL_COUNT.search(text.rstrip())
        if match:
            value = match[1] or match[2]
            if value == self.fallback or value.lstrip("+-").isdigit():
                return value
        return text


@dataclass(frozen=True)
class OrderedCounts:
    missing: str | None
    labels: tuple[str, str]

    def field_schema(self) -> dict:
        pattern = rf"^([0-9]+|{re.escape(self.missing)})$" if self.missing else r"^[0-9]+$"
        slot = {"type": "string", "pattern": pattern}
        return {"type": "object", "properties": dict.fromkeys(self.labels, slot), "required": list(self.labels),
                "additionalProperties": False}

    def read_fields(self, data) -> str | None:
        if not isinstance(data, dict) or set(data) != set(self.labels):
            return None
        values = [data[label] for label in self.labels]
        if all(isinstance(v, str) and (v == self.missing or re.fullmatch(r"[0-9]+", v)) for v in values):
            return "/".join(values)
        return None


def requested_value_format(text: str) -> str | CountOrFallback | OrderedCounts | None:
    """Apply compact formatting only to the user's own request for a short answer."""
    request = _QUOTED_FORMAT_EXAMPLE.sub(" ", _SOURCE_QUOTE.sub(_mask_source, text))
    if _EXPLANATION_REQUEST.search(request):
        return None
    order = _ORDERED_COUNTS.search(request) or _COUNT_PAIR_TASK.search(request)
    if order and not _OTHER_VALUE_REQUEST.search(request[:order.start()]):
        first, second = order["first"], order["second"]
        if first is None:
            first, second = order["left"], order["right"]
        if first.lower() != second.lower():
            return OrderedCounts(order["missing"], (first.lower(), second.lower()))
    if _PAIR_FORMAT.search(request):
        return "pair"
    if _SHORT_FORMAT.search(request):
        return "single"
    count = _COUNT_OR_FALLBACK.search(request)
    if (count and not _OTHER_VALUE_REQUEST.search(request[:count.start()])
            and not re.search(r"\b(?:and|or|then|plus|with)\b", count[0], re.I)):
        return CountOrFallback(count["fallback"])
    return None


_SHORT_DIRECTIVE = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:please\s+)?"
    r"(?:(?:reply|respond|answer|return|output|give)\s+(?:with\s+)?|(?=digits only))"
    r"(?P<form>[\w ,/-]+?)(?:[.!]\s+(?:no explanation|nothing else))?[.!]?\s*\Z", re.I,
)
_NUMBER_FORM = re.compile(
    r"(?:(?:only|just) (?:the |a )?number|(?:the |a )?number (?:alone|only))", re.I,
)
_CHOICE_PREFIX = re.compile(r"^(?:(?:only|just|exactly) (?:with )?)?(?:one of )?", re.I)
_CHOICE_SEPARATOR = re.compile(r"\s*,\s*(?:or\s+)?|\s+or\s+|\s*/\s*", re.I)
_ANSWER_PREFIX = re.compile(
    r"^(?:\*\*(?:final )?answer:\*\*|(?:final )?answer:|the (?:final )?answer is\b)\s*", re.I,
)
_CHOICE_SENTENCE = re.compile(
    r"^the (?:(?:recorded|selected|current) (?:status|label|option)|(?:status|label|option) (?:recorded|selected)) is\s+", re.I,
)
_REASON_ALSO_REQUESTED = re.compile(
    r"\b(?:give|include|provide|add|write)\s+(?:(?:a|an|the|your|brief|short)\s+)*"
    r"(?:explanation|reasoning|rationale|reason|justification)\b", re.I,
)


def requested_short_format(text: str) -> str | tuple[str, ...] | None:
    """Recognize a terminal user instruction for one number or one of several labels."""
    def mask(match: re.Match) -> str:
        return " <source>" + _mask_source(match)

    request = _QUOTED_FORMAT_EXAMPLE.sub(mask, _SOURCE_QUOTE.sub(mask, text))
    directive = _SHORT_DIRECTIVE.search(request)
    if not directive or _EXPLANATION_REQUEST.search(request) or _REASON_ALSO_REQUESTED.search(request):
        return None
    form = " ".join(directive["form"].split())
    if form.casefold() in ("digits only", "only digits", "just digits"):
        return "digits"
    if _NUMBER_FORM.fullmatch(form):
        return "number"
    choices = re.sub(r"\s+only$", "", _CHOICE_PREFIX.sub("", form, count=1), flags=re.I)
    if not (re.search(r"\bor\b", choices, re.I) or "one of " in form.casefold()
            or choices.casefold() == "yes/no"):
        return None
    labels = tuple(_CHOICE_SEPARATOR.split(choices))
    if (len(labels) < 2 or not all(re.fullmatch(r"[A-Za-z][\w-]*", label) for label in labels)
            or len({label.casefold() for label in labels}) != len(labels)):
        return None
    return labels


_SOURCE_MATERIAL = re.compile(
    r"\b(?:records?|recorded|report(?:s|ed)?|logs?|ledger|register|entry|sheet|checklist|"
    r"notice|board|slip|program|form|label|diagram|manifest|note|tally|amendment|"
    r"statement|witness(?:es|ed)?|account|evidence|recording|observ(?:ation|ed)|footage)\b", re.I,
)
_FACT_QUESTION = re.compile(
    r"^(?:(?:according to|from|based on|after|before|given)\b[^?]{0,120},\s*)?"
    r"(?:who|what|where|when|which|why|how (?:many|much|long|far|hot|cold|heavy|did|was|were)|did|does|do|was|were|is|are|"
    r"can (?:we|you|the|this|that)|could (?:we|you))\b", re.I,
)
_SOURCE_FOLLOWUP = re.compile(
    r"\b(?:actually|in fact|recorded|written|listed|entered|record|entry|reported|"
    r"the (?:same|supplied) (?:facts|account)|from (?:this|that)|can we (?:know|tell|determine)|"
    r"independently|witness|clerk|amendment)\b", re.I,
)
_COMPARE_SOURCE = re.compile(
    r"^(?:please )?(?:tell me|explain|distinguish|separate|summarize|compare|identify)\b"
    r".*\b(?:recorded|entered|listed|named|actually|unknown|unknowable|what happened)\b", re.I,
)
_DEEP_REQUEST = re.compile(
    r"\b(?:investigate|audit|critique|fact.check|assess (?:the )?(?:reliability|risks?)|"
    r"verify|analy[sz]e|recommend|design)\b", re.I,
)


_SINGLE_QUOTED = re.compile(r"‘[^’\n]*’|(?<!\w)'[^'\n]+'(?!\w)")
_RECORD_TARGET = re.compile(
    r"\b(?:according to|as (?:written|printed)|listed|written down|entered|on file|"
    r"(?:was|is|were) (?:named|recorded)|(?:name|value|reading|time|color)\b[^?]{0,45}\brecorded|"
    r"(?:does|did) (?:the|this|that) (?:[\w-]+ ){1,3}(?:specify|say|list|report|record|name)\b|appears? (?:on|in)|"
    r"(?:entry|record|program|report|log|register) (?:name|list|say))\b", re.I,
)
_DOCUMENT_NOUN = (
    r"records?|reports?|accounts?|logs?|ledgers?|registers?|entr(?:y|ies)|sheets?|slips?|tickets?|cards?|minutes|"
    r"notices?|forms?|labels?|checklists?|notes?|statements?|schedules?|certificates?|orders?|manifests?|memos?|receipts?|invoices?"
)
_LOCATOR_NOUN = (
    rf"{_DOCUMENT_NOUN}|inventor(?:y|ies)|catalog(?:ue)?s?|timetables?|maps?|rosters?|director(?:y|ies)|charts?|brochures?|plans?"
)
_DOCUMENT = re.compile(rf"\b(?:{_DOCUMENT_NOUN})\b", re.I)
_SOURCE_LOCATOR = re.compile(
    rf"^(?:according to|in|on|from) (?:the |this |that )?(?P<source>(?:[\w’-]+ ){{0,4}}(?:{_LOCATOR_NOUN})),\s*",
    re.I,
)
_RECORD_CLAIM = re.compile(
    rf"^(?:does|do|did) (?:the|this|that|these|those) (?:[\w-]+ ){{0,3}}(?:{_DOCUMENT_NOUN}) "
    r"(?:say|state|list|describe|report|record|indicate|mean|mention)\b", re.I,
)
_PARAPHRASE = re.compile(r"\b(?:paraphrases?|restatements?|restates?|rewordings?|equivalent|same meaning|mean the same)\b", re.I)
_REFERENCED_WORDING = re.compile(
    r"\b(?:these|those) (?:two )?(?:wordings|statements|versions|phrasings)\b|"
    r"^(?:does that|do (?:these|those)) mean the same|^is that (?:an? )?(?:faithful |accurate )?(?:paraphrase|restatement)", re.I,
)
_DEEP_LEAD = re.compile(
    r"(?:^|\b(?:please|also|then|and|(?:could|can|would) you|I (?:want|need) you to) )"
    r"(?:independently |carefully )?(?=" + _DEEP_REQUEST.pattern + r")", re.I,
)
_LITERAL_WORDING = re.compile(
    r"\b(?:verbatim|literally|word[ -]for[ -]word|(?:exact|literal) (?:words?|wording|phrase|text|spelling)|"
    r"(?:contain|use) (?:the |those |these )?(?:words?|phrase))\b", re.I,
)
_SINGLE_RECORD_ENTRY = re.compile(
    rf"(?:the|this|that) (?P<name>(?:[\w-]+ ){{0,2}}(?P<head>{_DOCUMENT_NOUN})) "
    r"(?:says?|states?|reads?|lists?|records?|reports?|describes?|mentions?)(?::| that)?\s+(?P<entry>[^.!?;,\n]+)\.", re.I,
)
_QUOTED_RESTATEMENT = re.compile(
    r"""(?:does|is) (?P<wording>“[^”\n]+”|‘[^’\n]+’|"[^"\n]+"|'[^'\n]+') """
    r"(?:mean the same(?: thing)? as|have the same meaning as|(?:a |an )?(?:(?:accurate|faithful) )?"
    r"(?:restatement|paraphrase|rewording) of|equivalent to) (?:the|this|that) "
    r"(?:entry (?:on|in) (?:the|this|that) )?(?P<name>[\w -]+)\?", re.I,
)


def _comparison_text(text: str) -> str | None:
    directive = _SHORT_DIRECTIVE.search(text)
    if directive:
        form = requested_short_format(text)
        if not isinstance(form, tuple) or {label.casefold() for label in form} != {"yes", "no"}:
            return None
        text = text[:directive.start()]
    else:
        text = re.sub(r"(?<=\?)\s+(?:please )?explain(?: why| in one sentence)?[.!]?\s*$", "", text, flags=re.I)
    return text.strip()


def record_wordings(text: str) -> tuple[str, str] | None:
    """Isolate two propositions only for a single declaration and an explicitly quoted restatement."""
    parts = re.split(r"(?<=\.)\s+(?=(?:does|is)\s)", _comparison_text(text) or "", flags=re.I)
    if len(parts) != 2:
        return None
    entry = _SINGLE_RECORD_ENTRY.fullmatch(parts[0])
    restatement = _QUOTED_RESTATEMENT.fullmatch(parts[1])
    if not entry or not restatement or restatement["name"].casefold() not in {
            entry["name"].casefold(), entry["head"].casefold(), "entry", "record"}:
        return None
    return entry["entry"], restatement["wording"][1:-1]


_DOC_NAME = rf"(?:[\w-]+ ){{0,2}}(?:{_DOCUMENT_NOUN})"
_ALIAS_SOURCE = re.compile(
    rf"(?:(?:the (?P<same>same )?(?P<name>{_DOC_NAME}))|(?P<pronoun>it|they)) "
    r"(?P<verb>calls?|names?|refers? to|records?|reports?|states?|says?) (?P<body>[^.!?]+)\.", re.I)
_ALIAS_ASK = re.compile(rf"(?:does|do) the (?P<name>{_DOC_NAME}) (?:say|state|record|report) "
                        r"(?:that )?(?P<claim>[^.!?]+)\?", re.I)


def record_alias_clauses(text: str) -> tuple[list[tuple[str, str]], str] | None:
    """Accept a complete account of one named source followed by a question about its contents."""
    parts = re.split(r"(?<=\.)\s+", _comparison_text(text) or "")
    ask = _ALIAS_ASK.fullmatch(parts[-1])
    if len(parts) < 3 or not ask:
        return None
    source_names = set()
    clauses = []
    for part in parts[:-1]:
        line = _ALIAS_SOURCE.fullmatch(part)
        if not line:
            return None
        name = (line["name"] or "").casefold()
        if not clauses:
            if not name or line["same"]:
                return None
            source_names = {name, name.split()[-1]}
        elif name and name not in source_names:
            return None
        elif (line["pronoun"] or "").lower() == "they" and not any(n.endswith("s") for n in source_names):
            return None
        clauses.append((line["verb"].casefold(), line["body"]))
    if ask["name"].casefold() in source_names:
        return clauses, ask["claim"]
    return None


_NOMINAL_CLAIM = re.compile(
    rf"(?:does|do) (?:the|this|that) (?P<name>(?:[\w-]+ ){{0,2}}(?:{_DOCUMENT_NOUN})) "
    r"(?:list|report|describe|record|mention) (?P<claim>(?:an?|the) [^;.!?]+)\?", re.I,
)
_ENTRY_CHANGE = re.compile(r"\b(?:amend\w*|revis\w*|correct\w*|updat\w*|replac\w*|instead|supersed\w*)\b", re.I)


def record_content_parts(text: str) -> tuple[str, str, str] | None:
    """Keep a single named entry distinct from an optional separate fact and a proposed claim."""
    directive = _SHORT_DIRECTIVE.search(text)
    if not directive:
        return None
    parts = re.split(r"(?<=\.)\s+|\n+", text[:directive.start()].strip())
    if len(parts) not in (2, 3):
        return None
    entry = _SINGLE_RECORD_ENTRY.fullmatch(parts[0])
    query = _NOMINAL_CLAIM.fullmatch(parts[-1])
    if not entry or not query or query["name"].casefold() not in {entry["name"].casefold(), entry["head"].casefold()}:
        return None
    context = parts[1] if len(parts) == 3 else ""
    if _DOCUMENT.search(context) or _ENTRY_CHANGE.search(context):
        return None
    return entry["entry"], context, query["claim"]


_SUPPORT_TARGET = re.compile(
    r"\b(?:prove|rule out|establish|confirm|corroborate|agree|can (?:we|you) (?:tell|know|determine)|"
    r"be determined|enough (?:information|evidence))\b", re.I,
)


def source_clauses(text: str) -> list[str]:
    """Split the speaker's clauses while masking quoted source material."""
    def placeholder(match: re.Match) -> str:
        raw = match[0]
        return " <quote>. " if raw.rstrip('\'"’”')[-1:] in (".", "?", "!") else " <quote> "

    outside = _QUOTED_FORMAT_EXAMPLE.sub(placeholder, _SOURCE_QUOTE.sub(placeholder, text))
    outside = _SINGLE_QUOTED.sub(placeholder, outside)
    return [c.strip() for c in re.split(r"(?<=[.!?])\s+|\n+", outside) if c.strip()]


def source_reading_route(messages: list[dict[str, str]], original: Route) -> Route:
    """Choose how to read an account; the route itself supplies no factual answer."""
    if original.reason_code not in {"single_turn_default", "multi_turn_conservative", "explicit_investigation",
                                    "task_on_quoted_text", "bounded_source_lookup"}:
        return original
    clauses = source_clauses(messages[-1]["content"])
    questions = [c for c in clauses if _COMPARE_SOURCE.match(c) or (
        c.endswith("?") and _FACT_QUESTION.match(_SOURCE_LOCATOR.sub("", c))
    )]
    if not questions or any(re.match(r"^(?:please )?(?:translate|rewrite|transcribe|proofread)\b", c, re.I) for c in clauses):
        return original

    def statements(text: str, parts: list[str]) -> str:
        prose = [c for c in parts if not c.endswith("?") and not _COMPARE_SOURCE.match(c)
                 and not re.match(r"^(?:reply|respond|answer|output|return)\b", c, re.I)]
        prose.extend(line for line in text.splitlines() if line.lstrip().startswith(">") and not line.endswith("?"))
        return " ".join(prose)

    question = " ".join(questions)
    locator = _SOURCE_LOCATOR.match(question) if len(questions) == 1 else None
    # A named source in a question is not itself evidence that the user supplied an entry.
    entry = (re.compile(r"\b" + re.escape(locator["source"]) +
                        r"(?:\s*:\s*\S|\s+(?:says?|states?|reads?|lists?|records?|reports?|uses?|"
                        r"shows?|names?|labels?|calls?|maps?|describes?|identif(?:y|ies)|gives?)\b)", re.I)
             if locator else None)
    material = statements(messages[-1]["content"], clauses)
    asks_about_wording = _PARAPHRASE.search(question) and (
        _DOCUMENT.search(question) or _REFERENCED_WORDING.search(question)
        or ("<quote>" in question and _DOCUMENT.search(material))
    )
    meaning = (len(questions) == 1 and not _LITERAL_WORDING.search(question)
               and bool(_RECORD_CLAIM.match(question) or asks_about_wording))

    def has_material(prose: str) -> bool:
        return bool(_SOURCE_MATERIAL.search(prose) or (meaning and _DOCUMENT.search(prose))
                    or (entry and entry.search(prose)))

    if not has_material(material):
        for turn in reversed(messages[:-1]):
            if turn["role"] == "user":
                material = statements(turn["content"], source_clauses(turn["content"]))
                if has_material(material):
                    break
    if not has_material(material):
        return original

    located = bool(entry and entry.search(material))
    if locator and not located and not _FACT_QUESTION.match(question):
        return original

    # For an oblique question such as "Who picked up the parcel?", require a
    # shared subject. An old log should not govern an unrelated new topic.
    if not (meaning or located or _SOURCE_FOLLOWUP.search(question) or
            _SOURCE_MATERIAL.search(question) or _COMPARE_SOURCE.match(question)):
        common = set(re.findall(r"[a-z]{4,}", question.lower())) & set(re.findall(r"[a-z]{4,}", material.lower()))
        if not common.difference({"what", "when", "where", "from", "were", "which", "that", "this", "with",
                                  "only", "answer", "return", "reply", "unknown", "have", "they", "there"}):
            return original
    scope = "source_event"
    main_question = question[locator.end():] if locator else re.sub(
        r"^(?:according to|from|based on|after|before|given)\b[^?,]*,\s*", "", question, flags=re.I,
    )
    compound = re.search(r"(?:,\s*(?:and )?|\band )(?:who|what|where|when|whether|how)\b", main_question, re.I)
    if len(questions) > 1 or _COMPARE_SOURCE.match(question) or compound:
        scope = "source_account"
    elif meaning:
        scope = "record_meaning"
    else:
        record = located or _RECORD_TARGET.search(question)
        support = _SUPPORT_TARGET.search(question)
        if support and not _RECORD_TARGET.search(question, support.end()):
            scope = "source_support"
        elif record and not re.search(r"\b(?:accurate|correct|actually happen(?:ed)?|in reality)\b", question, re.I):
            if located and re.search(r"\b(?:actually|really|physically|in real life)\b", main_question, re.I):
                return original
            scope = "source_record"
    # Keep room for the requested rationale, and for testing whether a plan was executed.
    if scope != "record_meaning" and not (scope == "source_record" and located) and re.search(
            r"\b(?:and why|explain why|give (?:a|your) reason)\b", " ".join(clauses), re.I):
        return original
    if (scope == "source_event" and original.selected_mode == "rei" and
            re.search(r"\b(?:bookings?|reservations?|reserved|schedul(?:e|ed)|plan(?:ned)?|propos(?:al|ed))\b", material, re.I)):
        return original
    # A record can mention verification without the user requesting an investigation.
    deep = (any(_DEEP_LEAD.search(c) for c in clauses) if scope == "record_meaning"
            else _DEEP_REQUEST.search(" ".join(clauses)))
    mode = original.selected_mode if deep else "direct"
    return Route(mode, scope)


_EVENT_SUBJECT = r"(?:(?:any(?:one|body)?|a|an)|(?P<qualified>the (?:real|actual|physical|virtual|simulated)))\s+"
_EVENT_QUESTION = re.compile(r"(?:did|was there)\s+" + _EVENT_SUBJECT, re.I)
_KNOW_EVENT = re.compile(
    r"(?:can (?:we|you) (?:tell|determine|know)|do the (?:supplied )?facts establish) whether "
    r"(?=(?:there was )?" + _EVENT_SUBJECT + r")", re.I,
)
_SIMULATION = re.compile(
    r"\b(?:simulat(?:ors?|ions?|ed|es?|ing)|digital twins?|mock[- ]?ups?|virtual (?:rehearsals?|replicas?))\b", re.I,
)
_VIRTUAL_OBJECT = re.compile(r"\bvirtual\b", re.I)
_PHYSICAL_OBJECT = re.compile(r"\b(?:physical|actual|real)\b", re.I)
# These cues select a reading strategy. They do not determine whether anything happened.
_SIMULATION_GAP_OR_LINK = re.compile(
    r"\b(?:unobserved|unwitnessed|unmonitored|unwatched|out of (?:view|sight)|nobody|no one|"
    r"no (?:other )?(?:evidence|information|observation|record)|nothing (?:describes|records|shows)|"
    r"connected|linked|sent|sends?|issued|commands?|requests?)\b", re.I,
)
_OBSERVATION = re.compile(
    r"\b(?:counter|sensor|observer|(?:un)?monitored|saw|heard|(?:un)?watched|unobserved|unwitnessed|detected)\b", re.I,
)
_MEASUREMENT = re.compile(
    r"\b(?:meter|gauges?|dials?|totalizers?|readings|(?:running|cumulative) (?:counts?|totals?))\b", re.I,
)
_FIRSTHAND_ACCOUNT = re.compile(r"\b(?:saw|heard|observed|witnessed)\b", re.I)
_TIME_BOUND = r"(?:dawn|sunrise|noon|sunset|dusk|midnight|opening|closing|(?:[01]?\d|2[0-3])(?::[0-5]\d)?(?: ?[ap]m)?)"
_BETWEEN_TIMES = re.compile(rf"\bbetween {_TIME_BOUND} and {_TIME_BOUND}\b", re.I)
_NON_EXISTENTIAL = re.compile(
    r"\b(?:and|or|if|would|could|never|no|not|every|each|all|exactly|only|most|many|enough|"
    r"according to|at (?:most|least) \d+|more than|fewer than)\b|n['’]t\b", re.I,
)
_OTHER_REQUEST = re.compile(
    r"^(?:please |also )?(?:investigate|assess|analy[sz]e|verify|explain|translate|rewrite|"
    r"copy|list|give|return|answer|reply|respond|output|ignore|assume|suppose|audit|critique|evaluate)\b", re.I,
)


def _single_setting(text: str) -> str | None:
    virtual = bool(_SIMULATION.search(text) or _VIRTUAL_OBJECT.search(text))
    physical = bool(_PHYSICAL_OBJECT.search(text))
    if virtual == physical:
        return None
    return "simulation" if virtual else "physical"


def _setting_blocks(facts: str, target: str) -> dict[str, list[str]] | None:
    """Group contiguous mentions of the other setting without dropping or reordering any sentences."""
    setting = _single_setting(target)
    if setting is None:
        return None
    blocks = {}
    previous = None
    has_target = False
    for sentence in re.split(r"(?<=[.!?])\s+", facts):
        mentioned = _single_setting(sentence)
        has_target |= mentioned == setting
        key = "other_setting_mentions" if mentioned and mentioned != setting else "remaining_facts"
        if previous != key and key in blocks:
            return None
        blocks.setdefault(key, []).append(sentence)
        previous = key
    return blocks if has_target and len(blocks) == 2 else None


@dataclass(frozen=True)
class EventQuestion:
    facts: str
    event: str
    knowability: bool
    evidence_kind: str
    setting_blocks: dict[str, list[str]] | None = None

    def answer(self, status: str) -> str:
        if self.knowability:
            return "NO" if status == "unresolved" else "YES"
        return {"one_or_more": "YES", "confirmed_zero": "NO", "unresolved": "UNKNOWN"}[status]


def event_question(text: str, form: str | tuple[str, ...] | None) -> EventQuestion | None:
    """Extract a single affirmative existence question from a bounded, supplied account."""
    if not isinstance(form, tuple):
        return None
    directive = _SHORT_DIRECTIVE.search(text)
    if not directive:
        return None
    account = text[:directive.start()].strip()
    parts = source_clauses(account)
    if (len(parts) < 2 or not parts[-1].endswith("?") or "<quote>" in parts[-1]
            or any(p.endswith("?") or _OTHER_REQUEST.match(p) for p in parts[:-1])):
        return None
    question = parts[-1][:-1]
    know = _KNOW_EVENT.match(question)
    target = question[know.end():] if know else question
    opening = know or _EVENT_QUESTION.match(question)
    if (not opening or _NON_EXISTENTIAL.search(_BETWEEN_TIMES.sub(" ", target))
            or _RECORD_TARGET.search(target)):
        return None
    labels = {label.casefold() for label in form}
    if labels != ({"yes", "no"} if know else {"yes", "no", "unknown"}):
        return None
    if not account.endswith(parts[-1]):
        return None
    facts = account[:-len(parts[-1])].strip()
    simulation = _SIMULATION.search(facts)
    blocks = None
    if (simulation and _SIMULATION_GAP_OR_LINK.search(facts)
            and not _FIRSTHAND_ACCOUNT.search(facts)):
        kind = "simulation"
    elif simulation and (blocks := _setting_blocks(facts, target)):
        kind = "separate_settings"
    elif opening["qualified"]:
        return None
    elif _MEASUREMENT.search(facts) and not _FIRSTHAND_ACCOUNT.search(facts):
        kind = "measurement"
    elif _SOURCE_MATERIAL.search(facts) or _OBSERVATION.search(facts):
        kind = "account"
    else:
        return None
    return EventQuestion(facts, target if know else parts[-1], bool(know), kind, blocks)


_EVIDENCE_QUESTION = re.compile(
    r"does (?:that|this|it|(?:the|this|that) (?:record|evidence|report|log|statement|observation)) "
    r"(?:alone )?(?:prove|establish|demonstrate|confirm|rule out)\b[^?]*\?\Z", re.I,
)


def asks_for_evidence_verdict(text: str, form: str | tuple[str, ...] | None) -> bool:
    """A bare verdict answers a question about support, even when the actual state is unknown."""
    if not isinstance(form, tuple) or {label.casefold() for label in form} != {"yes", "no"}:
        return False
    directive = _SHORT_DIRECTIVE.search(text)
    if directive is None:
        return False
    preceding = text[:directive.start()].strip()
    question = re.split(r"(?<=[.!?])\s+|\n", preceding)[-1]
    return _EVIDENCE_QUESTION.fullmatch(question.strip()) is not None


def _unwrap_value(text: str) -> str:
    value = text.strip().removesuffix(".")
    for marker in ("**", "`"):
        if value.startswith(marker) and value.endswith(marker) and value.count(marker) == 2:
            return value[len(marker):-len(marker)].strip().removesuffix(".")
    return value


def render_short_answer(answer: str, form: str | tuple[str, ...]) -> str:
    """Preserve ambiguous drafts. Accept a bare value or an explicitly labelled conclusion."""
    lines = answer.strip().splitlines()
    if not lines:
        return answer
    last = _unwrap_value(lines[-1])
    prefix = _ANSWER_PREFIX.match(last)
    if prefix:
        value = _unwrap_value(last[prefix.end():])
    elif len(lines) == 1:
        value = _CHOICE_SENTENCE.sub("", last, count=1) if isinstance(form, tuple) else last
    else:
        return answer
    if form == "digits":
        return value if re.fullmatch(r"[0-9]+", value) else answer
    if form == "number":
        return value if re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value) else answer
    return next((label for label in form if value.casefold() == label.casefold()), answer)


def final_number_pair(text: str, missing: str | None = None) -> str:
    """Extract a terminal numeric pair, accepting a missing marker only when requested."""
    match = _FINAL_PAIR.search(text)
    if match:
        pair = match[1] or match[2]
        if all(value == missing or re.fullmatch(_PAIR_NUMBER, value) for value in pair.split("/")):
            return pair
    return text


_STIPULATED_COUNT = re.compile(
    r"(?:^|[.!?]\s+)(?:suppose|assume)\s+[^.!?\n]{1,180}\.\s+"
    r"(?:give|return|report) the (?:remaining|closing|final|new|total) "
    r"(?:[\w-]+ ){0,3}count (?P<cue>under that assumption)\."
    r"(?:\s*(?:otherwise[,]? (?:reply|return) (?-i:[A-Z_]{2,30})|(?:reply with |give )?digits only)\.?)?\s*$",
    re.I,
)
_ASSUMPTION_FIRST_COUNT = re.compile(
    r"(?:^|[.!?]\s+)(?P<cue>on the assumption that|(?:my|our) assumption for this calculation is that) "
    r"[^,.!?;\n]{1,180}[,.]\s+how many (?:[\w-]+ ){0,4}"
    r"(?:would (?:remain|be left)|does that leave|would that leave)\?"
    r"(?:\s*(?:(?:give |reply with )?digits only|reply (?-i:[A-Z_]{2,30}) if the count cannot be determined)\.?)?\s*$",
    re.I,
)


def choose_route(messages: list[dict[str, str]], *, allow_conditional_count: bool = True,
                 allow_record_copy: bool = True) -> Route:
    """Route validated messages with no inference or network access.

    Routing estimates workflow needs without a model call.
    """
    if not messages or messages[-1].get("role") != "user":
        raise ValueError("adaptive routing requires a final user message")

    latest = messages[-1]["content"].strip()
    if len(messages) != 1:
        return Route("rei", "multi_turn_conservative")
    if not latest or len(latest) > 1800:
        return Route("rei", "long_or_empty_request")

    option_lines = _OPTION_LINE.findall(latest)
    if set(option_lines) == {"A", "B", "C", "D"} and len(option_lines) == 4:
        stem = _OPTION_LINE.split(latest, maxsplit=1)[0]
        # A generic lead-in can introduce a literal source lookup. Preserve
        # substantive requests to critique or verify the evidence.
        for sentence in re.split(r"(?<=[.!?])\s+|\n", stem.strip()):
            if re.match(r"^according to\b[^?]*,\s*(who|what|which|when|where)\b", sentence, re.I):
                # An explicit request for critical analysis still takes precedence.
                rest = re.sub(r"\binvestigate (this|the) (account|report|passage|text)\.", "",
                              stem, flags=re.I)
                if not _DELIBERATE_INQUIRY.search(rest) and not _PREPEND_INQUIRY.search(rest.strip()):
                    return Route("direct", "bounded_source_lookup")
                break
        if _PREPEND_INQUIRY.search(stem.strip()):
            return Route("rei", "explicit_investigation")
        return Route("direct", "bounded_four_choice_task")

    if _DELIBERATE_INQUIRY.search(latest):
        outside_quotes = _QUOTED_FORMAT_EXAMPLE.sub(" ", _SOURCE_QUOTE.sub(_mask_source, latest))
        copy = _COPY_IDENTIFIER.search(outside_quotes) if allow_record_copy else None
        if copy:
            context = outside_quotes[:copy.start()]
            if (_WRITTEN_RECORD.search(context) and not _DELIBERATE_INQUIRY.search(context)
                    and not _MORE_THAN_TEXT.search(context) and not _OTHER_VALUE_REQUEST.search(context)
                    and not _EXPLANATION_REQUEST.search(context)):
                return Route("direct", "recorded_identifier_copy")
        if allow_conditional_count:
            count_task = _STIPULATED_COUNT.search(outside_quotes) or _ASSUMPTION_FIRST_COUNT.search(outside_quotes)
            if count_task:
                # Only the phrase that introduces the premise is routine.
                # Examine the rest of the request for calls to investigate or explain.
                start, end = count_task.span("cue")
                other = outside_quotes[:start] + " " + outside_quotes[end:]
                if not (_DELIBERATE_INQUIRY.search(other) or _MORE_THAN_TEXT.search(other)
                        or _EXPLANATION_REQUEST.search(other) or _PREPEND_INQUIRY.search(other.strip())):
                    return Route("direct", "stipulated_inventory_count")
        request, quotes = _SOURCE_QUOTE.subn(_mask_source, latest)
        if (quotes and _TEXT_TASK.search(request) and not _DELIBERATE_INQUIRY.search(request)
                and not _MORE_THAN_TEXT.search(request)):
            return Route("direct", "task_on_quoted_text")
        return Route("rei", "explicit_investigation")
    if _FAST_INTENTS.search(latest):
        return Route("direct", "bounded_simple_intent")
    return Route("direct", "single_turn_default")
