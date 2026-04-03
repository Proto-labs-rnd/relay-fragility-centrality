# Contributing

## Setup
```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e . pytest
```

## Development loop
```bash
python3 -m pytest
PYTHONPATH=src python3 -m relay_fragility_centrality rank
```

## Guidelines
- keep graphs acyclic and qualities/weights within `[0, 1]`
- add descriptive tests for every new metric or heuristic
- update README and CHANGELOG whenever the CLI or graph schema changes
