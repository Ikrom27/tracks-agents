"""
State Writer — подписывается на agent.state.* и пишет снимки в Redis для GUI.
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.messaging import MessageBroker
from common.storage import StateStore


def main() -> None:
    store = StateStore()
    broker = MessageBroker()

    def on_state(routing_key: str, data: dict) -> None:
        agent_id = data.get("agent_id") or routing_key.split(".")[-1]
        store.update_agent(agent_id, data)

    broker.subscribe(["agent.state.*"], on_state, queue_name="state_writer")
    print("[StateWriter] Слушает agent.state.* → Redis")
    try:
        broker.start_consuming()
    except KeyboardInterrupt:
        broker.close()


if __name__ == "__main__":
    main()
