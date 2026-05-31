"""Модуль навигации: расчёт маршрута, позиция на ребре, перестроение."""

from __future__ import annotations

from typing import Optional

from common.graph import RoadGraph
from common.models import Cargo


class NavigationModule:
    def __init__(self, graph: RoadGraph, layout: dict[str, list[float]]) -> None:
        self.graph = graph
        self.layout = layout
        self.route: list[str] = []
        self.route_index: int = 0
        self.current_node: Optional[str] = None
        self.current_edge: Optional[tuple[str, str]] = None
        self.edge_progress: float = 0.0
        self.blocked_edges: set[str] = set()

    def set_position_at_node(self, node: str) -> None:
        """Только для стоянки (доставка, старт)."""
        self.current_node = node
        self.current_edge = None
        self.edge_progress = 0.0

    def plan_route(self, start: str, goal: str, stochastic: bool = False) -> list[str]:
        if stochastic:
            path, _ = self.graph.stochastic_route(start, goal)
        else:
            path, _ = self.graph.dijkstra(start, goal, self.blocked_edges)
        self.route = path
        self.route_index = 0
        return path

    def start_first_edge(self) -> None:
        if len(self.route) < 2:
            return
        src, dst = self.route[0], self.route[1]
        self.current_node = None
        self.current_edge = (src, dst)
        self.edge_progress = 0.0
        self.route_index = 0

    def advance_tick(self, speed: float) -> Optional[str]:
        """
        Продвинуться на speed единиц.
        Возвращает узел назначения ребра, не переключаясь на current_node
        (чтобы не было скачка позиции в GUI).
        """
        if not self.current_edge:
            return None
        src, dst = self.current_edge
        edge_len = self.graph.edge_length(src, dst)
        self.edge_progress = min(self.edge_progress + speed, edge_len)
        if self.edge_progress >= edge_len:
            return dst
        return None

    def transition_to_next_edge(self, node: str) -> bool:
        """После прибытия на узел — сразу начать следующее ребро без паузы."""
        try:
            idx = self.route.index(node)
        except ValueError:
            return False
        self.route_index = idx
        if idx + 1 >= len(self.route):
            self.current_edge = None
            self.current_node = node
            return False
        nxt = self.route[idx + 1]
        self.current_node = None
        self.current_edge = (node, nxt)
        self.edge_progress = 0.0
        return True

    def continue_from_node(self, node: str) -> bool:
        return self.transition_to_next_edge(node)

    @staticmethod
    def interpolate_xy(
        layout: dict[str, list[float]],
        edge_from: str,
        edge_to: str,
        progress: float,
        edge_length: float,
    ) -> list[float]:
        edge_len = max(edge_length, 1.0)
        t = min(1.0, max(0.0, progress / edge_len))
        x1, y1 = layout[edge_from]
        x2, y2 = layout[edge_to]
        return [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t]

    def get_position_xy(self) -> list[float]:
        """Позиция на ребре (интерполяция). У узла — только если стоим."""
        if self.current_edge:
            src, dst = self.current_edge
            edge_len = float(self.graph.edge_length(src, dst))
            return self.interpolate_xy(self.layout, src, dst, self.edge_progress, edge_len)
        if self.current_node:
            return list(self.layout[self.current_node])
        return [0.0, 0.0]

    def reroute_on_block(self, blocked_edge: str, cargo: Cargo) -> list[str]:
        self.blocked_edges.add(blocked_edge)
        start = self.current_node or (self.current_edge[0] if self.current_edge else cargo.from_node)
        path, _ = self.graph.stochastic_route(start, cargo.to_node, blocked_edge)
        self.route = path
        self.route_index = 0
        if self.current_node:
            self.transition_to_next_edge(self.current_node)
        return path

    def distance_to_next_junction(self) -> float:
        if not self.current_edge:
            return float("inf")
        src, dst = self.current_edge
        edge_len = self.graph.edge_length(src, dst)
        return edge_len - self.edge_progress

    def next_node_on_route(self) -> Optional[str]:
        if self.route_index + 1 < len(self.route):
            return self.route[self.route_index + 1]
        return None

    def final_destination(self) -> Optional[str]:
        return self.route[-1] if self.route else None
