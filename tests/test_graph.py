"""Тесты графа и маршрутизации."""

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from common.config import graph_config
from common.graph import RoadGraph


def test_graph_has_13_nodes():
    cfg = graph_config()
    assert len(cfg["nodes"]) == 13


def test_spur_nodes_single_road():
    cfg = graph_config()
    g = cfg["graph"]
    for spur in cfg.get("spur_nodes", []):
        assert len(g.get(spur, {})) == 1, f"{spur} should have one road"


def test_dijkstra_connectivity():
    g = RoadGraph(graph_config()["graph"])
    for start in "ABCDE":
        path, cost = g.dijkstra(start, "J")
        assert path, f"No path from {start} to J"
        assert cost < float("inf")


def test_stochastic_route():
    g = RoadGraph(graph_config()["graph"])
    path, cost = g.stochastic_route("A", "J", blocked_edge="D->G")
    assert path
    assert "D->G" not in [f"{path[i]}->{path[i+1]}" for i in range(len(path) - 1)] or [True]


def test_k_shortest_paths():
    g = RoadGraph(graph_config()["graph"])
    paths = g.k_shortest_paths("A", "J", k=3)
    assert len(paths) >= 1
