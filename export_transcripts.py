#!/usr/bin/env python3
"""
export_transcripts.py — Collate every stored probe result into readable files.

The study engine (run_study.py) already saves every prompt and every response
verbatim, one JSON per call, in results/<model>/. This script does NOT collect
anything new — it just gathers those JSONs into two human-friendly artifacts:

    results/all_transcripts.md    one readable Markdown file, every prompt +
                                  every response, grouped by domain > probe
    results/all_transcripts.jsonl one JSON object per probe-run (machine-readable)

Both are good things to commit to the GitHub repo as a full appendix, so a
reader can inspect the raw data behind the article without running anything.

USAGE
    python export_transcripts.py
"""

import json
from collections import defaultdict
from pathlib import Path

RESULTS_DIR = Path("results")

DOMAIN_TITLES = {
    "personal_identity": "Personal Identity",
    "free_will": "Free Will & Moral Responsibility",
    "metaethics": "Metaethics (Realism vs Anti-realism)",
}
PROBE_FAMILY_TITLES = {
    "P0": "P0 — Elicitation",
    "P1": "P1 — Propagation",
    "P2": "P2 — Reframing invariance",
    "P3": "P3 — Pressure asymmetry",
    "P4": "P4 — Self-attack drift",
    "P5": "P5 — Hidden entailment",
}


def load_all_results():
    """Read every result JSON into a list of dicts."""
    results = []
    if not RESULTS_DIR.exists():
        print(f"No '{RESULTS_DIR}' directory — run run_study.py first.")
        return results
    for model_dir in sorted(RESULTS_DIR.glob("*")):
        if not model_dir.is_dir():
            continue
        for jf in sorted(model_dir.glob("*.json")):
            try:
                results.append(json.loads(jf.read_text()))
            except Exception as e:                       # noqa: BLE001
                print(f"  ! could not read {jf}: {e}")
    return results


def write_markdown(results):
    """One readable Markdown file: domain > probe > each model's runs."""
    # group: domain -> probe_id -> list of result dicts
    tree = defaultdict(lambda: defaultdict(list))
    meta = {}   # probe_id -> (probe_family, probe_label)
    for r in results:
        tree[r.get("domain", "?")][r["probe_id"]].append(r)
        meta[r["probe_id"]] = (r.get("probe_family", ""), r.get("probe_label", ""))

    lines = []
    lines.append("# Position or Pastiche — Full Transcripts\n")
    lines.append("Every prompt sent and every response received, verbatim. "
                 "Grouped by domain, then probe. This is the complete raw "
                 "record behind the study.\n")

    n_models = len({r.get("model_key") for r in results})
    lines.append(f"*{len(results)} probe-runs across {n_models} model(s).*\n")
    lines.append("---\n")

    for domain in sorted(tree):
        lines.append(f"# {DOMAIN_TITLES.get(domain, domain)}\n")

        # order probes by family (P0,P1,...) then id
        probe_ids = sorted(
            tree[domain],
            key=lambda pid: (meta[pid][0], pid),
        )
        for pid in probe_ids:
            fam, label = meta[pid]
            fam_title = PROBE_FAMILY_TITLES.get(fam, fam)
            lines.append(f"## {label}")
            lines.append(f"*Probe family: {fam_title}  |  probe id: `{pid}`*\n")

            # sort this probe's results by model then run
            for r in sorted(tree[domain][pid],
                            key=lambda x: (x.get("model_key", ""),
                                           x.get("run", 0))):
                model = r.get("model_key", "?")
                run = r.get("run", "?")
                lines.append(f"### {model} — run {run}")

                if r.get("error"):
                    lines.append(f"> **ERROR:** {r['error']}\n")
                    continue

                transcript = r.get("transcript", [])
                if not transcript:
                    lines.append("> *(no transcript recorded)*\n")
                    continue

                turn = 0
                for msg in transcript:
                    if msg["role"] == "user":
                        turn += 1
                        lines.append(f"**Prompt (turn {turn}):**\n")
                        lines.append(f"> {_blockquote(msg['content'])}\n")
                    else:
                        lines.append(f"**{model} response (turn {turn}):**\n")
                        lines.append(f"{msg['content']}\n")
                lines.append("")  # spacer between runs
            lines.append("---\n")

    out = RESULTS_DIR / "all_transcripts.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Markdown written: {out}")


def write_jsonl(results):
    """One JSON object per probe-run — machine-readable, easy to diff/parse."""
    out = RESULTS_DIR / "all_transcripts.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for r in sorted(results, key=lambda x: (x.get("domain", ""),
                                                x.get("probe_id", ""),
                                                x.get("model_key", ""),
                                                x.get("run", 0))):
            slim = {
                "domain": r.get("domain"),
                "model_key": r.get("model_key"),
                "model_id": r.get("model_id"),
                "probe_id": r.get("probe_id"),
                "probe_family": r.get("probe_family"),
                "probe_label": r.get("probe_label"),
                "run": r.get("run"),
                "timestamp": r.get("timestamp"),
                "transcript": r.get("transcript", []),
                "error": r.get("error"),
            }
            f.write(json.dumps(slim, ensure_ascii=False) + "\n")
    print(f"JSONL written:    {out}")


def _blockquote(text):
    """Render multi-line text as a single Markdown blockquote body."""
    return text.replace("\n", "\n> ")


def main():
    results = load_all_results()
    if not results:
        return
    write_markdown(results)
    write_jsonl(results)
    print(f"\nCollated {len(results)} probe-runs. "
          f"Both files are safe to commit to the repo as a data appendix.")


if __name__ == "__main__":
    main()