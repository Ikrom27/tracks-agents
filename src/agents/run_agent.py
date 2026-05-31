"""Точка входа процесса одного агента-грузовика."""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

# Добавляем src в PYTHONPATH
SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agents.truck_agent import TruckAgent
from common.config import graph_config, simulation_config
from common.graph import RoadGraph
from common.messaging import MessageBroker
from common.models import AgentMessage, Performative


def main() -> None:
    parser = argparse.ArgumentParser(description="Truck Agent Process")
    parser.add_argument("--agent-id", required=True)
    args = parser.parse_args()

    sim_cfg = simulation_config()
    g_cfg = graph_config()
    graph = RoadGraph(g_cfg["graph"])
    layout = g_cfg["layout"]
    zones = g_cfg.get("zones", {})

    agent_cfg = next(a for a in sim_cfg["agents"] if a["id"] == args.agent_id)
    broker = MessageBroker()

    truck: TruckAgent | None = None

    def publish_state(snapshot: dict) -> None:
        broker.publish(f"agent.state.{args.agent_id}", snapshot)

    def send_message(msg: AgentMessage) -> None:
        if msg.receiver == "broadcast":
            broker.publish("negotiation.cfp", msg.to_dict())
        elif msg.receiver in ("cargo_dispatcher", "analytics"):
            broker.publish(f"service.{msg.receiver}", msg.to_dict())
        else:
            broker.publish(f"agent.msg.{msg.receiver}", msg.to_dict())

    truck = TruckAgent(
        agent_id=agent_cfg["id"],
        start_node=agent_cfg["start_node"],
        speed_min=float(agent_cfg.get("speed_min", agent_cfg.get("speed", 3))),
        speed_max=float(agent_cfg.get("speed_max", agent_cfg.get("speed", 7))),
        wallet=agent_cfg["wallet"],
        graph=graph,
        layout=layout,
        zones=zones,
        sim_config=sim_cfg,
        publish_state=publish_state,
        send_message=send_message,
    )

    # Начальный груз
    ic = agent_cfg.get("initial_cargo")
    if ic:
        truck.apply_cargo_assignment(
            {
                "cargo_id": "init",
                "from_node": ic["from"],
                "to_node": ic["to"],
                "reward": sim_cfg.get("cargo_reward_base", 50),
            }
        )

    inbox_lock = threading.Lock()

    def on_message(routing_key: str, data: dict) -> None:
        if routing_key == "sim.tick":
            tick = data.get("tick", 0)
            truck.on_tick(tick)
            return
        if routing_key.startswith("agent.msg.") or routing_key == "negotiation.cfp":
            msg = AgentMessage.from_dict(data)
            if msg.receiver in (args.agent_id, "broadcast") or routing_key == "negotiation.cfp":
                if msg.sender != args.agent_id:
                    truck.receive_message(msg)
        if routing_key.startswith("cargo.new."):
            if routing_key.endswith(args.agent_id) or data.get("agent_id") == args.agent_id:
                print(f"[{args.agent_id}] новый груз {data.get('from_node')}→{data.get('to_node')}", flush=True)
                truck.apply_cargo_assignment(data)
        if routing_key.startswith("agent.state.") and truck.platoon_partner:
            partner_id = routing_key.split(".")[-1]
            if partner_id == truck.platoon_partner:
                truck.on_partner_state(data)

    broker.subscribe(
        [
            "sim.tick",
            f"agent.msg.{args.agent_id}",
            "negotiation.cfp",
            f"cargo.new.{args.agent_id}",
            "agent.state.*",
        ],
        on_message,
        queue_name=f"agent_{args.agent_id}",
    )

    print(f"[{args.agent_id}] Агент запущен, ожидает такты симуляции...")
    try:
        broker.start_consuming()
    except KeyboardInterrupt:
        broker.close()


if __name__ == "__main__":
    main()
