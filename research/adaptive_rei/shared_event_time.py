"""Compare one supported event time with a same-day cutoff."""
import argparse
import json
import re

from adaptive_rei_benchmark import predict
from clock_calibration import calibrated_minute
from clock_candidates import clock_candidates

CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
PROMPT = """Recover the actual time of the specified event on the day described.
Return the true local time as HH:MM (24-hour clock). Correct a fast or slow clock.
Use the time of the event itself, not the plan, another event, or a later filing.
If no reliable actual time to the minute can be established, or equally credible
records disagree, return unknown. Cite the numbered sentence giving the event
time or anchoring its calculation. Use 0 for unknown."""
SCHEMA = {"type": "object", "properties": {"line": {"type": "integer"},
          "time": {"type": "string"}}, "required": ["line", "time"], "additionalProperties": False}


STATUS_PROMPT = """Does the passage establish an actual minute for the requested event?
Identify what the records measured, and whether any correction invalidated or reconciled them.
Classify as conflict if equally credible actual event times disagree without resolution.
Classify as missing if there is only a plan, a different event, a withdrawn observation,
an imprecise estimate, or no witness to this event. Classify as supported if an actual
minute is directly observed or can be calculated from a reliable anchor and clock correction."""
STATUS_SCHEMA = {"type": "object", "properties": {
    "status": {"type": "string", "enum": ["missing", "conflict", "supported"]}},
    "required": ["status"], "additionalProperties": False}


MINUTE = re.compile(r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)")
DOCUMENT = r"(?:ticket|report|log|form|notice|scan|memo|paperwork|record|entry)"
FILING = r"(?:filed|uploaded|submitted|emailed|transmitted)"
# Match the action next to this particular clock reading, including in a mixed sentence.
FILING_PREFIX = re.compile(
    rf"\b(?:{DOCUMENT} (?:was |had been )?{FILING}|{FILING} (?:the |a |her |his |its )?"
    rf"(?:[a-z]+ )?{DOCUMENT}) at\s*$", re.I)
FILING_EVENT = re.compile(r"\b(?:filing|upload|submission|transmission|email|file|submit|transmit|"
                          r"filed|uploaded|submitted|emailed|transmitted)\b", re.I)


def observation_minutes(event, passage):
    observations = set()
    filings = []
    for match in MINUTE.finditer(passage):
        minute = match[0].zfill(5)
        prefix = FILING_PREFIX.search(passage[:match.start()])
        if prefix and not FILING_EVENT.search(event):
            filings.append(dict(time=minute, phrase=passage[prefix.start():match.end()]))
        else:
            observations.add(minute)
    return observations, filings


PARITY = re.compile(
    r"(?:both (?:were equally (?:reliable|credible)|clocks had equal standing)|"
    r"neither (?:witness|observer|source) had (?:better|stronger) evidence)[.!]?", re.I)
FILING_ONLY = re.compile(rf"(?:the|a|an) (?:[a-z]+ )?{DOCUMENT} was {FILING} at "
                         rf"{MINUTE.pattern}[.!]?", re.I)


def explicit_rivalry(lines, event, boundary):
    # Require an explicit reliability judgment immediately after two observed readings.
    end = len(lines)
    while end and FILING_ONLY.fullmatch(lines[end - 1]):
        end -= 1
    if end != 2 or not PARITY.fullmatch(lines[end - 1]):
        return None
    report = lines[end - 2]
    minutes, _ = observation_minutes(event, report)
    shared_action = re.search(rf"\bat {MINUTE.pattern}(?: and |, (?:the )?(?:other|second) at ){MINUTE.pattern}[.!]?$",
                              report, re.I)
    if not shared_action or len(minutes) != 2 or not re.search(r"\b(?:sensor|sensors|witnesses|observers|recorders)\b", report, re.I):
        return None
    if re.search(r"\b(?:another|different|planned|forecast|rehearsal|respectively for)\b", report, re.I):
        return None
    early, late = sorted(minutes)
    if early < boundary <= late:
        return dict(readings=[early, late], report_line=end - 1, reliability_line=end)
    return None


