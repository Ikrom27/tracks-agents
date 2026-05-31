"""Модели данных: состояния агентов, FIPA-сообщения, грузы."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional


class AgentState(str, Enum):
    IDLE = "IDLE"
    WAITING = "WAITING"  # deprecated, не используется
    MOVING_SOLO = "MOVING_SOLO"
    MERGING = "MERGING"
    IN_PLATOON = "IN_PLATOON"
    PREPARING_SPLIT = "PREPARING_SPLIT"
    ARRIVED = "ARRIVED"


class Performative(str, Enum):
    """FIPA-ACL performatives для переговоров."""

    CFP = "CFP"
    PROPOSE = "PROPOSE"
    ACCEPT_PROPOSAL = "ACCEPT_PROPOSAL"
    REJECT_PROPOSAL = "REJECT_PROPOSAL"
    INFORM = "INFORM"
    REQUEST = "REQUEST"


@dataclass
class Cargo:
    cargo_id: str
    from_node: str
    to_node: str
    reward: float = 50.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Cargo:
        return cls(**data)


@dataclass
class AgentMessage:
    performative: str
    sender: str
    receiver: str
    content: dict[str, Any] = field(default_factory=dict)
    tick: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentMessage:
        return cls(**data)


@dataclass
class AgentSnapshot:
    """Снимок состояния агента для Redis / GUI."""

    agent_id: str
    state: str
    current_node: Optional[str]
    edge_from: Optional[str]
    edge_to: Optional[str]
    edge_progress: float
    edge_length: float
    position: list[float]
    cargo: Optional[dict[str, Any]]
    wallet: float
    platoon_partner: Optional[str]
    platoon_role: Optional[str]
    route: list[str] = field(default_factory=list)
    tick: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentSnapshot:
        return cls(**data)
