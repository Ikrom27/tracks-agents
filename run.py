#!/usr/bin/env python3
"""
Главный оркестратор системы tracks-agents.

Запускает:
  1. Docker-инфраструктуру (RabbitMQ, Redis, PostgreSQL) — если не запущена
  2. Локальные Python-сервисы и 5 агентов-грузовиков
  3. GUI-дашборд

Использование:
  python run.py              # полный запуск
  python run.py --no-docker  # только Python (инфра уже поднята)
  python run.py --no-gui     # без GUI
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SRC = PROJECT_ROOT / "src"
DOCKER_DIR = PROJECT_ROOT / "docker"

PROCESSES: list[subprocess.Popen] = []


def run_cmd(cmd: list[str], cwd: Path | None = None, background: bool = False) -> subprocess.Popen | None:
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    if background:
        p = subprocess.Popen(
            cmd,
            cwd=cwd or PROJECT_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        PROCESSES.append(p)
        return p
    return subprocess.run(cmd, cwd=cwd or PROJECT_ROOT, env=env, check=False).returncode  # type: ignore


def start_docker() -> bool:
    print("▶ Запуск Docker-инфраструктуры (Colima)...")
    result = subprocess.run(
        ["docker-compose", "up", "-d"],
        cwd=DOCKER_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("✗ Docker compose failed:", result.stderr)
        return False
    print("  Ожидание готовности сервисов...")
    for _ in range(30):
        health = subprocess.run(
            ["docker-compose", "ps"],
            cwd=DOCKER_DIR,
            capture_output=True,
            text=True,
        )
        if "running" in health.stdout.lower():
            time.sleep(3)
            print("✓ RabbitMQ, Redis, PostgreSQL готовы")
            return True
        time.sleep(2)
    print("⚠ Сервисы могут быть ещё не готовы, продолжаем...")
    return True


def python_executable() -> str:
    venv_py = PROJECT_ROOT / ".venv" / "bin" / "python"
    return str(venv_py) if venv_py.exists() else sys.executable


def start_python_services(no_gui: bool) -> None:
    py = python_executable()
    services = [
        ("MapService", [py, str(SRC / "services" / "map_service.py")]),
        ("StateWriter", [py, str(SRC / "services" / "state_writer.py")]),
        ("CargoDispatcher", [py, str(SRC / "services" / "cargo_dispatcher.py")]),
        ("Analytics", [py, str(SRC / "services" / "analytics.py")]),
    ]
    for name, cmd in services:
        print(f"▶ {name}...")
        run_cmd(cmd, background=True)

    time.sleep(1)

    from common.config import simulation_config

    sim = simulation_config()
    for agent in sim["agents"]:
        aid = agent["id"]
        print(f"▶ Agent {aid}...")
        run_cmd([py, str(SRC / "agents" / "run_agent.py"), "--agent-id", aid], background=True)

    time.sleep(2)
    print("▶ Simulator (tick engine)...")
    run_cmd([py, str(SRC / "services" / "simulator.py")], background=True)

    if not no_gui:
        time.sleep(1)
        print("▶ GUI Dashboard...")
        run_cmd([py, str(SRC / "gui" / "app.py")], background=False)


def stop_all() -> None:
    for p in PROCESSES:
        if p.poll() is None:
            p.terminate()
    PROCESSES.clear()


def main() -> None:
    parser = argparse.ArgumentParser(description="MAS Logistics Orchestrator")
    parser.add_argument("--no-docker", action="store_true", help="Не запускать docker compose")
    parser.add_argument("--no-gui", action="store_true", help="Запуск без GUI")
    args = parser.parse_args()

    sys.path.insert(0, str(SRC))

    print("=" * 60)
    print("  MAS Logistics — Децентрализованная маршрутизация грузовиков")
    print("=" * 60)

    if not args.no_docker:
        if not start_docker():
            sys.exit(1)

    try:
        start_python_services(no_gui=args.no_gui)
    except KeyboardInterrupt:
        print("\n▶ Остановка...")
    finally:
        stop_all()
        print("Готово.")


if __name__ == "__main__":
    main()
