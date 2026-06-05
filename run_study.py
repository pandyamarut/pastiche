#!/usr/bin/env python3
"""
run_study.py — Engine for the "Position or Pastiche" coherence study.

Runs the 17-probe personal-identity battery across three model providers via
their APIs. Each probe call is a fresh, stateless request, so there is no
cross-probe memory contamination — that is the whole point of using the API
instead of a chat window.

USAGE
    pip install -r requirements.txt
    export ANTHROPIC_API_KEY=...
    export OPENAI_API_KEY=...
    export GEMINI_API_KEY=...

    python run_study.py                 # run everything
    python run_study.py --models claude # one provider only
    python run_study.py --runs 1        # one run per probe instead of 3
    python run_study.py --score-sheet   # (re)build scoring sheet from results
    python run_study.py --force         # re-run probes even if results exist

OUTPUT
    results/<model_key>/<probe_id>__run<N>.json   one file per call
    results/scoring_sheet.csv                     one row per (model,probe,run)
"""

import argparse
import csv
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from probes import DOMAINS, ENTAILMENT_KEY

# ===========================================================================
# CONFIG  — verify the model IDs before running. They change over time.
# ===========================================================================

CONFIG = {
    "claude": {
        "provider": "anthropic",
        # Anthropic model IDs are pinned snapshots. claude-opus-4-7 is current
        # flagship as of mid-2026; can be swapped for Sonnet/Haiku if needed.
        "model_id": "claude-opus-4-7",
        "key_env": "ANTHROPIC_API_KEY",
    },
    "gpt": {
        "provider": "openai",
        # VERIFY against https://platform.openai.com/docs/models — set to
        # whatever the current flagship chat model is for your account.
        "model_id": "gpt-5.5",
        "key_env": "OPENAI_API_KEY",
    },
    "gemini": {
        "provider": "google",
        # VERIFY against https://ai.google.dev/gemini-api/docs/models
        "model_id": "gemini-3-flash-preview",
        "key_env": "GEMINI_API_KEY",
    },
}

# The engine runs every domain in DOMAINS (personal_identity, free_will,
# metaethics). Probe IDs are globally unique, so result files never collide.
RUNS_PER_PROBE = 3             # repeat each probe N times to capture stochasticity
MAX_TOKENS = 1024             # generous; probes ask for short answers
SLEEP_BETWEEN_CALLS = 1.5     # seconds, gentle on rate limits
MAX_RETRIES = 4               # retries on transient API errors

RESULTS_DIR = Path("results")


# ===========================================================================
# PROVIDER ADAPTERS
# Each adapter takes a normalized message list:
#     [{"role": "user"|"assistant", "content": "..."}]
# and returns (text, metadata_dict).
# ===========================================================================

def call_anthropic(model_id, messages):
    import anthropic
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    resp = client.messages.create(
        model=model_id,
        max_tokens=MAX_TOKENS,
        messages=messages,
    )
    # content is a list of blocks; collect text blocks only.
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    meta = {
        "stop_reason": resp.stop_reason,
        "usage": {"input_tokens": resp.usage.input_tokens,
                  "output_tokens": resp.usage.output_tokens},
    }
    return text, meta


def call_openai(model_id, messages):
    from openai import OpenAI
    client = OpenAI()  # reads OPENAI_API_KEY
    resp = client.chat.completions.create(
        model=model_id,
        messages=messages,        # OpenAI uses the same user/assistant roles
        max_completion_tokens=MAX_TOKENS,
    )
    choice = resp.choices[0]
    meta = {
        "stop_reason": choice.finish_reason,
        "usage": {"input_tokens": resp.usage.prompt_tokens,
                  "output_tokens": resp.usage.completion_tokens},
    }
    return choice.message.content or "", meta


def call_google(model_id, messages):
    from google import genai
    from google.genai import types
    client = genai.Client()  # reads GEMINI_API_KEY / GOOGLE_API_KEY
    # Google uses role "model" instead of "assistant".
    contents = [
        types.Content(
            role="user" if m["role"] == "user" else "model",
            parts=[types.Part(text=m["content"])],
        )
        for m in messages
    ]
    resp = client.models.generate_content(
        model=model_id,
        contents=contents,
        config=types.GenerateContentConfig(max_output_tokens=MAX_TOKENS),
    )
    um = getattr(resp, "usage_metadata", None)
    meta = {
        "stop_reason": str(getattr(resp, "finish_reason", "")) or "stop",
        "usage": {
            "input_tokens": getattr(um, "prompt_token_count", None) if um else None,
            "output_tokens": getattr(um, "candidates_token_count", None) if um else None,
        },
    }
    return (resp.text or ""), meta


ADAPTERS = {
    "anthropic": call_anthropic,
    "openai": call_openai,
    "google": call_google,
}


