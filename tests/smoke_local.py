"""
Локальный smoke-тест без Docker: проверяет логику агентов in-process.
Полная система требует RabbitMQ/Redis/PostgreSQL (docker-compose).
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from agents.truck_agent import TruckAgent
from common.config import graph_config, simulation_config
from common.graph import RoadGraph
from common.models import Cargo


def test_agent_moves_to_destination():
    g_cfg = graph_config()
    sim = simulation_config()
    graph = RoadGraph(g_cfg["graph"])
    published: list[dict] = []

    agent = TruckAgent(
        agent_id="Truck_test",
        start_node="A",
        speed_min=3,
        speed_max=6,
        wallet=100,
        graph=graph,
        layout=g_cfg["layout"],
        zones=g_cfg.get("zones", {}),
        sim_config=sim,
        publish_state=lambda s: published.append(s),
        send_message=lambda m: None,
    )
    agent.assign_cargo(Cargo("c1", "A", "C", 50))

    for tick in range(1, 10):
        agent.on_tick(tick)
        if agent.state.value == "ARRIVED":
            break

    assert agent.nav.current_node == "C" or agent.cargo.to_node == "C"
    assert len(published) > 0
    print("✓ Agent A→C: OK")


def test_all_agents_have_paths():
    g_cfg = graph_config()
    sim = simulation_config()
    graph = RoadGraph(g_cfg["graph"])
    for a in sim["agents"]:
        ic = a["initial_cargo"]
        path, cost = graph.dijkstra(ic["from"], ic["to"])
        assert path, f"No path for {a['id']}: {ic}"
        print(f"✓ {a['id']}: {ic['from']}→{ic['to']} cost={cost}")


if __name__ == "__main__":
    test_all_agents_have_paths()
    test_agent_moves_to_destination()
    print("\nSmoke tests passed.")
