# relay-fragility-centrality

Relay Fragility Centrality is a research-grade CLI and Python package for ranking the hidden middle-layer nodes that convert upstream decay into repeated downstream failures.

## Why it exists
Classic graph heuristics like degree or betweenness often highlight busy nodes, but they do not always identify the refresh targets that best reduce cascading damage in skill-quality graphs. This project asks a more operational question: **which relay nodes most improve the system if we protect them first?**

The built-in example graph reproduces the futures prototype result:
- strongest raw blast source: `file_read`
- strongest relay node: `query_router`
- heuristic validation: relay fragility matches weighted degree on the default graph

A second witness graph (`examples/relay_beats_degree.json`) is included to satisfy the stronger handoff criterion: relay fragility lands closer to the brute-force optimum than weighted degree on that graph.

## Features
- installable CLI with `--help`
- JSON and TOML graph loading
- TOML config + environment variable overrides
- relay fragility, weighted degree, betweenness proxy, descendant reach, and damage rankings
- brute-force optimal refresh plan for small DAGs
- heuristic comparison against the optimum
- Python API for embedding the analysis in other experiments

## Install
```bash
pip install -e .
```

## Quickstart
```bash
relay-fragility-centrality rank
relay-fragility-centrality compare-refresh --json
relay-fragility-centrality --graph examples/relay_beats_degree.json compare-refresh --json
relay-fragility-centrality simulate query_router --refresh tool_search memory_lookup
relay-fragility-centrality --graph examples/default_graph.json inspect query_router
```

## Configuration
You can provide analysis defaults through a TOML file:

```toml
[analysis]
threshold = 0.62
decay_hit = 0.28
critical_penalty = 0.25
budget = 2
```

Environment variables override file values:
- `RELAY_FRAGILITY_THRESHOLD`
- `RELAY_FRAGILITY_DECAY_HIT`
- `RELAY_FRAGILITY_CRITICAL_PENALTY`
- `RELAY_FRAGILITY_BUDGET`

## Graph format
### JSON
```json
{
  "nodes": [
    {"name": "file_read", "quality": 0.78},
    {"name": "query_router", "quality": 0.76}
  ],
  "edges": [
    {"src": "file_read", "dst": "query_router", "weight": 0.45}
  ]
}
```

### TOML
```toml
[[nodes]]
name = "file_read"
quality = 0.78

[[nodes]]
name = "query_router"
quality = 0.76

[[edges]]
src = "file_read"
dst = "query_router"
weight = 0.45
```

## CLI reference
### `rank`
Prints the top nodes for each metric.

### `compare-refresh`
Compares top-k heuristic picks against the brute-force optimal refresh plan.
- `--json` for machine-readable output

### `simulate <seed>`
Applies a decay event to one seed node and reports post-propagation quality.
- `--refresh node_a node_b ...`
- `--json`

### `inspect <node>`
Shows one node across all metrics.
- `--json`

Global options:
- `--graph PATH` — load `.json` or `.toml`
- `--config PATH` — TOML analysis config
- `--budget INT`
- `--threshold FLOAT`
- `--decay-hit FLOAT`
- `--critical-penalty FLOAT`
- `--log-level LEVEL`

## Python usage
```python
from relay_fragility_centrality import analyze_graph, build_default_graph, load_analysis_config

analysis = analyze_graph(build_default_graph(), load_analysis_config())
print(analysis.relay_fragility[:3])
print(analysis.optimal_refresh_plan)
```

## Architecture
- `src/relay_fragility_centrality/core.py` — graph model, simulation, ranking, brute-force comparison
- `src/relay_fragility_centrality/config.py` — TOML and environment configuration
- `src/relay_fragility_centrality/cli.py` — argparse interface
- `tests/` — unit + CLI coverage
- `examples/` — reproducible graph and config fixtures, including a witness graph where relay beats degree

## Validation
Run the test suite:
```bash
python3 -m pytest
```

Run the example:
```bash
PYTHONPATH=src python3 examples/basic_usage.py
```

## Limitations
- brute-force refresh search is intended for small graphs
- betweenness is a proxy, not a full shortest-path implementation
- designed for DAGs; cyclic graphs are rejected during validation

## Roadmap
- larger-graph approximation mode
- richer threshold models and per-node decay profiles
- calibration against more contagion toy graphs and future live datasets
