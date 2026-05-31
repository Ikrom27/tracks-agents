"""Модуль переговоров: CNP, слияние на ходу по общему ребру."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from common.graph import RoadGraph
from common.models import AgentMessage, Performative
from common.platoon_utils import shared_edges_ahead


@dataclass
class RendezvousResult:
    profitable: bool
    bid: float
    merge_edge: tuple[str, str]
    reason: str
    sync_cost: float
    fuel_saved: float


class NegotiationModule:
    """Contract Net Protocol с rendezvous на общем ребре (без остановок)."""

    SYNC_COST_PER_UNIT = 0.08

    def __init__(self, graph: RoadGraph, agent_id: str, sim_config: dict[str, Any]) -> None:
        self.graph = graph
        self.agent_id = agent_id
        self.sim_config = sim_config
        self.fuel_saving = float(sim_config.get("platoon_fuel_saving", 0.18))
        self.active_partner: Optional[str] = None

    def create_cfp(
        self,
        tick: int,
        route: list[str],
        current_node: Optional[str],
        current_edge: Optional[tuple[str, str]],
        edge_progress: float,
        target_node: str,
        zone: str,
    ) -> AgentMessage:
        edge_str = f"{current_edge[0]}->{current_edge[1]}" if current_edge else None
        return AgentMessage(
            performative=Performative.CFP.value,
            sender=self.agent_id,
            receiver="broadcast",
            content={
                "route": route,
                "current_node": current_node,
                "edge": edge_str,
                "edge_progress": edge_progress,
                "target_node": target_node,
                "zone": zone,
            },
            tick=tick,
        )

    def calculate_rendezvous(
        self,
        my_route: list[str],
        my_pos: tuple[Optional[str], Optional[tuple[str, str]], float],
        my_target: str,
        partner_route: list[str],
        partner_pos: tuple[Optional[str], Optional[tuple[str, str]], float],
        partner_target: str,
    ) -> RendezvousResult:
        shared = shared_edges_ahead(
            my_route, partner_route, my_pos, partner_pos, self.graph.edge_length
        )
        if not shared:
            return RendezvousResult(False, 0, ("", ""), "Нет общего ребра впереди", 0, 0)

        merge_edge, dist_a, dist_b = shared[0]
        edge_len = self.graph.edge_length(*merge_edge)

        # Оставшийся путь после слияния (минимум у обоих)
        remaining = min(
            self._remaining_after_edge(my_route, merge_edge),
            self._remaining_after_edge(partner_route, merge_edge),
        )
        fuel_saved = remaining * self.fuel_saving

        # Стоимость синхронизации скоростью (не стояние!)
        sync_gap = abs(dist_a - dist_b)
        sync_cost = sync_gap * self.SYNC_COST_PER_UNIT

        # Выгодно если общее ребро длинное или маршруты сходятся через хаб
        hub_bonus = 15.0 if merge_edge[0] in ("G", "D", "E") or merge_edge[1] in ("G", "D", "E") else 0.0
        net = fuel_saved + hub_bonus - sync_cost

        # Порог ниже — колонны чаще
        min_edge = edge_len * 0.15
        profitable = net > 0 or (edge_len >= 100 and sync_gap < edge_len * 0.6)

        if profitable:
            bid = round(max(1.0, net * 0.25), 2)
            return RendezvousResult(
                True,
                bid,
                merge_edge,
                f"Слияние на {merge_edge[0]}->{merge_edge[1]}, выгода {net:.1f}",
                sync_cost,
                fuel_saved,
            )
        return RendezvousResult(
            False, 0, merge_edge, f"Невыгодно: {net:.1f}", sync_cost, fuel_saved
        )

    def evaluate_cfp(
        self,
        msg: AgentMessage,
        my_route: list[str],
        my_pos: tuple[Optional[str], Optional[tuple[str, str]], float],
        my_target: str,
    ) -> Optional[AgentMessage]:
        content = msg.content
        partner_route = content.get("route") or self.graph.dijkstra(
            content.get("current_node", ""), content.get("target_node", "")
        )[0]

        partner_edge = None
        if content.get("edge"):
            parts = content["edge"].split("->")
            if len(parts) == 2:
                partner_edge = (parts[0], parts[1])
        partner_pos = (
            content.get("current_node"),
            partner_edge,
            float(content.get("edge_progress", 0)),
        )

        result = self.calculate_rendezvous(
            my_route,
            my_pos,
            my_target,
            partner_route,
            partner_pos,
            content.get("target_node", ""),
        )

        if result.profitable:
            src, dst = result.merge_edge
            return AgentMessage(
                performative=Performative.PROPOSE.value,
                sender=self.agent_id,
                receiver=msg.sender,
                content={
                    "bid": result.bid,
                    "merge_edge": f"{src}->{dst}",
                    "reason": result.reason,
                    "sync_cost": result.sync_cost,
                },
                tick=msg.tick,
            )
        return AgentMessage(
            performative=Performative.REJECT_PROPOSAL.value,
            sender=self.agent_id,
            receiver=msg.sender,
            content={"reason": result.reason},
            tick=msg.tick,
        )

    def accept_proposal(self, msg: AgentMessage, tick: int) -> AgentMessage:
        self.active_partner = msg.sender
        return AgentMessage(
            performative=Performative.ACCEPT_PROPOSAL.value,
            sender=self.agent_id,
            receiver=msg.sender,
            content={
                "merge_edge": msg.content.get("merge_edge"),
                "bid": msg.content.get("bid"),
            },
            tick=tick,
        )

    def _remaining_after_edge(self, route: list[str], edge: tuple[str, str]) -> int:
        edges = [(route[i], route[i + 1]) for i in range(len(route) - 1)]
        try:
            idx = edges.index(edge)
        except ValueError:
            return 0
        total = 0
        for i in range(idx, len(edges)):
            total += self.graph.edge_length(edges[i][0], edges[i][1])
        return total
