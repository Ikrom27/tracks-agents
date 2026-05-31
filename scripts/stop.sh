#!/usr/bin/env bash
# Остановка всех процессов симуляции
pkill -f "tracks-agents/src/services" 2>/dev/null || true
pkill -f "tracks-agents/src/agents/run_agent" 2>/dev/null || true
pkill -f "tracks-agents/src/gui/app" 2>/dev/null || true
pkill -f "tracks-agents/run.py" 2>/dev/null || true
echo "Python-процессы остановлены."
