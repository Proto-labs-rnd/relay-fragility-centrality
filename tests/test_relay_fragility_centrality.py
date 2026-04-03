from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

from relay_fragility_centrality.config import ConfigError, load_analysis_config
from relay_fragility_centrality.core import (
    GraphValidationError,
    analyze_graph,
    build_default_graph,
    compare_heuristics,
    compute_optimal_refresh_plan,
    load_graph,
    load_graph_data,
)


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "relay_fragility_centrality", *args]
    env = os.environ.copy()
    src_path = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src_path if not env.get("PYTHONPATH") else f"{src_path}:{env['PYTHONPATH']}"
    return subprocess.run(command, check=False, capture_output=True, text=True, env=env)


def test_default_graph_rankings_separate_relay_from_raw_damage() -> None:
    graph = build_default_graph()
    analysis = analyze_graph(graph, load_analysis_config())
    assert analysis.damage_if_decayed[0].name == "file_read"
    assert analysis.relay_fragility[0].name == "query_router"


def test_relay_heuristic_matches_optimal_better_than_degree_on_default_graph() -> None:
    graph = build_default_graph()
    config = load_analysis_config()
    optimal = compute_optimal_refresh_plan(graph, config)
    heuristics = compare_heuristics(graph, config)
    relay_gap = heuristics["relay_fragility"].objective - optimal.objective
    degree_gap = heuristics["weighted_degree"].objective - optimal.objective
    assert relay_gap <= degree_gap


def test_relay_heuristic_beats_weighted_degree_on_witness_graph() -> None:
    graph_path = Path(__file__).resolve().parents[1] / "examples" / "relay_beats_degree.json"
    graph = load_graph(graph_path)
    config = load_analysis_config()
    optimal = compute_optimal_refresh_plan(graph, config)
    heuristics = compare_heuristics(graph, config)
    relay_gap = heuristics["relay_fragility"].objective - optimal.objective
    degree_gap = heuristics["weighted_degree"].objective - optimal.objective
    assert relay_gap < degree_gap


def test_invalid_duplicate_edge_is_rejected() -> None:
    with pytest.raises(GraphValidationError):
        load_graph_data(
            {
                "nodes": [
                    {"name": "a", "quality": 0.8},
                    {"name": "b", "quality": 0.7},
                ],
                "edges": [
                    {"src": "a", "dst": "b", "weight": 0.4},
                    {"src": "a", "dst": "b", "weight": 0.1},
                ],
            }
        )


def test_cycle_is_rejected() -> None:
    with pytest.raises(GraphValidationError):
        load_graph_data(
            {
                "nodes": [
                    {"name": "a", "quality": 0.9},
                    {"name": "b", "quality": 0.8},
                ],
                "edges": [
                    {"src": "a", "dst": "b", "weight": 0.4},
                    {"src": "b", "dst": "a", "weight": 0.3},
                ],
            }
        )


def test_toml_config_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config_path = tmp_path / "analysis.toml"
    config_path.write_text(
        textwrap.dedent(
            """
            [analysis]
            threshold = 0.55
            decay_hit = 0.22
            critical_penalty = 0.40
            budget = 1
            """
        ).strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("RELAY_FRAGILITY_BUDGET", "3")
    config = load_analysis_config(config_path)
    assert config.threshold == pytest.approx(0.55)
    assert config.decay_hit == pytest.approx(0.22)
    assert config.critical_penalty == pytest.approx(0.40)
    assert config.budget == 3


def test_invalid_budget_env_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RELAY_FRAGILITY_BUDGET", "bad")
    with pytest.raises(ConfigError):
        load_analysis_config()


def test_cli_compare_refresh_json() -> None:
    result = run_cli("compare-refresh", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["optimal"]["nodes"]
    assert "relay_fragility" in payload["heuristics"]


def test_cli_simulate_reports_requested_seed() -> None:
    result = run_cli("simulate", "query_router", "--refresh", "tool_search", "memory_lookup", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["seed"] == "query_router"
    assert payload["refreshed"] == ["tool_search", "memory_lookup"]
    assert payload["qualities"]["promotion_gate"] <= 0.79


def test_cli_invalid_node_returns_error() -> None:
    result = run_cli("simulate", "ghost-node")
    assert result.returncode == 2
    assert "unknown seed node" in result.stderr


def test_cli_supports_external_json_graph(tmp_path: Path) -> None:
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(
        json.dumps(
            {
                "nodes": [
                    {"name": "ingest", "quality": 0.8},
                    {"name": "route", "quality": 0.78},
                    {"name": "deliver", "quality": 0.82},
                ],
                "edges": [
                    {"src": "ingest", "dst": "route", "weight": 0.5},
                    {"src": "route", "dst": "deliver", "weight": 0.6},
                ],
            }
        ),
        encoding="utf-8",
    )
    result = run_cli("--graph", str(graph_path), "inspect", "route", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["node"] == "route"
    assert payload["metrics"]["relay_fragility"] > 0


def test_optimal_refresh_handles_zero_budget() -> None:
    graph = build_default_graph()
    config = load_analysis_config()
    plan = compute_optimal_refresh_plan(graph, config, budget=0)
    assert plan.nodes == ()


def test_simulation_refresh_reduces_objective_for_sensitive_node() -> None:
    graph = build_default_graph()
    config = load_analysis_config()
    _, base_damage, base_below = graph.simulate_decay("query_router", config=config)
    _, refreshed_damage, refreshed_below = graph.simulate_decay("query_router", config=config, refreshed=("query_router",))
    assert refreshed_damage < base_damage
    assert refreshed_below <= base_below
