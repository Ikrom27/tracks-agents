"""Клиенты Redis и PostgreSQL."""

from __future__ import annotations

import json
from typing import Any, Optional

import psycopg2
import redis

from common.config import settings


def redis_client() -> redis.Redis:
    cfg = settings()["redis"]
    return redis.Redis(
        host=cfg["host"], port=cfg["port"], db=cfg["db"], decode_responses=True
    )


def postgres_connection():
    cfg = settings()["postgres"]
    return psycopg2.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        dbname=cfg["database"],
    )


class StateStore:
    """Запись/чтение состояния агентов в Redis."""

    def __init__(self) -> None:
        self.client = redis_client()
        self.state_key = settings()["redis"]["state_key"]
        self.sim_key = settings()["redis"]["sim_key"]

    def update_agent(self, agent_id: str, snapshot: dict[str, Any]) -> None:
        self.client.hset(self.state_key, agent_id, json.dumps(snapshot, ensure_ascii=False))

    def get_all_agents(self) -> dict[str, dict[str, Any]]:
        raw = self.client.hgetall(self.state_key)
        return {k: json.loads(v) for k, v in raw.items()}

    def set_sim_meta(self, meta: dict[str, Any]) -> None:
        self.client.set(self.sim_key, json.dumps(meta, ensure_ascii=False))

    def get_sim_meta(self) -> Optional[dict[str, Any]]:
        raw = self.client.get(self.sim_key)
        return json.loads(raw) if raw else None

    def get_speed_multiplier(self) -> float:
        meta = self.get_sim_meta() or {}
        return float(meta.get("speed_multiplier", 1.0))

    def set_speed_multiplier(self, multiplier: float) -> None:
        meta = self.get_sim_meta() or {}
        meta["speed_multiplier"] = max(0.25, min(4.0, multiplier))
        self.set_sim_meta(meta)


class AnalyticsStore:
    """Асинхронная запись событий в PostgreSQL."""

    def log_event(self, tick: int, agent_id: str, event_type: str, payload: dict) -> None:
        with postgres_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO agent_events (tick, agent_id, event_type, payload)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (tick, agent_id, event_type, json.dumps(payload)),
                )
            conn.commit()

    def log_delivery(
        self, agent_id: str, from_node: str, to_node: str, tick: int, reward: float
    ) -> None:
        with postgres_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cargo_deliveries (agent_id, from_node, to_node, tick, reward)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (agent_id, from_node, to_node, tick, reward),
                )
            conn.commit()

    def log_platoon_payment(
        self, tick: int, from_agent: str, to_agent: str, amount: float
    ) -> None:
        with postgres_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO platoon_transactions (tick, from_agent, to_agent, amount)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (tick, from_agent, to_agent, amount),
                )
            conn.commit()
