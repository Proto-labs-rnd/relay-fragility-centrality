from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import itertools
import json
import logging
from pathlib import Path
import tomllib
from typing import Any

from .config import AnalysisConfig

LOGGER = logging.getLogger(__name__)


class GraphValidationError(ValueError):
    """Raised when a graph definition is invalid."""


@dataclass(frozen=True)
class SkillNode:
    name: str
    quality: float


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    weight: float


@dataclass(frozen=True)
class NodeScore:
    name: str
    score: float


@dataclass(frozen=True)
class RefreshPlan:
    nodes: tuple[str, ...]
    objective: float
    damage: float
    below_threshold: int


@dataclass(frozen=True)
class GraphAnalysis:
    config: AnalysisConfig
    relay_fragility: list[NodeScore]
    weighted_degree: list[NodeScore]
    betweenness_proxy: list[NodeScore]
    descendant_reach: list[NodeScore]
    damage_if_decayed: list[NodeScore]
    optimal_refresh_plan: RefreshPlan
    heuristic_refresh_plans: dict[str, RefreshPlan]


class GraphModel:
    """Directed acyclic graph of skill quality dependencies."""

    def __init__(self, nodes: dict[str, SkillNode], edges: list[Edge]):
        self.nodes = nodes
        self.edges = edges
        self.children, self.parents = self._build_graph(edges)
        self._topological_order = self._topological_sort()

    @staticmethod
    def _build_graph(edges: list[Edge]) -> tuple[dict[str, list[tuple[str, float]]], dict[str, list[tuple[str, float]]]]:
        children: dict[str, list[tuple[str, float]]] = defaultdict(list)
        parents: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for edge in edges:
            children[edge.src].append((edge.dst, edge.weight))
            parents[edge.dst].append((edge.src, edge.weight))
        return dict(children), dict(parents)

    def _topological_sort(self) -> list[str]:
        indegree = {name: len(self.parents.get(name, [])) for name in self.nodes}
        queue = deque(sorted(name for name, degree in indegree.items() if degree == 0))
        order: list[str] = []
        while queue:
            node = queue.popleft()
            order.append(node)
            for child, _ in self.children.get(node, []):
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(order) != len(self.nodes):
            raise GraphValidationError("graph must be acyclic")
        return order

    def descendants(self, start: str) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for child, _ in self.children.get(node, []):
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        return seen

    def ancestors(self, start: str) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for parent, _ in self.parents.get(node, []):
                if parent not in seen:
                    seen.add(parent)
                    stack.append(parent)
        return seen

    def simulate_decay(
        self,
        seed: str,
        config: AnalysisConfig,
        refreshed: tuple[str, ...] = (),
    ) -> tuple[dict[str, float], float, int]:
        if seed not in self.nodes:
            raise GraphValidationError(f"unknown seed node: {seed}")
        refresh_set = set(refreshed)
        losses = {name: 0.0 for name in self.nodes}
        losses[seed] = 0.0 if seed in refresh_set else config.decay_hit

        for node in self._topological_order:
            dampened_loss = losses[node] * (0.3 if node in refresh_set else 1.0)
            if node in refresh_set:
                losses[node] = dampened_loss
            for child, weight in self.children.get(node, []):
                propagation_weight = weight * (0.35 if child in refresh_set else 1.0)
                losses[child] += dampened_loss * propagation_weight

        qualities = {
            name: max(0.0, node.quality - losses[name])
            for name, node in self.nodes.items()
        }
        below_threshold = sum(1 for quality in qualities.values() if quality < config.threshold)
        total_damage = sum(self.nodes[name].quality - qualities[name] for name in self.nodes)
        return qualities, total_damage, below_threshold

    def aggregate_seed_damage(self, config: AnalysisConfig, refreshed: tuple[str, ...] = ()) -> tuple[float, int]:
        total_damage = 0.0
        total_threshold_crossings = 0
        for seed in self.nodes:
            _, damage, below = self.simulate_decay(seed, config=config, refreshed=refreshed)
            total_damage += damage
            total_threshold_crossings += below
        return total_damage, total_threshold_crossings

    def weighted_degree(self, node: str) -> float:
        return round(
            sum(weight for _, weight in self.children.get(node, []))
            + sum(weight for _, weight in self.parents.get(node, [])),
            6,
        )

    def descendant_reach(self, node: str) -> float:
        return float(len(self.descendants(node)))

    def betweenness_proxy(self, node: str) -> float:
        return float(len(self.ancestors(node)) * len(self.descendants(node)))

    def relay_fragility(self, node: str, config: AnalysisConfig) -> float:
        child_weight = sum(weight for _, weight in self.children.get(node, []))
        parent_weight = sum(weight for _, weight in self.parents.get(node, []))
        seed_damage, seed_thresholds = self.aggregate_seed_damage(config, refreshed=(node,))
        baseline_damage, baseline_thresholds = self.aggregate_seed_damage(config)
        saved_damage = max(0.0, baseline_damage - seed_damage)
        saved_thresholds = max(0, baseline_thresholds - seed_thresholds)
        relay_surface = (len(self.ancestors(node)) + 1) * (len(self.descendants(node)) + 1)
        throughput = child_weight + parent_weight + 0.1
        return round(relay_surface * throughput * (saved_damage + saved_thresholds * config.critical_penalty), 6)


