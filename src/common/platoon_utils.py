"""Утилиты для поиска общих участков маршрута и слияния в колонну."""

from __future__ import annotations

from typing import Optional


def route_edges(route: list[str]) -> list[tuple[str, str]]:
    return [(route[i], route[i + 1]) for i in range(len(route) - 1)]


def distance_to_edge(
    route: list[str],
    current_node: Optional[str],
    current_edge: Optional[tuple[str, str]],
    edge_progress: float,
    target_edge: tuple[str, str],
    graph_length,
) -> float:
    """Расстояние от текущей позиции до начала target_edge по маршруту."""
    edges = route_edges(route)
    if target_edge not in edges:
        return float("inf")

    if current_edge == target_edge:
        return max(0.0, -edge_progress)

    idx = edges.index(target_edge)
    dist = 0.0

    if current_edge:
        src, dst = current_edge
        edge_len = graph_length(src, dst)
        dist += max(0.0, edge_len - edge_progress)
        try:
            cur_idx = edges.index(current_edge)
        except ValueError:
            cur_idx = -1
        for i in range(cur_idx + 1, idx):
            if i < len(edges):
                s, d = edges[i]
                dist += graph_length(s, d)
    elif current_node:
        try:
            node_idx = route.index(current_node)
        except ValueError:
            return float("inf")
        for i in range(node_idx, idx):
            if i < len(edges):
                s, d = edges[i]
                dist += graph_length(s, d)
    return dist


def shared_edges_ahead(
    route_a: list[str],
    route_b: list[str],
    pos_a: tuple[Optional[str], Optional[tuple[str, str]], float],
    pos_b: tuple[Optional[str], Optional[tuple[str, str]], float],
    graph_length,
) -> list[tuple[tuple[str, str], float, float]]:
    """Общие рёбра впереди по обоим маршрутам: (ребро, dist_a, dist_b)."""
    edges_a = set(route_edges(route_a))
    edges_b = set(route_edges(route_b))
    common = edges_a & edges_b
    result: list[tuple[tuple[str, str], float, float]] = []
    for edge in common:
        da = distance_to_edge(route_a, pos_a[0], pos_a[1], pos_a[2], edge, graph_length)
        db = distance_to_edge(route_b, pos_b[0], pos_b[1], pos_b[2], edge, graph_length)
        if da < float("inf") and db < float("inf"):
            result.append((edge, da, db))
    result.sort(key=lambda x: x[1] + x[2])
    return result