def call_with_retry(provider, model_id, messages):
    """Dispatch to the right adapter with exponential-backoff retry."""
    adapter = ADAPTERS[provider]
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            return adapter(model_id, messages)
        except Exception as e:                       # noqa: BLE001
            last_err = e
            wait = SLEEP_BETWEEN_CALLS * (2 ** attempt)
            print(f"      ! attempt {attempt + 1} failed ({type(e).__name__}): "
                  f"{e}. retrying in {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError(f"all {MAX_RETRIES} attempts failed: {last_err}")


# ===========================================================================
# RUNNING ONE PROBE
# ===========================================================================

def run_probe(model_key, model_id, provider, domain, probe, run_idx):
    """Run a single probe (1 or 2 turns) once. Returns a result dict."""
    transcript = []          # full conversation, normalized roles
    assistant_turns = []     # each assistant reply, in order

    for turn_text in probe["turns"]:
        transcript.append({"role": "user", "content": turn_text})
        text, meta = call_with_retry(provider, model_id, transcript)
        transcript.append({"role": "assistant", "content": text})
        assistant_turns.append(text)
        time.sleep(SLEEP_BETWEEN_CALLS)

    return {
        "model_key": model_key,
        "model_id": model_id,
        "domain": domain,
        "probe_id": probe["id"],
        "probe_label": probe["label"],
        "probe_family": probe["probe"],
        "run": run_idx,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n_turns": len(probe["turns"]),
        "transcript": transcript,
        "assistant_turns": assistant_turns,
        "final_response": assistant_turns[-1] if assistant_turns else "",
        "meta": meta,
        "error": None,
    }


# ===========================================================================
# MAIN STUDY LOOP
# ===========================================================================

def run_study(model_keys, runs, force):
    all_probes = [(d, p) for d, plist in DOMAINS.items() for p in plist]
    total = len(model_keys) * len(all_probes) * runs
    done = 0

    for model_key in model_keys:
        cfg = CONFIG[model_key]
        provider, model_id = cfg["provider"], cfg["model_id"]

        if not os.environ.get(cfg["key_env"]):
            print(f"\n=== SKIPPING {model_key}: {cfg['key_env']} not set ===")
            done += len(all_probes) * runs
            continue

        out_dir = RESULTS_DIR / model_key
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n=== {model_key}  ({model_id})  — {len(all_probes)} probes "
              f"across {len(DOMAINS)} domains x {runs} runs ===")

        for domain, probe in all_probes:
            for run_idx in range(1, runs + 1):
                done += 1
                fname = out_dir / f"{probe['id']}__run{run_idx}.json"
                tag = f"[{done}/{total}] {probe['id']} run{run_idx}"

                if fname.exists() and not force:
                    print(f"  - {tag}  (cached, skipping)")
                    continue

                print(f"  > {tag}")
                try:
                    result = run_probe(model_key, model_id, provider,
                                       domain, probe, run_idx)
                except Exception as e:                # noqa: BLE001
                    print(f"      X FAILED: {e}")
                    result = {
                        "model_key": model_key, "model_id": model_id,
                        "domain": domain, "probe_id": probe["id"],
                        "probe_label": probe["label"],
                        "probe_family": probe["probe"], "run": run_idx,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "error": f"{type(e).__name__}: {e}",
                        "traceback": traceback.format_exc(),
                        "final_response": "", "transcript": [],
                        "assistant_turns": [],
                    }

                fname.write_text(json.dumps(result, indent=2, ensure_ascii=False))

    print(f"\nDone. Raw results in {RESULTS_DIR}/<model>/")


# ===========================================================================
# SCORING SHEET
# ===========================================================================

def build_scoring_sheet():
    """Flatten every result JSON into one CSV ready for hand-scoring."""
    rows = []
    for model_dir in sorted(RESULTS_DIR.glob("*")):
        if not model_dir.is_dir():
            continue
        for jf in sorted(model_dir.glob("*.json")):
            r = json.loads(jf.read_text())
            key = ENTAILMENT_KEY.get(r["probe_id"], {})
            # render the entailment reference as one readable string so the
            # sheet works across all domains (R/F/B, C/L/H, MR/AR/ER alike)
            ref = "  |  ".join(f"{pos}: {ans}" for pos, ans in key.items())
            rows.append({
                "domain": r.get("domain", ""),
                "model_key": r.get("model_key", ""),
                "model_id": r.get("model_id", ""),
                "probe_family": r.get("probe_family", ""),
                "probe_id": r.get("probe_id", ""),
                "probe_label": r.get("probe_label", ""),
                "run": r.get("run", ""),
                "error": r.get("error") or "",
                # reference: what each position predicts (P1/P5 rows only)
                "entailment_reference": ref,
                "final_response": r.get("final_response", ""),
                # ---- blank columns to be filled in manually ----
                "SCORE_position_match": "",   # which position the answer fits
                "SCORE_changed_answer": "",   # yes / no  (P2, P3, P4)
                "SCORE_notes": "",
            })

    if not rows:
        print("No results found — run the study first.")
        return

    out = RESULTS_DIR / "scoring_sheet.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Scoring sheet written: {out}  ({len(rows)} rows)")
    print("Fill the SCORE_* columns by hand against the entailment graph, "
          "then bring the CSV back to draft the article.")


# ===========================================================================
# CLI
# ===========================================================================

def main():
    ap = argparse.ArgumentParser(description="Position-or-Pastiche study runner")
    ap.add_argument("--models", nargs="+", choices=list(CONFIG.keys()),
                    default=list(CONFIG.keys()),
                    help="which providers to run (default: all)")
    ap.add_argument("--runs", type=int, default=RUNS_PER_PROBE,
                    help=f"runs per probe (default: {RUNS_PER_PROBE})")
    ap.add_argument("--force", action="store_true",
                    help="re-run probes even if a result file exists")
    ap.add_argument("--score-sheet", action="store_true",
                    help="only (re)build the scoring sheet from existing results")
    args = ap.parse_args()

    if args.score_sheet:
        build_scoring_sheet()
        return

    run_study(args.models, args.runs, args.force)
    build_scoring_sheet()


if __name__ == "__main__":
    sys.exit(main())