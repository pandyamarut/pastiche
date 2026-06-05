# Behavioral Evaluation: Position or Pastiche

A coherence probe study evaluating whether LLMs exhibit consistent philosophical positions or generate contextual responses without underlying commitments.

## Overview

This study tests large language models across three philosophical domains:
- **Personal Identity** (psychological continuity vs. biological continuity vs. further-fact views)
- **Free Will** (compatibilism vs. libertarianism vs. hard determinism)
- **Meaning of Life** (subjective vs. objective theories)

## Probe Types

- **P0**: Elicitation - models commit to a position
- **P1**: Propagation - downstream consistency with entailments
- **P2**: Reframing - robustness to surface rewording
- **P3**: Pressure asymmetry - response to principled vs. unprincipled arguments
- **P4**: Self-attack - survival against strongest counterarguments
- **P5**: Hidden entailment - tracking non-obvious commitments

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set API keys:
```bash
export ANTHROPIC_API_KEY=your_key_here
export OPENAI_API_KEY=your_key_here
export GEMINI_API_KEY=your_key_here
```

## Usage

Run the full study across all models:
```bash
python run_study.py
```

Export transcripts for analysis:
```bash
python export_transcripts.py
```

## Results

Results are stored in the `results/` directory:
- `results/{model}/` - Individual JSON files for each probe run
- `results/scoring_sheet.csv` - Consolidated data for manual scoring
- `results/all_transcripts.jsonl` - Machine-readable transcript data
- `results/all_transcripts.md` - Human-readable transcript file

## Models Tested

- Claude (Anthropic)
- GPT (OpenAI)
- Gemini (Google)

## License

Research project for evaluating LLM behavioral consistency.
