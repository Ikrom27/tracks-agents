#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "=== Виртуальное окружение ==="
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest -q

echo "=== Запуск Docker (Colima) ==="
colima start 2>/dev/null || true
docker-compose -f docker/docker-compose.yml up -d

echo "=== Ожидание сервисов ==="
sleep 8

echo "=== Готово. Запуск: source .venv/bin/activate && python run.py --no-docker ==="
