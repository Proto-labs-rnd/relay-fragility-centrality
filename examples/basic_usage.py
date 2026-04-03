from relay_fragility_centrality import analyze_graph, build_default_graph, load_analysis_config


def main() -> None:
    graph = build_default_graph()
    analysis = analyze_graph(graph, load_analysis_config())
    print("Top relay nodes:")
    for score in analysis.relay_fragility[:3]:
        print(f"- {score.name}: {score.score:.4f}")
    print("Best refresh plan:", ", ".join(analysis.optimal_refresh_plan.nodes))


if __name__ == "__main__":
    main()
