"""
Analytics Service — записывает события агентов и платежи колонны в PostgreSQL.
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.messaging import MessageBroker
from common.models import AgentMessage
from common.storage import AnalyticsStore


def main() -> None:
    analytics = AnalyticsStore()
    broker = MessageBroker()

    def on_event(_routing_key: str, data: dict) -> None:
        if "performative" not in data:
            return
        msg = AgentMessage.from_dict(data)
        event = msg.content.get("event")
        tick = msg.tick

        if event == "PLATOON_PAYMENT":
            analytics.log_platoon_payment(
                tick,
                msg.content.get("from_agent", ""),
                msg.content.get("to_agent", msg.sender),
                float(msg.content.get("amount", 0)),
            )
            analytics.log_event(tick, msg.sender, "PLATOON_PAYMENT", msg.content)
        elif event == "CARGO_DELIVERED":
            analytics.log_delivery(
                msg.sender,
                msg.content.get("from_node", ""),
                msg.content.get("to_node", ""),
                tick,
                float(msg.content.get("reward", 0)),
            )
            analytics.log_event(tick, msg.sender, "CARGO_DELIVERED", msg.content)

    broker.subscribe(["service.analytics"], on_event, queue_name="analytics")
    print("[Analytics] Слушает service.analytics → PostgreSQL")
    try:
        broker.start_consuming()
    except KeyboardInterrupt:
        broker.close()


if __name__ == "__main__":
    main()
