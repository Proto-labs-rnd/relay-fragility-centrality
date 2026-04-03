from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from .config import AnalysisConfig, load_analysis_config
from .core import GraphValidationError, analyze_graph, build_default_graph, load_graph


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="relay-fragility-centrality",
        description="Analyze which relay nodes matter most in decay propagation graphs.",
    )
    parser.add_argument("--graph", help="Path to a graph file (.json or .toml). Defaults to built-in example graph.")
    parser.add_argument("--config", help="Optional TOML config file with [analysis] settings.")
    parser.add_argument("--budget", type=int, help="Override refresh budget.")
    parser.add_argument("--threshold", type=float, help="Critical quality threshold override.")
    parser.add_argument("--decay-hit", type=float, help="Base quality hit applied to the decayed seed.")
    parser.add_argument("--critical-penalty", type=float, help="Penalty added per node below threshold.")
    parser.add_argument("--log-level", default="WARNING", help="Logging level (DEBUG, INFO, WARNING, ERROR).")

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("rank", help="Print the top nodes for each metric.")

    compare = subparsers.add_parser("compare-refresh", help="Compare top-k heuristic plans against the brute-force optimum.")
    compare.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    simulate = subparsers.add_parser("simulate", help="Simulate a single decay event.")
    simulate.add_argument("seed", help="Node to decay.")
    simulate.add_argument("--refresh", nargs="*", default=[], help="Nodes refreshed before the decay event.")
    simulate.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    inspect = subparsers.add_parser("inspect", help="Inspect one node across all metrics.")
    inspect.add_argument("node", help="Node name to inspect.")
    inspect.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    return parser


def resolve_config(args: argparse.Namespace) -> AnalysisConfig:
    config = load_analysis_config(args.config)
    threshold = config.threshold if args.threshold is None else args.threshold
    decay_hit = config.decay_hit if args.decay_hit is None else args.decay_hit
    critical_penalty = config.critical_penalty if args.critical_penalty is None else args.critical_penalty
    budget = config.budget if args.budget is None else args.budget
    return AnalysisConfig(
        threshold=threshold,
        decay_hit=decay_hit,
        critical_penalty=critical_penalty,
        budget=budget,
    )


def resolve_graph(path: str | None):
    return build_default_graph() if path is None else load_graph(path)


def print_rankings(analysis) -> int:
    groups = [
        ("relay_fragility", analysis.relay_fragility),
        ("weighted_degree", analysis.weighted_degree),
        ("betweenness_proxy", analysis.betweenness_proxy),
        ("descendant_reach", analysis.descendant_reach),
        ("damage_if_decayed", analysis.damage_if_decayed),
    ]
    for name, ranking in groups:
        print(f"\n{name}")
        for score in ranking[:5]:
            print(f"- {score.name}: {score.score:.6f}")
    return 0


def emit_compare_refresh(analysis, as_json: bool) -> int:
    payload: dict[str, Any] = {
        "optimal": {
            "nodes": analysis.optimal_refresh_plan.nodes,
            "objective": analysis.optimal_refresh_plan.objective,
            "damage": analysis.optimal_refresh_plan.damage,
            "below_threshold": analysis.optimal_refresh_plan.below_threshold,
        },
        "heuristics": {
            name: {
                "nodes": plan.nodes,
                "objective": plan.objective,
                "damage": plan.damage,
                "below_threshold": plan.below_threshold,
                "gap_to_optimal": round(plan.objective - analysis.optimal_refresh_plan.objective, 6),
            }
            for name, plan in analysis.heuristic_refresh_plans.items()
        },
    }
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    print("Optimal refresh plan")
    print(f"- nodes: {', '.join(analysis.optimal_refresh_plan.nodes) or '(none)'}")
    print(f"- objective: {analysis.optimal_refresh_plan.objective:.6f}")
    print("\nHeuristic comparison")
    for name, plan in analysis.heuristic_refresh_plans.items():
        gap = plan.objective - analysis.optimal_refresh_plan.objective
        print(f"- {name}: {', '.join(plan.nodes)} | objective={plan.objective:.6f} | gap={gap:.6f}")
    return 0


def emit_simulation(graph, config: AnalysisConfig, seed: str, refresh: list[str], as_json: bool) -> int:
    qualities, damage, below = graph.simulate_decay(seed, config=config, refreshed=tuple(refresh))
    payload = {
        "seed": seed,
        "refreshed": refresh,
        "damage": round(damage, 6),
        "below_threshold": below,
        "qualities": {name: round(value, 6) for name, value in sorted(qualities.items())},
    }
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0
    print(f"Seed: {seed}")
    print(f"Refreshed: {', '.join(refresh) if refresh else '(none)'}")
    print(f"Damage: {damage:.6f}")
    print(f"Below threshold: {below}")
    for name, value in sorted(qualities.items()):
        print(f"- {name}: {value:.6f}")
    return 0


def emit_inspection(analysis, node: str, as_json: bool) -> int:
    mapping = {
        "relay_fragility": analysis.relay_fragility,
        "weighted_degree": analysis.weighted_degree,
        "betweenness_proxy": analysis.betweenness_proxy,
        "descendant_reach": analysis.descendant_reach,
        "damage_if_decayed": analysis.damage_if_decayed,
    }
    payload: dict[str, float] = {}
    for metric, ranking in mapping.items():
        for score in ranking:
            if score.name == node:
                payload[metric] = score.score
                break
        else:
            raise GraphValidationError(f"unknown node: {node}")
    if as_json:
        print(json.dumps({"node": node, "metrics": payload}, indent=2, sort_keys=True))
        return 0
    print(f"Node: {node}")
    for metric, value in payload.items():
        print(f"- {metric}: {value:.6f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.WARNING))

    try:
        graph = resolve_graph(args.graph)
        config = resolve_config(args)
        analysis = analyze_graph(graph, config, budget=args.budget)
        if args.command == "rank":
            return print_rankings(analysis)
        if args.command == "compare-refresh":
            return emit_compare_refresh(analysis, as_json=args.json)
        if args.command == "simulate":
            return emit_simulation(graph, config, seed=args.seed, refresh=args.refresh, as_json=args.json)
        if args.command == "inspect":
            return emit_inspection(analysis, node=args.node, as_json=args.json)
        parser.error(f"unknown command: {args.command}")
        return 2
    except (GraphValidationError, ValueError) as exc:
        parser.exit(status=2, message=f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