def _sort_scores(items: list[NodeScore]) -> list[NodeScore]:
    return sorted(items, key=lambda item: (-item.score, item.name))


DEFAULT_GRAPH = {
    "nodes": [
        {"name": "file_read", "quality": 0.78},
        {"name": "tool_search", "quality": 0.74},
        {"name": "memory_lookup", "quality": 0.71},
        {"name": "query_router", "quality": 0.76},
        {"name": "benchmark_runner", "quality": 0.82},
        {"name": "description_tuning", "quality": 0.8},
        {"name": "cron_hygiene", "quality": 0.77},
        {"name": "promotion_gate", "quality": 0.79},
    ],
    "edges": [
        {"src": "file_read", "dst": "tool_search", "weight": 0.45},
        {"src": "file_read", "dst": "memory_lookup", "weight": 0.3},
        {"src": "tool_search", "dst": "query_router", "weight": 0.4},
        {"src": "tool_search", "dst": "benchmark_runner", "weight": 0.35},
        {"src": "memory_lookup", "dst": "query_router", "weight": 0.25},
        {"src": "memory_lookup", "dst": "promotion_gate", "weight": 0.3},
        {"src": "query_router", "dst": "description_tuning", "weight": 0.45},
        {"src": "query_router", "dst": "cron_hygiene", "weight": 0.2},
        {"src": "benchmark_runner", "dst": "description_tuning", "weight": 0.2},
        {"src": "description_tuning", "dst": "promotion_gate", "weight": 0.4},
        {"src": "cron_hygiene", "dst": "promotion_gate", "weight": 0.15},
    ],
}


def build_default_graph() -> GraphModel:
    return load_graph_data(DEFAULT_GRAPH)


def load_graph(path: str | Path) -> GraphModel:
    path = Path(path)
    if path.suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
    elif path.suffix == ".toml":
        payload = tomllib.loads(path.read_text(encoding="utf-8"))
    else:
        raise GraphValidationError("graph path must end with .json or .toml")
    return load_graph_data(payload)


def load_graph_data(payload: dict[str, Any]) -> GraphModel:
    nodes_data = payload.get("nodes")
    edges_data = payload.get("edges")
    if not isinstance(nodes_data, list) or not isinstance(edges_data, list):
        raise GraphValidationError("graph payload must contain list fields 'nodes' and 'edges'")

    nodes: dict[str, SkillNode] = {}
    for raw in nodes_data:
        name = raw.get("name")
        quality = raw.get("quality")
        if not isinstance(name, str) or not name:
            raise GraphValidationError(f"invalid node name: {name!r}")
        try:
            quality_value = float(quality)
        except (TypeError, ValueError) as exc:
            raise GraphValidationError(f"invalid quality for node {name!r}: {quality!r}") from exc
        if not 0.0 <= quality_value <= 1.0:
            raise GraphValidationError(f"quality for node {name!r} must be between 0 and 1")
        nodes[name] = SkillNode(name=name, quality=quality_value)

    edges: list[Edge] = []
    seen_edges: set[tuple[str, str]] = set()
    for raw in edges_data:
        src = raw.get("src")
        dst = raw.get("dst")
        weight = raw.get("weight")
        if src not in nodes or dst not in nodes:
            raise GraphValidationError(f"edge references unknown node: {src!r} -> {dst!r}")
        if src == dst:
            raise GraphValidationError(f"self-loop is not allowed: {src!r}")
        key = (src, dst)
        if key in seen_edges:
            raise GraphValidationError(f"duplicate edge: {src!r} -> {dst!r}")
        try:
            weight_value = float(weight)
        except (TypeError, ValueError) as exc:
            raise GraphValidationError(f"invalid weight for edge {src!r} -> {dst!r}: {weight!r}") from exc
        if not 0.0 <= weight_value <= 1.0:
            raise GraphValidationError(f"weight for edge {src!r} -> {dst!r} must be between 0 and 1")
        seen_edges.add(key)
        edges.append(Edge(src=src, dst=dst, weight=weight_value))

    return GraphModel(nodes=nodes, edges=edges)


