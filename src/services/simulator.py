"""
Simulation Engine — публикует такты; скорость задаётся множителем в Redis.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.config import simulation_config
from common.messaging import MessageBroker
from common.storage import StateStore


def main() -> None:
    sim = simulation_config()
    base_interval = sim.get("tick_interval_ms", 400) / 1000.0
    broker = MessageBroker()
    store = StateStore()
    tick = 0

    store.set_sim_meta({
        "tick": 0,
        "running": True,
        "agents": len(sim["agents"]),
        "speed_multiplier": 1.0,
    })
    print(f"[Simulator] Базовый интервал: {base_interval}s (управление в GUI)")

    try:
        while True:
            mult = store.get_speed_multiplier()
            interval = base_interval / mult

            broker.publish(
                "sim.tick",
                {"tick": tick, "interval_ms": int(interval * 1000), "speed_multiplier": mult},
            )
            meta = store.get_sim_meta() or {}
            meta.update({"tick": tick, "running": True, "speed_multiplier": mult})
            store.set_sim_meta(meta)

            tick += 1
            time.sleep(interval)
    except KeyboardInterrupt:
        store.set_sim_meta({"tick": tick, "running": False, "speed_multiplier": 1.0})
        broker.close()
        print("\n[Simulator] Остановлен.")


if __name__ == "__main__":
    main()
