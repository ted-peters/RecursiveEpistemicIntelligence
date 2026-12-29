"""Entrypoint: python -m rei0.local_ai_cli (serve | ask | doctor | timer-profile).

Independent mode runs without Ollama. Model-backed modes use a separate
Ollama installation or the optional Docker Compose bundle.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from .local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
from .memory_store import MemoryStoreError


def _model_disabled():
    """Keep the dedicated launcher disconnected even if a new route requests a model."""
    raise LocalAIError("Model access is disabled in Independent mode.")


def main(argv=None) -> int:
    p=argparse.ArgumentParser(description="REI standalone local AI chat runtime")
    p.add_argument("--model",default=os.getenv("REI_MODEL","qwen3:4b-instruct"))
    p.add_argument("--ollama-url",default=os.getenv(
        "REI_OLLAMA_URL","http://127.0.0.1:11434"))
    sub=p.add_subparsers(dest="action",required=True)
    server=sub.add_parser("serve",help="Run local browser chat and HTTP API")
    server.add_argument("--host",default="127.0.0.1")
    server.add_argument("--port",type=int,default=7861)
    server.add_argument("--independent-only", action="store_true",
                        help="Disable language model access and accept only Independent mode on both chat APIs")
    server.add_argument("--memory-db", type=Path,
                        help="Enable explicitly saved facts for local browser profiles in this SQLite file")
    server.add_argument("--allow-remote-bind",action="store_true",
                        help="Unsafe without an external proxy/access boundary; Docker publishes only loopback")
    ask=sub.add_parser("ask",help="Ask one question and print a response")
    ask.add_argument("question",help="The question to investigate")
    ask.add_argument("--mode",choices=("rei","direct","adaptive","independent"),default="adaptive",
                     help="Use independent for local answers without language model calls")
    ask.add_argument("--ideological-understanding", action="store_true",
                     help="Compare viewpoints, priorities, and factual assumptions")
    ask.add_argument("--json",action="store_true",help="Also print audit in machine-readable JSON")
    timer=sub.add_parser("timer-profile", help="Predict elapsed minutes from a saved timer profile")
    timer.add_argument("profile", type=Path, help="JSON file of measured timer settings and durations")
    timer.add_argument("minutes", type=int, help="Requested whole minutes (1-60)")
    sub.add_parser("doctor",help="Check model-server connectivity and downloaded tags")
    args=p.parse_args(argv)
    if args.action=="timer-profile":
        from .timer_learning import TimerLearner
        try:
            learner = TimerLearner.from_profile(json.loads(args.profile.read_text(encoding="utf-8")))
            elapsed = learner.predict(args.minutes)
        except (OSError, ValueError) as exc:
            print(f"Timer profile error: {exc}", file=sys.stderr)
            return 2
        if elapsed is not None:
            print(f"A {args.minutes}-minute setting is predicted to run for {elapsed} minutes.")
        elif learner.candidate_count:
            print("Unknown. The rules that fit these observations predict different durations.")
        else:
            print("Unknown. None of the supported timer rules fit these observations.")
        return 0
    try:
        if args.action=="doctor":
            provider=LocalOllamaModel(model=args.model,endpoint=args.ollama_url)
            result=provider.doctor()
            print(json.dumps(result,indent=2))
            return 0 if result["model_downloaded"] else 2
        independent = args.mode == "independent" if args.action == "ask" else args.independent_only
        if independent:
            engine = StandaloneREI(provider_factory=_model_disabled)
        else:
            engine = StandaloneREI(model=args.model, endpoint=args.ollama_url)
        if args.action=="ask":
            answer=engine.answer([{"role":"user","content":args.question}],
                                 mode=args.mode,
                                 ideological_understanding=args.ideological_understanding)
            if args.json:
                print(json.dumps(answer,indent=2,ensure_ascii=False))
            else:
                audit = answer["audit"]
                source = audit["provenance"]
                # Keep the original model-answer heading on stdout. The audit
                # identifies the model and its role independently on stderr.
                label = "Model response" if source["kind"] == "model" else source["label"]
                print(audit.get("note", answer["verification_notice"]) + "\n\n" + label + "\n" + answer["answer"])
                calls = audit["model_calls"]
                model = f" · {source['model']}" if source["model"] else ""
                kind = "language model" if "neural" in audit else "model"
                print(f"\n[REI audit{model} · {calls} {kind} {'call' if calls == 1 else 'calls'}"
                      f" · {audit['model_reported_tokens']} tokens reported]\n{source['explanation']}",
                      file=sys.stderr)
            return 0
        from .local_ai_server import make_server
        srv=make_server(engine,host=args.host,port=args.port,
                        allow_remote_bind=args.allow_remote_bind, memory_db=args.memory_db,
                        independent_only=args.independent_only)
        try:
            print("REI Local AI listening at http://127.0.0.1:"+str(srv.server_port)+"/",
                  flush=True)
            if independent:
                print("Independent mode only. Model access is disabled for language providers.", flush=True)
            else:
                print("Independent mode needs no model. Model-backed requests use Ollama with", args.model,
                      flush=True)
            srv.serve_forever(poll_interval=.3)
        except KeyboardInterrupt:
            return 0
        finally:
            srv.server_close()
        return 0
    except (LocalAIError, MemoryStoreError) as exc:
        print("REI local AI error:",str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