def top_n_scores(graph: GraphModel, config: AnalysisConfig, metric: str) -> list[NodeScore]:
    if metric == "weighted_degree":
        return _sort_scores([NodeScore(name=node, score=graph.weighted_degree(node)) for node in graph.nodes])
    if metric == "betweenness_proxy":
        return _sort_scores([NodeScore(name=node, score=graph.betweenness_proxy(node)) for node in graph.nodes])
    if metric == "descendant_reach":
        return _sort_scores([NodeScore(name=node, score=graph.descendant_reach(node)) for node in graph.nodes])
    if metric == "relay_fragility":
        return _sort_scores([NodeScore(name=node, score=graph.relay_fragility(node, config)) for node in graph.nodes])
    if metric == "damage_if_decayed":
        scores: list[NodeScore] = []
        for node in graph.nodes:
            _, damage, below = graph.simulate_decay(node, config=config)
            objective = damage + below * config.critical_penalty
            scores.append(NodeScore(name=node, score=round(objective, 6)))
        return _sort_scores(scores)
    raise GraphValidationError(f"unknown metric: {metric}")


def compute_optimal_refresh_plan(graph: GraphModel, config: AnalysisConfig, budget: int | None = None) -> RefreshPlan:
    plan_budget = config.budget if budget is None else budget
    if plan_budget < 0 or plan_budget > len(graph.nodes):
        raise GraphValidationError("budget must be between 0 and node count")

    best_plan: RefreshPlan | None = None
    for candidate in itertools.combinations(sorted(graph.nodes), plan_budget):
        damage, below = graph.aggregate_seed_damage(config=config, refreshed=tuple(candidate))
        objective = damage + below * config.critical_penalty
        plan = RefreshPlan(nodes=tuple(candidate), objective=round(objective, 6), damage=round(damage, 6), below_threshold=below)
        if best_plan is None or plan.objective < best_plan.objective:
            best_plan = plan
    if best_plan is None:
        damage, below = graph.aggregate_seed_damage(config=config, refreshed=())
        return RefreshPlan(nodes=(), objective=round(damage + below * config.critical_penalty, 6), damage=round(damage, 6), below_threshold=below)
    return best_plan


def compare_heuristics(graph: GraphModel, config: AnalysisConfig, budget: int | None = None) -> dict[str, RefreshPlan]:
    plan_budget = config.budget if budget is None else budget
    heuristics = {
        "relay_fragility": top_n_scores(graph, config, "relay_fragility"),
        "weighted_degree": top_n_scores(graph, config, "weighted_degree"),
        "betweenness_proxy": top_n_scores(graph, config, "betweenness_proxy"),
        "descendant_reach": top_n_scores(graph, config, "descendant_reach"),
    }
    results: dict[str, RefreshPlan] = {}
    for name, ranking in heuristics.items():
        nodes = tuple(score.name for score in ranking[:plan_budget])
        damage, below = graph.aggregate_seed_damage(config=config, refreshed=nodes)
        objective = damage + below * config.critical_penalty
        results[name] = RefreshPlan(nodes=nodes, objective=round(objective, 6), damage=round(damage, 6), below_threshold=below)
    return results


def analyze_graph(graph: GraphModel, config: AnalysisConfig, budget: int | None = None) -> GraphAnalysis:
    LOGGER.debug("Running graph analysis for %d nodes and %d edges", len(graph.nodes), len(graph.edges))
    return GraphAnalysis(
        config=config,
        relay_fragility=top_n_scores(graph, config, "relay_fragility"),
        weighted_degree=top_n_scores(graph, config, "weighted_degree"),
        betweenness_proxy=top_n_scores(graph, config, "betweenness_proxy"),
        descendant_reach=top_n_scores(graph, config, "descendant_reach"),
        damage_if_decayed=top_n_scores(graph, config, "damage_if_decayed"),
        optimal_refresh_plan=compute_optimal_refresh_plan(graph, config, budget=budget),
        heuristic_refresh_plans=compare_heuristics(graph, config, budget=budget),
    )
