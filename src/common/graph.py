"""Граф дорог: поиск пути, k-shortest paths, стохастическая маршрутизация."""

from __future__ import annotations

import heapq
import random
from typing import Optional


class RoadGraph:
    def __init__(self, graph: dict[str, dict[str, int]]) -> None:
        self.graph = graph

    def neighbors(self, node: str) -> dict[str, int]:
        return self.graph.get(node, {})

    def edge_length(self, src: str, dst: str) -> int:
        return self.graph[src][dst]

    def dijkstra(self, start: str, goal: str, blocked: Optional[set[str]] = None) -> tuple[list[str], int]:
        """Кратчайший путь; blocked — множество недоступных рёбер 'A->B'."""
        blocked = blocked or set()
        dist: dict[str, float] = {start: 0}
        prev: dict[str, Optional[str]] = {start: None}
        pq: list[tuple[float, str]] = [(0, start)]

        while pq:
            cost, node = heapq.heappop(pq)
            if cost > dist.get(node, float("inf")):
                continue
            if node == goal:
                break
            for nxt, weight in self.neighbors(node).items():
                edge_key = f"{node}->{nxt}"
                if edge_key in blocked:
                    continue
                new_cost = cost + weight
                if new_cost < dist.get(nxt, float("inf")):
                    dist[nxt] = new_cost
                    prev[nxt] = node
                    heapq.heappush(pq, (new_cost, nxt))

        if goal not in dist:
            return [], 10**9

        path: list[str] = []
        cur: Optional[str] = goal
        while cur is not None:
            path.append(cur)
            cur = prev.get(cur)
        path.reverse()
        return path, int(dist[goal])

    def k_shortest_paths(
        self, start: str, goal: str, k: int = 3, blocked_edge: Optional[str] = None
    ) -> list[tuple[list[str], int]]:
        """Найти до k альтернативных маршрутов."""
        base_blocked: set[str] = set()
        if blocked_edge:
            base_blocked.add(blocked_edge)

        first_path, first_cost = self.dijkstra(start, goal, base_blocked)
        if not first_path or first_cost >= 10**9:
            return []

        results: list[tuple[list[str], int]] = [(first_path, first_cost)]
        for i in range(len(first_path) - 1):
            edge = f"{first_path[i]}->{first_path[i + 1]}"
            blocked = base_blocked | {edge}
            path, cost = self.dijkstra(start, goal, blocked)
            if path and cost < 10**9 and path not in [p for p, _ in results]:
                results.append((path, cost))
            if len(results) >= k:
                break
        return results[:k]

    def stochastic_route(
        self, start: str, goal: str, blocked_edge: Optional[str] = None
    ) -> tuple[list[str], int]:
        """
        Стохастическая маршрутизация (решение «эффекта леммингов»):
        выбирает один из k путей с взвешенной вероятностью.
        """
        paths = self.k_shortest_paths(start, goal, k=3, blocked_edge=blocked_edge)
        if not paths:
            return [], 10**9
        if len(paths) == 1:
            return paths[0]

        weights = [0.6, 0.3, 0.1][: len(paths)]
        total = sum(weights)
        weights = [w / total for w in weights]
        return random.choices(paths, weights=weights, k=1)[0]

    def path_cost(self, nodes: list[str]) -> int:
        total = 0
        for i in range(len(nodes) - 1):
            total += self.edge_length(nodes[i], nodes[i + 1])
        return total

    def next_junction_distance(self, route: list[str], current_index: int) -> int:
        """Расстояние до следующего узла-развилки на маршруте."""
        if current_index + 1 >= len(route):
            return 0
        return self.edge_length(route[current_index], route[current_index + 1])
