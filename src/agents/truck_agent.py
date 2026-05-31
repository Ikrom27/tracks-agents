"""
Автономный агент-грузовик.
Слияние в колонну на ходу (MERGING) — без остановок и ожидания.
"""

from __future__ import annotations

import random
import threading
import uuid
from typing import Any, Callable, Optional

from agents.navigation import NavigationModule
from agents.negotiation import NegotiationModule
from agents.wallet import WalletModule
from common.graph import RoadGraph
from common.models import AgentMessage, AgentSnapshot, AgentState, Cargo, Performative


class TruckAgent:
    DECOUPLE_DISTANCE = 40.0
    PLATOON_DISPLAY_GAP = 16.0

    def __init__(
        self,
        agent_id: str,
        start_node: str,
        speed_min: float,
        speed_max: float,
        wallet: float,
        graph: RoadGraph,
        layout: dict[str, list[float]],
        zones: dict[str, str],
        sim_config: dict[str, Any],
        publish_state: Callable[[dict[str, Any]], None],
        send_message: Callable[[AgentMessage], None],
    ) -> None:
        self.id = agent_id
        self.speed_min = max(0.0, speed_min)
        self.speed_max = min(float(sim_config.get("max_speed", 10)), speed_max)
        self.speed = (self.speed_min + self.speed_max) / 2
        self._last_speed = 0.0
        self.graph = graph
        self.layout = layout
        self.zones = zones
        self.sim_config = sim_config
        self.publish_state = publish_state
        self.send_message = send_message

        self.nav = NavigationModule(graph, layout)
        self.nav.set_position_at_node(start_node)
        self.negotiation = NegotiationModule(graph, agent_id, sim_config)
        self.wallet = WalletModule(wallet)

        self.state = AgentState.IDLE
        self.cargo: Optional[Cargo] = None
        self.tick = 0

        self.platoon_partner: Optional[str] = None
        self.platoon_role: Optional[str] = None
        self.merge_edge: Optional[tuple[str, str]] = None
        self._partner_snap: Optional[dict[str, Any]] = None
        self._skip_move_on_tick: Optional[int] = None

        self._inbox: list[AgentMessage] = []
        self._lock = threading.Lock()
        self._deliveries_count = 0

    def receive_message(self, msg: AgentMessage) -> None:
        with self._lock:
            self._inbox.append(msg)

    def _drain_inbox(self) -> list[AgentMessage]:
        with self._lock:
            msgs = self._inbox[:]
            self._inbox.clear()
            return msgs

    def _pos_tuple(self) -> tuple[Optional[str], Optional[tuple[str, str]], float]:
        return (self.nav.current_node, self.nav.current_edge, self.nav.edge_progress)

    def assign_cargo(self, cargo: Cargo) -> None:
        self.cargo = cargo
        if self.nav.current_edge:
            start = self.nav.current_edge[0]
        elif self.nav.current_node:
            start = self.nav.current_node
        else:
            start = cargo.from_node
            self.nav.set_position_at_node(start)
        self.nav.plan_route(start, cargo.to_node)
        if self.nav.current_edge is None:
            self.nav.start_first_edge()
        self._clear_platoon()
        self.state = AgentState.MOVING_SOLO if self.nav.current_edge else AgentState.IDLE
        print(
            f"[CARGO] {self.id} tick={self.tick} новый маршрут {start}→{cargo.to_node}",
            flush=True,
        )

    def _clear_platoon(self) -> None:
        self.platoon_partner = None
        self.platoon_role = None
        self.merge_edge = None
        self._partner_snap = None
        self.negotiation.active_partner = None

    def _parse_merge_edge(self, edge_str: str) -> Optional[tuple[str, str]]:
        if not edge_str or "->" not in edge_str:
            return None
        a, b = edge_str.split("->", 1)
        return (a, b)

    def on_tick(self, tick: int) -> None:
        self.tick = tick

        for msg in self._drain_inbox():
            self._handle_message(msg)

        if not self.cargo:
            self._publish_snapshot()
            return

        if self.state == AgentState.ARRIVED:
            # Новый груз мог прийти между тактами — возобновляем движение
            if self.nav.current_edge is None and self.nav.route:
                self.nav.start_first_edge()
            if self.nav.current_edge:
                self.state = AgentState.MOVING_SOLO
            else:
                self._publish_snapshot()
                return

        interval = self.sim_config.get("negotiation_interval_ticks", 3)
        if tick > 0 and tick % interval == 0:
            if self.state == AgentState.MOVING_SOLO and self.nav.current_edge and not self.platoon_partner:
                self._broadcast_cfp()

        if self.state == AgentState.IDLE:
            self.nav.start_first_edge()
            self.state = AgentState.MOVING_SOLO

        if self.state in (
            AgentState.MOVING_SOLO,
            AgentState.MERGING,
            AgentState.IN_PLATOON,
            AgentState.PREPARING_SPLIT,
        ):
            if self._skip_move_on_tick != tick:
                self._check_form_platoon()
                self._move()

        self._publish_snapshot()

    def _broadcast_cfp(self) -> None:
        if not self.cargo:
            return
        node = self.nav.current_node or (self.nav.current_edge[0] if self.nav.current_edge else "")
        zone = self.zones.get(node, "zone_unknown")
        cfp = self.negotiation.create_cfp(
            self.tick,
            self.nav.route,
            self.nav.current_node,
            self.nav.current_edge,
            self.nav.edge_progress,
            self.cargo.to_node,
            zone,
        )
        self.send_message(cfp)

    def _handle_message(self, msg: AgentMessage) -> None:
        perf = msg.performative

        if perf == Performative.CFP.value and msg.sender != self.id:
            if self.state in (AgentState.MOVING_SOLO, AgentState.MERGING, AgentState.IDLE):
                if self.platoon_partner and self.state == AgentState.IN_PLATOON:
                    return
                reply = self.negotiation.evaluate_cfp(
                    msg, self.nav.route, self._pos_tuple(), self.cargo.to_node if self.cargo else ""
                )
                if reply:
                    self.send_message(reply)

        elif perf == Performative.PROPOSE.value:
            edge = self._parse_merge_edge(msg.content.get("merge_edge", ""))
            if edge:
                self._start_merging(msg.sender, edge)
            accept = self.negotiation.accept_proposal(msg, self.tick)
            self.send_message(accept)
            print(
                f"[PLATOON] {self.id} tick={self.tick} согласие на слияние с {msg.sender} "
                f"на ребре {msg.content.get('merge_edge')}",
                flush=True,
            )

        elif perf == Performative.ACCEPT_PROPOSAL.value:
            edge = self._parse_merge_edge(msg.content.get("merge_edge", ""))
            if edge:
                self._start_merging(msg.sender, edge)
                print(
                    f"[PLATOON] {self.id} tick={self.tick} начинаем слияние с {msg.sender} "
                    f"на {msg.content.get('merge_edge')}",
                    flush=True,
                )

        elif perf == Performative.INFORM.value:
            if msg.content.get("event") == "TRAFFIC_JAM":
                blocked = msg.content.get("blocked_edge")
                if blocked and self.cargo:
                    self.nav.reroute_on_block(blocked, self.cargo)
                    if self.platoon_partner:
                        self._initiate_decoupling()

        elif perf == Performative.REQUEST.value:
            if msg.content.get("command") == "DECOUPLE":
                self._initiate_decoupling()

    def _start_merging(self, partner_id: str, edge: tuple[str, str]) -> None:
        self.platoon_partner = partner_id
        self.merge_edge = edge
        self.negotiation.active_partner = partner_id
        self.state = AgentState.MERGING
        self._ensure_merge_edge_on_route(edge)

    def _ensure_merge_edge_on_route(self, edge: tuple[str, str]) -> None:
        route = self.nav.route
        for i in range(len(route) - 1):
            if (route[i], route[i + 1]) == edge:
                return
        if not self.cargo:
            return
        start = self.nav.current_node or (self.nav.current_edge[0] if self.nav.current_edge else route[0])
        src, dst = edge
        path_to_src, _ = self.graph.dijkstra(start, src)
        path_from_dst, _ = self.graph.dijkstra(dst, self.cargo.to_node)
        if path_to_src and path_from_dst:
            self.nav.route = path_to_src + path_from_dst[1:]
            # Не сбрасываем route_index и текущее ребро — только маршрут впереди
            if self.nav.current_edge:
                try:
                    self.nav.route_index = self.nav.route.index(self.nav.current_edge[0])
                except ValueError:
                    pass

    def _base_speed(self) -> float:
        """Стабильная скорость с лёгким шумом (без резких скачков каждый такт)."""
        mid = (self.speed_min + self.speed_max) / 2
        delta = random.uniform(-0.4, 0.4)
        return max(self.speed_min, min(float(self.sim_config.get("max_speed", 10)), mid + delta))

    def _effective_speed(self) -> float:
        if self.state == AgentState.ARRIVED:
            return 0.0

        if self.state == AgentState.MERGING and self.merge_edge and self._partner_snap:
            return self._merge_speed()

        if self.state == AgentState.IN_PLATOON and self.platoon_role == "TAIL":
            return 0.0

        if self.state == AgentState.PREPARING_SPLIT:
            return max(self.speed_min, self._base_speed() * 0.6)

        return self._base_speed()

    def _merge_speed(self) -> float:
        """Подстройка скорости для слияния на ходу — никогда не 0."""
        assert self.merge_edge
        src, dst = self.merge_edge
        boost = float(self.sim_config.get("merge_speed_boost", 1.35))
        reduce = float(self.sim_config.get("merge_speed_reduce", 0.75))
        max_spd = float(self.sim_config.get("max_speed", 10))

        partner = self._partner_snap
        p_edge = (partner.get("edge_from"), partner.get("edge_to"))
        my_prog = self.nav.edge_progress

        if self.nav.current_edge == self.merge_edge and p_edge == self.merge_edge:
            p_prog = float(partner.get("edge_progress", 0))
            gap = p_prog - my_prog
            if gap > 5:
                return min(max_spd, self.speed_max * boost)
            if gap < -5:
                return max(self.speed_min, self.speed_max * reduce)
            return self._base_speed()

        return min(max_spd, self._base_speed() * 1.05)

    def _check_form_platoon(self) -> None:
        if self.state != AgentState.MERGING or not self.merge_edge or not self._partner_snap:
            return

        src, dst = self.merge_edge
        partner = self._partner_snap
        if partner.get("edge_from") != src or partner.get("edge_to") != dst:
            return
        if self.nav.current_edge != self.merge_edge:
            return

        gap = abs(self.nav.edge_progress - float(partner.get("edge_progress", 0)))
        merge_dist = float(self.sim_config.get("merge_distance", 12))
        if gap > merge_dist:
            return

        my_prog = self.nav.edge_progress
        p_prog = float(partner.get("edge_progress", 0))
        role = "HEAD" if my_prog >= p_prog else "TAIL"
        self._form_platoon(self.platoon_partner or "", role)

    def _log_movement(self) -> None:
        if self.nav.current_edge:
            src, dst = self.nav.current_edge
            edge_len = self.graph.edge_length(src, dst)
            extra = f" merge→{self.merge_edge[0]}->{self.merge_edge[1]}" if self.merge_edge else ""
            print(
                f"[MOVE] {self.id} tick={self.tick} {self.state.value} "
                f"{src}->{dst} {self.nav.edge_progress:.1f}/{edge_len} "
                f"spd={self._last_speed:.1f}{extra}",
                flush=True,
            )

    def _move(self) -> None:
        if self.state == AgentState.IN_PLATOON and self.platoon_role == "TAIL":
            return

        self._last_speed = self._effective_speed()

        arrived_node = self.nav.advance_tick(self._last_speed)
        self._log_movement()

        if arrived_node:
            self._on_arrive(arrived_node)
        elif self.state == AgentState.IN_PLATOON and self.platoon_role == "HEAD":
            self._platoon_microtransaction()

        self._check_decoupling()

    def _on_arrive(self, node: str) -> None:
        if not self.cargo:
            return

        if node == self.cargo.to_node:
            print(f"[MOVE] {self.id} tick={self.tick} *** доставка в {node} ***", flush=True)
            self._complete_delivery()
            return

        # Сразу переходим на следующее ребро — без остановки на узле
        self.nav.transition_to_next_edge(node)
        if self.state == AgentState.IN_PLATOON:
            return
        if self.platoon_partner:
            self.state = AgentState.MERGING
        elif self.state not in (AgentState.MERGING, AgentState.PREPARING_SPLIT):
            self.state = AgentState.MOVING_SOLO

    def _complete_delivery(self) -> None:
        reward = self.cargo.reward if self.cargo else 0
        self.wallet.credit(reward)
        self._deliveries_count += 1
        from_node = self.cargo.from_node if self.cargo else ""
        to_node = self.cargo.to_node if self.cargo else ""
        self.state = AgentState.ARRIVED
        self.nav.set_position_at_node(to_node)
        self._clear_platoon()
        self.send_message(
            AgentMessage(
                performative=Performative.INFORM.value,
                sender=self.id,
                receiver="cargo_dispatcher",
                content={
                    "event": "CARGO_DELIVERED",
                    "from_node": from_node,
                    "to_node": to_node,
                    "reward": reward,
                    "deliveries": self._deliveries_count,
                },
                tick=self.tick,
            )
        )

    def _form_platoon(self, partner_id: str, role: str) -> None:
        self.platoon_partner = partner_id
        self.platoon_role = role
        self.state = AgentState.IN_PLATOON
        self._skip_move_on_tick = self.tick
        print(
            f"[PLATOON] {self.id} tick={self.tick} колонна с {partner_id} роль={role}",
            flush=True,
        )

    def on_partner_state(self, partner_snap: dict[str, Any]) -> None:
        """Только сохраняем снимок партнёра — не мутируем nav (иначе телепорты)."""
        self._partner_snap = partner_snap

    def _display_state(
        self,
    ) -> tuple[Optional[str], Optional[str], float, float, list[float]]:
        """
        Состояние для Redis/GUI.
        TAIL в колонне отображается по позиции HEAD, без изменения своей nav.
        """
        if (
            self.state == AgentState.IN_PLATOON
            and self.platoon_role == "TAIL"
            and self._partner_snap
        ):
            p = self._partner_snap
            ef, et = p.get("edge_from"), p.get("edge_to")
            prog = float(p.get("edge_progress", 0))
            elen = float(p.get("edge_length", 1))
            if ef and et:
                tail_prog = max(0.0, prog - self.PLATOON_DISPLAY_GAP)
                pos = NavigationModule.interpolate_xy(
                    self.layout, ef, et, tail_prog, elen
                )
                return ef, et, tail_prog, elen, pos

        pos = self.nav.get_position_xy()
        if self.nav.current_edge:
            ef, et = self.nav.current_edge
            elen = float(self.graph.edge_length(ef, et))
            return ef, et, self.nav.edge_progress, elen, pos
        return None, None, 0.0, 0.0, pos

    def _platoon_microtransaction(self) -> None:
        amount = self.sim_config.get("leader_payment_per_tick", 2.0)
        self.send_message(
            AgentMessage(
                performative=Performative.INFORM.value,
                sender=self.id,
                receiver="analytics",
                content={
                    "event": "PLATOON_PAYMENT",
                    "from_agent": self.platoon_partner,
                    "to_agent": self.id,
                    "amount": amount,
                },
                tick=self.tick,
            )
        )

    def _check_decoupling(self) -> None:
        if self.state != AgentState.IN_PLATOON:
            return
        if self.nav.distance_to_next_junction() < self.DECOUPLE_DISTANCE and self._routes_diverge():
            self._initiate_decoupling()

    def _routes_diverge(self) -> bool:
        return self.nav.next_node_on_route() is not None

    def _initiate_decoupling(self) -> None:
        if self.state != AgentState.IN_PLATOON or not self.platoon_partner:
            return
        partner = self.platoon_partner
        self.send_message(
            AgentMessage(
                performative=Performative.REQUEST.value,
                sender=self.id,
                receiver=self.platoon_partner or "broadcast",
                content={"command": "DECOUPLE"},
                tick=self.tick,
            )
        )
        self.platoon_partner = None
        self.platoon_role = None
        self.merge_edge = None
        self.state = AgentState.MOVING_SOLO
        print(f"[PLATOON] {self.id} tick={self.tick} расформирование от {partner}", flush=True)

    def _publish_snapshot(self) -> None:
        edge_from, edge_to, edge_progress, edge_len, position = self._display_state()

        snap = AgentSnapshot(
            agent_id=self.id,
            state=self.state.value,
            current_node=self.nav.current_node if self.state == AgentState.ARRIVED else None,
            edge_from=edge_from,
            edge_to=edge_to,
            edge_progress=edge_progress,
            edge_length=edge_len,
            position=position,
            cargo=self.cargo.to_dict() if self.cargo else None,
            wallet=round(self.wallet.balance, 2),
            platoon_partner=self.platoon_partner,
            platoon_role=self.platoon_role,
            route=self.nav.route,
            tick=self.tick,
        )
        payload = snap.to_dict()
        disp_speed = self._last_speed
        if (
            self.state == AgentState.IN_PLATOON
            and self.platoon_role == "TAIL"
            and self._partner_snap
        ):
            disp_speed = float(self._partner_snap.get("speed", disp_speed))
        payload["speed"] = round(disp_speed, 1)
        if self.merge_edge:
            payload["merge_edge"] = f"{self.merge_edge[0]}->{self.merge_edge[1]}"
        self.publish_state(payload)

    def apply_cargo_assignment(self, data: dict[str, Any]) -> None:
        cargo = Cargo(
            cargo_id=data.get("cargo_id", str(uuid.uuid4())[:8]),
            from_node=data["from_node"],
            to_node=data["to_node"],
            reward=float(data.get("reward", 50)),
        )
        self.assign_cargo(cargo)
