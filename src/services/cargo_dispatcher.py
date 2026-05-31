"""
Cargo Dispatcher — грузы с уклоном в хабы и тупиковые точки (K, L, M).
"""

from __future__ import annotations

import random
import sys
import uuid
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.config import graph_config, simulation_config
from common.messaging import MessageBroker
from common.models import AgentMessage


def pick_destination(pool: list[str], from_node: str, hub_nodes: list[str], spur_nodes: list[str], bias: float) -> str:
    candidates = [n for n in pool if n != from_node]
    if random.random() < bias:
        preferred = [n for n in candidates if n in hub_nodes + spur_nodes]
        if preferred:
            return random.choice(preferred)
    return random.choice(candidates)


def random_cargo(
    agent_id: str,
    pool: list[str],
    base_reward: float,
    from_node: str,
    hub_nodes: list[str],
    spur_nodes: list[str],
    bias: float,
) -> dict:
    dst = pick_destination(pool, from_node, hub_nodes, spur_nodes, bias)
    if dst in spur_nodes:
        reward = base_reward + random.randint(10, 40)
    else:
        reward = base_reward + random.randint(0, 30)
    return {
        "agent_id": agent_id,
        "cargo_id": uuid.uuid4().hex[:8],
        "from_node": from_node,
        "to_node": dst,
        "reward": reward,
    }


def main() -> None:
    sim = simulation_config()
    g_cfg = graph_config()
    pool = sim.get("cargo_nodes_pool", [])
    hub_nodes = g_cfg.get("hub_nodes", ["D", "E", "G"])
    spur_nodes = g_cfg.get("spur_nodes", ["K", "L", "M"])
    bias = float(sim.get("cargo_hub_bias", 0.55))
    base_reward = sim.get("cargo_reward_base", 50)
    broker = MessageBroker()

    def on_service(_routing_key: str, data: dict) -> None:
        try:
            msg = AgentMessage.from_dict(data)
        except (TypeError, KeyError) as exc:
            print(f"[CargoDispatcher] bad message: {exc}", flush=True)
            return
        if msg.content.get("event") != "CARGO_DELIVERED":
            return
        from_node = msg.content.get("to_node", random.choice(pool))
        cargo = random_cargo(msg.sender, pool, base_reward, from_node, hub_nodes, spur_nodes, bias)
        broker.publish(f"cargo.new.{msg.sender}", cargo)
        print(
            f"[CargoDispatcher] {msg.sender}: {cargo['from_node']} → {cargo['to_node']}",
            flush=True,
        )

    broker.subscribe(["service.cargo_dispatcher"], on_service, queue_name="cargo_dispatcher")
    print("[CargoDispatcher] Готов (хабы + тупики K/L/M)", flush=True)
    try:
        broker.start_consuming()
    except KeyboardInterrupt:
        broker.close()


if __name__ == "__main__":
    main()