def read_event_time(url, model, event, cutoff, passage, *, assess_evidence=False, timestamp_roles=False,
                    compare_observations=False, calibrate=False, repair_order=False, read_note=False, test_candidates=False, action_order=False, cite_actions=False):
    boundary = "12:00" if cutoff.strip().lower() == "noon" else cutoff.strip()
    if not CLOCK.fullmatch(boundary) or not event.strip() or not passage.strip():
        raise ValueError("Supply an event, passage and cutoff in HH:MM or noon")
    lines = re.split(r"(?<=[.!?])\s+|\n+", passage.strip())
    numbered = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    context = f"Event: {event}\n{numbered}"
    trace = {}
    assessment_tokens = 0
    action_order = action_order or cite_actions
    test_candidates = test_candidates or action_order
    read_note = read_note or test_candidates
    repair_order = repair_order or read_note
    calibrate = calibrate or repair_order
    compare_observations = compare_observations or calibrate
    timestamp_roles = timestamp_roles or compare_observations
    if compare_observations:
        rival = explicit_rivalry(lines, event, boundary)
        if rival:
            return dict(evidence_status="conflict", rivalry=rival, finding={"line": 0, "time": "unknown"},
                        answers=["uncertain", "uncertain"], tokens=0)
    if assess_evidence or timestamp_roles:
        assessment, cost = predict(url, model, STATUS_PROMPT, context, output_format=STATUS_SCHEMA)
        assessment_tokens += cost
        trace["assessment"] = assessment
        status = assessment.get("status")
        # Distinct clock readings can be rival accounts or a valid correction.
        minutes = set(re.findall(r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)", passage))
        if timestamp_roles:
            minutes, filings = observation_minutes(event, passage)
            trace["filing_times"] = filings
        if status == "supported" and len(minutes) >= 2:
            prompt = ("Do the competing times describe the SAME requested event with no way to choose? "
                      "Return unresolved if rival observations of that event remain equally credible. "
                      "Return distinguishable if one source is a plan, withdrawn, about a different event, "
                      "or reconciled by clock calibration. Do not average conflicting timestamps.")
            schema = {"type": "object", "properties": {"comparison": {"type": "string",
                      "enum": ["unresolved", "distinguishable"]}}, "required": ["comparison"],
                      "additionalProperties": False}
            checked, extra = predict(url, model, prompt, context, output_format=schema)
            trace["comparison"] = checked
            assessment_tokens += extra
            if checked.get("comparison") == "unresolved":
                status = "conflict"
            elif checked.get("comparison") != "distinguishable":
                status = None
        trace["evidence_status"] = status
        if status in ("missing", "conflict"):
            return dict(**trace, tokens=assessment_tokens, finding={"line": 0, "time": "unknown"},
                        answers=["uncertain", "uncertain"])
        if status != "supported":
            return dict(**trace, tokens=assessment_tokens, finding=None, answers=[None, None],
                        error="Invalid timing evidence status")
    correction = None
    if calibrate:
        correction, extra = calibrated_minute(url, model, context, lines, minutes, repair_order=repair_order, event=event, read_note=read_note)
        assessment_tokens += extra
    if test_candidates and not (correction and correction.get("condition")):
        # A separately stated dispatch cutoff is not an event-clock reading.
        observed = re.sub(r"\bcutoff[^.!?\n]{0,40}?\b(?:was|is|at) " + re.escape(boundary)
                          + r"(?=[.!?]|$)", "cutoff", passage, flags=re.I)
        readings, _ = observation_minutes(event, observed)
        checked, cost = clock_candidates(url, model, context, lines, readings, boundary, action_order=action_order, cite_actions=cite_actions)
        assessment_tokens += cost
        if checked is not None:
            return dict(checked, tokens=assessment_tokens, evidence_status=trace.get("evidence_status"))
    if correction:
        trace["calibration"] = correction
        finding = {"time": correction["time"], "line": correction["line"]}
        tokens = 0
    else:
        finding, tokens = predict(url, model, PROMPT, context, output_format=SCHEMA)
    moment = finding.get("time")
    line = finding.get("line")
    result = dict(finding=finding, tokens=tokens + assessment_tokens, **trace)
    if (timestamp_roles and type(line) is int and line > len(lines) and isinstance(moment, str)
            and CLOCK.fullmatch(moment) and line == int(moment.replace(":", ""))):
        # The citation field repeated the clock digits. Require one unambiguous event-time sentence.
        eligible = [i for i, sentence in enumerate(lines, 1) if moment in observation_minutes(event, sentence)[0]]
        if len(eligible) == 1 and minutes == {moment}:
            line = eligible[0]
            result.update(raw_finding=finding, finding=dict(finding, line=line))
    if moment == "unknown" and type(line) is int and line == 0:
        return dict(**result, answers=["uncertain", "uncertain"])
    if not isinstance(moment, str) or not CLOCK.fullmatch(moment) or type(line) is not int or not 1 <= line <= len(lines):
        return dict(**result, answers=[None, None], error="Invalid event time or citation")
    answers = ["yes", "no"] if moment < boundary else ["no", "yes"]
    return dict(**result, answers=answers, citation=lines[line-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("event", "cutoff", "passage"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--assess-evidence", action="store_true")
    parser.add_argument("--timestamp-roles", action="store_true", help="Assess evidence and identify explicit filing times")
    parser.add_argument("--compare-observations", action="store_true", help="Recognize explicit unresolved rival observations")
    parser.add_argument("--calibrate", action="store_true", help="Calculate explicit same-day clock corrections")
    parser.add_argument("--repair-order", action="store_true", help="Assess which calibration applied at the event")
    parser.add_argument("--read-note", action="store_true", help="Read separately described repair chronology")
    parser.add_argument("--test-candidates", action="store_true", help="Test repaired and unrepaired clock hypotheses")
    parser.add_argument("--action-order", action="store_true", help="Look for the action linking event and repair")
    parser.add_argument("--cite-actions", action="store_true", help="Cite the sentences establishing repair order")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    print(json.dumps(read_event_time(**vars(parser.parse_args())), indent=2))
