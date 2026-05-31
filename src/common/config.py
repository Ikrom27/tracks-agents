"""Загрузка конфигурации и путей проекта."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


def load_json(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def settings() -> dict[str, Any]:
    return load_json("settings.json")


def graph_config() -> dict[str, Any]:
    return load_json("graph.json")


def simulation_config() -> dict[str, Any]:
    return load_json("simulation.json")
