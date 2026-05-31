# MAS Logistics — tracks-agents

Децентрализованная многоагентная система маршрутизации и формирования колонн автономных грузовиков.

## Архитектура

```
┌─────────────────────────────────────────────────────────────┐
│  Docker (Colima): RabbitMQ │ Redis │ PostgreSQL           │
└─────────────────────────────────────────────────────────────┘
         ▲ Pub/Sub              ▲ state        ▲ analytics
         │                      │              │
┌────────┴────────┐   ┌─────────┴───┐   ┌──────┴──────┐
│ 5× Truck Agent  │   │ StateWriter │   │  Analytics  │
│ (локально)      │   │ + GUI       │   │  Service    │
└────────┬────────┘   └─────────────┘   └─────────────┘
         │
┌────────┴────────┐   ┌─────────────┐   ┌─────────────┐
│  Simulator      │   │ Map Service │   │ Cargo       │
│  (sim.tick)     │   │ (HTTP:8001) │   │ Dispatcher  │
└─────────────────┘   └─────────────┘   └─────────────┘
```

- **Агенты** — автономные процессы, решения принимают локально (`act` / `on_tick`)
- **RabbitMQ** — шина V2V-сообщений (FIPA-ACL: CFP, PROPOSE, ACCEPT, INFORM)
- **Redis** — текущие координаты для GUI
- **PostgreSQL** — логи доставок и микроплатежей колонны
- **Map Service** — граф дорог (10 узлов), без управления агентами

## Быстрый старт

```bash
cd tracks-agents
./start.sh              # полный запуск, откроется http://127.0.0.1:8080/
./start.sh --no-gui     # без GUI (терминал)
./start.sh --verify     # проверка: 20 тактов + Redis
```

Скрипт `start.sh` автоматически:
- создаёт `.venv` и ставит зависимости
- запускает Colima (если не запущена)
- поднимает RabbitMQ, Redis, PostgreSQL через `docker-compose`
- запускает все Python-сервисы, 5 агентов и GUI

### Ручной запуск (альтернатива)

### Проверка без Docker

```bash
python -m pytest tests/ -v
python tests/smoke_local.py
```

## Структура проекта

```
tracks-agents/
├── config/           # graph.json, simulation.json, settings.json
├── docker/           # docker-compose.yml, init.sql
├── scripts/          # setup.sh, stop.sh
├── src/
│   ├── common/       # graph, messaging, models, storage
│   ├── agents/       # truck_agent, navigation, negotiation, wallet
│   ├── services/     # map, simulator, state_writer, cargo, analytics
│   └── gui/          # Tkinter dashboard
├── tests/
├── run.py            # оркестратор
└── requirements.txt
```

## Параметры симуляции

| Параметр | Значение |
|----------|----------|
| Узлов графа | 10 (A–J) |
| Агентов | 5 (Truck_1 … Truck_5) |
| Скорость | 10–12 ед/такт |
| Грузы | Непрерывный цикл через Cargo Dispatcher |

## RabbitMQ Management UI

http://localhost:15672 — логин `mas`, пароль `mas_secret`

## Map Service API

- `GET /graph` — полный граф
- `GET /graph/path?from=A&to=J` — кратчайший путь
- `GET /health` — проверка

## Тесты

```bash
python3 -m pytest tests/ -v
```

## Связь с курсовой

Проект реализует архитектуру из `docs/Практическая часть.md`:
- Contract Net Protocol для переговоров о колонне
- Микроплатежи лидеру колонны
- Стохастическая маршрутизация при блокировке ребра
- Протокол расформирования колонны перед развилкой

Прототип `tracks/` — упрощённая tick-based версия для отладки логики.
