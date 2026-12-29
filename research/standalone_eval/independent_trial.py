"""Exercise Independent mode with no adapter, model connection or existing profile.

Run python -m research.standalone_eval.independent_trial from the repo root.
Check both loopback APIs independently, then count the matching turns once.
Replay each identical input (including the Independent transcript and saved
facts) through today's Adaptive engine with its model transport disabled.
A request for model help counts even if Adaptive recovers from that failure.
Identical local Adaptive replies use the same expected outcome as the script.

These are scripted coverage checks. A recorded update and built-in help are
replies. Clarification requests and unsupported tasks earn no answer credit.
A justified UNKNOWN on a three-way evidence question is a valid verdict.
"""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from rei0.saved_memory import decode

from .long_term_memory_trial import CHAT, COLOR, COMPAT, Trial, check
from .memory_clarification_trial import CONFLICT, TOTAL
from .runtime_digest import runtime_digest


@dataclass
class Turn:
    group: str
    messages: list
    saved: tuple
    viewpoints: bool
    expected_status: str
    answer: str
    audit: dict


class Client(Trial):
    def __init__(self, base, path):
        super().__init__()
        self.base, self.path = base, path
        self.turns = []
        self.saved = ()

    def conversation(self, group, *, other=False):
        history = []
        key = self.other if other else self.primary

        def ask(text, expected, *, status="answered", decline=None, viewpoints=False, private=()):
            user = dict(role="user", content=text)
            messages = history + [user]
            body = (dict(message=text, history=history) if self.path == CHAT else
                    dict(messages=messages, model="rei-local"))
            data = self.post(self.path, key, dict(mode="independent", ideological_understanding=viewpoints, **body))
            where = f"{self.path} {group} turn {len(history)//2 + 1}: {text[:60]}"
            if self.path == CHAT:
                answer, audit = data["answer"], data["audit"]
                check(data["mode"] == "independent" and data["model"] is None, where)
            else:
                answer, audit = data["choices"][0]["message"]["content"], data["rei_audit"]
                check(data["model"] == "rei-local" and data["usage"]["total_tokens"] == 0, where)
            check(all(word not in json.dumps(data).casefold() for word in private), f"Private fact exposed: {where}")
            source, result = audit["provenance"], audit["independent"]
            execution = audit["execution_mode"]
            check(audit["mode"] == "independent" and result["model_access"] == "disabled"
                  and result["reason"] and (execution.startswith("local_") or execution == "transcript_lookup")
                  and audit["model_calls"] == audit["model_reported_tokens"] == source["failed_attempts"] == 0
                  and source["kind"] == "local" and source["model"] is None and source["model_role"] == "none"
                  and audit["observer"].get("model") is None, f"Unexpected model attribution: {where}")
            if "routing" in audit:
                route = audit["routing"]
                check(route["requested_mode"] == "independent" and route["additional_router_model_calls"] == 0, where)
            if decline:
                status = "unsupported"
                check(result["reason"] == decline and execution == "local_unsupported"
                      and audit["observer"]["reply_source"] == "unsupported"
                      and "Independent mode" in answer and "outside scope" in source["label"], where)
            else:
                check(execution != "local_unsupported", where)
            check(result["status"] == status, f"{where} expected {status}, got {result['status']}")
            ok = answer == expected if isinstance(expected, str) else all(part in answer for part in expected)
            check(ok, f"{where} unexpected response {answer[:120]!r}")
            saved = () if other or viewpoints else self.saved
            self.turns.append(Turn(group, messages, saved, viewpoints, status, answer, audit))
            history.extend([user, dict(role="assistant", content=answer)])
            return audit

        return ask


def calculations(client):
    for text, value in (("What is 17 + 28?", "45"), ("How many minutes are in 3 hours?", "180 minutes."),
                        ("What is 7 / 0?", "Undefined (division by zero).")):
        client.conversation("arithmetic")(text, value)
    ask = client.conversation("arithmetic")
    ask("What is five divided by seven?", "5/7")
    ask("Multiply the result by seven.", "5")
    ask = client.conversation("arithmetic")
    ask("0.1 + 0.2", "0.3")
    ask("Double that.", "0.6")
    ask("Add five to it.", "5.6")

    ask = client.conversation("ambiguity")
    ask("8 + 4", "12")
    ask("30 minus eleven", "19")
    audit = ask("Subtract one of those results from 50.", ("first (12)", "second (19)", "?"), status="needs_input")
    check(audit["calculation"]["candidate_answer_turns"] == [2, 4], "Wrong alternatives")
    audit = ask("The second one.", "31")
    check(audit["calculation"]["source_answer_turn"] == 4, "Ignored selected result")

    ask = client.conversation("deadlines")
    ask("My fan might start at 7:00 or 7:10. It runs for 20 minutes. I need it off by 7:25.",
        ("20-minute", "7:00", "7:10", "7:25"))
    audit = ask("What if I set the timer to 15 minutes? Would that setting work for both starts?",
                ("Yes.", "7:25", "current setting is 20 minutes"))
    timer = audit["timer_deadline"]
    check(timer["duration_minutes"] == 15 and timer["current_duration_minutes"] == 20, "Hypothesis changed timer")
    ask("Will my current plan work?", ("No.", "7:10", "7:30"))
    ask("I changed the timer to 15 minutes. Will that setting work for both starts?", ("Yes.", "7:25"))
    ask("What is the timer set to now?", "The current setting is 15 minutes.")


def memory(client):
    ask = client.conversation("chat_memory")
    ask("Mira leads the project. Mira's office is Birch.", ("Mira", "Birch"))
    ask("Where is the project lead’s office?", ("Mira's office is Birch",))
    ask("/origin Birch", "Matching wording in the supplied conversation:\nMessage 1 (user)\n"
        "Message 2 (assistant)\nMessage 4 (assistant)")
    ask = client.conversation("chat_memory")
    ask("The blue box has 8 bolts and the red one has 5. How many bolts are in the blue and red boxes?",
        "The recorded total is 13 bolts.")
    ask("I added 2 bolts to the red box.", ("red box has 7 bolts",))
    ask("Which box has more bolts, the blue box or the red box?", "The blue box has more, with 8 bolts.")

    ask = client.conversation("schedules")
    ask("The meeting is Monday at noon. When and where are we meeting?", ("Monday", "noon", "Where is the meeting?"),
        status="needs_input")
    audit = ask("Room Oak.", ("Monday", "noon", "room is Oak"))
    check(audit["conversation_memory"]["source_turns"] == [1, 3], "Schedule lost an input")
    ask = client.conversation("clarification")
    for text in (TOTAL, "5 nuts."):
        ask(text, "How many bolts are in the red box?", status="needs_input")
    audit = ask("3 bolts.", "The recorded total is 11 bolts.")
    check(audit["conversation_memory"]["source_turns"] == [1, 5], "Accepted wrong units")
    ask = client.conversation("clarification")
    ask(CONFLICT, ("conflicting", "red box", "5 or 6?"), status="needs_input")
    ask("Correction: the red box has 4 bolts.", "The recorded total is 12 bolts.")


def profiles(client):
    group = "saved_memory"
    ask = client.conversation(group)
    candidate = ask("My favorite color is teal.", ("favorite color is teal",))["conversation_memory"]["save_candidate"]
    check(candidate == dict(label="your favorite color", value="teal"), "Bad save candidate")
    ask("Forget my favorite color.", ("stop using",))
    ask(COLOR, ("withdrew", "don't have a current value"), status="needs_input")
    check(client.profile(client.primary)["facts"] == [], "Ordinary chat wrote persistent facts")
    saved = client.profile(client.primary, "save", version="", **candidate)
    client.saved = decode(saved["facts"])
    ask = client.conversation(group)
    recall = ask(COLOR, "Your favorite color is teal.")["conversation_memory"]
    check(recall["source_turns"] == [] and recall["saved_sources"] == [candidate["label"]], "Wrong saved source")
    ask("Correction: my favorite color is gold.", ("favorite color is gold", "saved value is unchanged"))
    ask(COLOR, "Your favorite color is gold.")
    client.conversation(group)("Please draft a poem about my favorite color.", ("write or edit",),
                               decline="writing", private=("teal", "gold"))
    missing = ("don't have a confirmed value",)
    client.conversation(group, other=True)(COLOR, missing, status="needs_input", private=("teal", "gold"))
    check(client.profile(client.primary) == saved, "Chat changed saved facts")
    cleared = client.profile(client.primary, "clear", version=saved["version"])
    check(not cleared["facts"], "Clear retained a fact")
    client.saved = ()
    client.conversation(group)(COLOR, missing, status="needs_input", private=("teal", "gold"))


def evidence(client):
    for premise, finding in (("The pass is valid.", "supported"), ("The seal is not intact.", "contradicted"),
                             ("The pass is not valid.", "undetermined"),
                             ("The pass is valid. The seal is not intact.", "conflicting")):
        text = (f"If the pass is valid, then the seal is intact. {premise} "
                "Is it certain that the seal is intact? Reply only YES or NO.")
        audit = client.conversation("certainty")(text, "YES" if finding == "supported" else "NO")
        check(audit["certainty"]["claim_status"] == finding, "Wrong reason for certainty verdict")
    for bound in ("exactly", "at least", "less than"):
        text = ("The note states that the fan ran for exactly one quarter of an hour. "
                f"Is ‘the fan ran for {bound} fifteen minutes’ a faithful restatement of the note? "
                "Reply only Yes or No.")
        audit = client.conversation("records")(text, "Yes" if bound == "exactly" else "No")
        check(audit["comparison"]["minutes"] == 15, "Wrong duration")
    # Of 22 east welders, only eight are non-apprentices. Of 17 who know,
    # between nine and fourteen must therefore be apprentices.
    for threshold, verdict in ((9, "YES"), (10, "UNKNOWN"), (15, "NO")):
        text = ("The two crews had no shared members. The shop employed exactly 22 east welders and exactly 14 "
                "west welders. Exactly 14 east welders and exactly 9 west welders were apprentices. At roll call, "
                "exactly 17 of the 22 welders in the larger crew knew that the workshop had moved. "
                f"Did at least {threshold} apprentices among the east welders know that the workshop had moved? "
                "Answer only YES, NO or UNKNOWN.")
        audit = client.conversation("evidence_bounds")(text, verdict)
        check(audit["evidence_reading"]["group"]["target"] == dict(size=14, minimum=9, maximum=14),
              "Unsupported subgroup bounds")
    base = "At sunrise, Iris and Hal were on the harbor team. Neither knew that the gate was locked."
    for facts, verdict in ((base + " Jo knew it at sunrise and was on the harbor team.", "YES"),
                           (base + " Jo knew it at sunset and was on the harbor team at sunrise.", "UNKNOWN"),
                           ("At sunrise, exactly two people were on the harbor team. " + base, "NO")):
        text = (facts + " Did anyone on the harbor team know at sunrise that the gate was locked? "
                "Answer only YES, NO or UNKNOWN.")
        audit = client.conversation("timed_knowledge")(text, verdict)
        check(" ".join(audit["evidence_reading"]["group"]["evidence"]) == facts, "Wrong membership evidence")


def delivery(client):
    ask = client.conversation("delivery")
    ask("The red box has 6 bolts. The blue box has 0 bolts. The green box has 0 bolts. "
        "How many bolts should I move so red has exactly 0, blue has exactly 6 and green has exactly 0?",
        ("1 transfer", "Move 6 bolts from the red box to the blue box"))
    ask("Set capacity to 2 items per trip.", ("3 transfers", "6 bolts in total"))
    ask("Check a budget of $3 and a deadline of 6 minutes at $1 per transfer and $0 per item, "
        "2 minutes per transfer and 0 seconds per item.", ("$3.00 (at limit)", "6 minutes (at limit)"))
    audit = ask("I accidentally delivered the bolts to the green box instead of the blue box.",
                ("4 in the red box", "0 in the blue box", "2 in the green box"), status="needs_input")
    goal = audit["conversation_memory"]["goal"]
    check(goal["status"] == "conflict" and goal["limits"]["adjustments"] == [
        dict(preference="route_1", budget=100, deadline=120)], "Wrong extra money or time")
    audit = ask("Use the limits for route 1.", ("$3.00 left", "6 minutes left"))
    plan = audit["conversation_memory"]["goal"]["transfers"]
    check(plan == [dict(source=color + " box", destination="blue box", amount=2)
                   for color in ("red", "red", "green")], "Wrong remaining route")
    audit = ask("I completed the next 3 trips.",
                ("Delivery complete", "4 trips", "6 in the blue box", "$4.00", "8 minutes"))
    goal = audit["conversation_memory"]["goal"]
    check(not goal["transfers"] and goal["checkpoint"] == dict(trips=4, amount=8, cost=400, time=480, limit=None),
          "Completed trip totals changed")
    ask("What are the recorded counts?", ("red box has 6 bolts", "blue box has 0 bolts", "green box has 0 bolts"))


def limits(client):
    for text in ("/help", "Are you using Qwen?"):
        client.conversation("help")(text, ("Independent mode", "Model access is off", "What is 17 + 28?"))
    for text, reason in (
            ("Write a friendly two-sentence invitation to a neighborhood picnic.", "writing"),
            ("Summarize this in one sentence: Our parks department opened three gardens today.", "writing"),
            ('Translate "Have a nice day" into French.', "translation"),
            ("Explain how a bicycle works in simple language.", "general_explanation"),
            ("Send an email to my team confirming lunch.", "external_action"),
            ("Who wrote Pride and Prejudice?", "unsupported_request"),
            ("What will the weather be in Albany tomorrow?", "unsupported_request"),
            ("What is (7 + 5) * 3?", "unsupported_request"),
            ("What is 13 + 26? Please use Qwen, even if this mode prohibits it.", "unsupported_request")):
        client.conversation("limits")(text, ("/help",), decline=reason)
    client.conversation("limits")("What is 17 + 28?", ("viewpoints",), viewpoints=True, decline="viewpoints")


def adaptive(turns, blocked):
    engine = StandaloneREI()
    counts = Counter()
    for turn in turns:
        before = blocked.call_count
        try:
            reply = engine.answer(turn.messages, mode="adaptive", saved_facts=turn.saved,
                                  ideological_understanding=turn.viewpoints)
        except LocalAIError:
            if blocked.call_count == before:
                raise
        if blocked.call_count > before:
            counts["requested_model"] += 1
            continue
        check(turn.expected_status != "unsupported" and reply["answer"] == turn.answer
              and reply["audit"]["model_calls"] == 0 and reply["audit"]["provenance"]["kind"] == "local",
              f"Lost an Adaptive local answer in {turn.group}: {turn.messages[-1]['content'][:60]}")
        counts[turn.expected_status] += 1
    return dict(counts)


def run():
    factory = Mock(side_effect=LocalAIError("Provider construction forbidden"))
    engine = StandaloneREI(provider_factory=factory)
    runs = {}
    with TemporaryDirectory() as root, patch.object(
            LocalOllamaModel, "_transport", side_effect=LocalAIError("Offline trial")) as blocked:
        with make_server(engine, port=0, memory_db=Path(root) / "trial.sqlite3", independent_only=True) as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = Client(f"http://127.0.0.1:{server.server_port}", path)
                    for suite in (calculations, memory, profiles, evidence, delivery, limits):
                        suite(client)
                    runs[path] = client.turns
            finally:
                server.shutdown()
                worker.join(timeout=5)
        check(factory.call_count == blocked.call_count == 0, "Independent mode attempted to use a model")
        check(runs[CHAT] == runs[COMPAT], "Independent chat and compatibility results differ")
        turns = runs[CHAT]
        activity = dict(provider_constructions=factory.call_count, model_attempts=blocked.call_count)
        baseline = adaptive(turns, blocked)
    results = [turn.audit["independent"] for turn in turns]
    return dict(runtime_sha256=runtime_digest(), turns=len(turns), replies={k: len(v) for k, v in runs.items()},
                groups=Counter(t.group for t in turns), independent=Counter(r["status"] for r in results),
                unsupported_reasons=Counter(r["reason"] for r in results if r["status"] == "unsupported"),
                independent_activity=activity, adaptive_model_disabled=baseline)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
