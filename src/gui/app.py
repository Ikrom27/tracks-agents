"""
Web Dashboard — визуализация графа и грузовиков в браузере.
Не требует tkinter. Читает состояние из Redis.
"""

from __future__ import annotations

import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Timer

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.config import graph_config, settings
from common.storage import StateStore

GUI_PORT = 8080

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>MAS Logistics — Рой грузовиков</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         background: #0f0f1a; color: #e2e8f0; display: flex; flex-direction: column; height: 100vh; }
  header { padding: 12px 20px; background: #1a1a2e; border-bottom: 1px solid #2d3748; }
  header h1 { font-size: 16px; font-weight: 600; }
  header p  { font-size: 12px; color: #718096; margin-top: 4px; }
  .speed-bar { display: flex; align-items: center; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
  .speed-bar label { font-size: 12px; color: #a0aec0; }
  .speed-bar button { background: #2d3748; color: #e2e8f0; border: none; padding: 6px 12px;
                      border-radius: 6px; cursor: pointer; font-size: 12px; }
  .speed-bar button:hover { background: #e94560; }
  .speed-bar button.active { background: #e94560; font-weight: bold; }
  #speed-val { color: #e94560; font-weight: 700; min-width: 48px; }
  .spur-node { fill: #1a3a2a; stroke: #2ecc71; }
  main { display: flex; flex: 1; overflow: hidden; }
  #canvas-wrap { flex: 1; position: relative; }
  svg { width: 100%; height: 100%; background: #1a1a2e; }
  #sidebar { width: 280px; background: #16213e; border-left: 1px solid #2d3748;
             overflow-y: auto; padding: 12px; }
  #tick { font-size: 18px; font-weight: 700; color: #e94560; margin-bottom: 12px; }
  .agent-card { background: #1a1a2e; border-radius: 8px; padding: 10px; margin-bottom: 8px;
                border-left: 3px solid var(--color); }
  .agent-card h3 { font-size: 13px; margin-bottom: 6px; }
  .agent-card p  { font-size: 11px; color: #a0aec0; line-height: 1.6; }
  .edge-label { fill: #718096; font-size: 10px; }
  .node-circle { fill: #16213e; stroke: #0f3460; stroke-width: 2; }
  .node-text   { fill: #e94560; font-size: 14px; font-weight: bold; text-anchor: middle; dominant-baseline: central; }
  .road        { stroke: #4a5568; stroke-width: 2; }
  .platoon-line { stroke-width: 1; stroke-dasharray: 4 4; opacity: 0.7; }
  .truck { transition: none; }
  footer { padding: 6px 20px; background: #1a1a2e; border-top: 1px solid #2d3748;
           font-size: 11px; color: #718096; }
</style>
</head>
<body>
<header>
  <h1>Децентрализованная многоагентная система маршрутизации</h1>
  <p>13 узлов (K/L/M — тупики) · 5 агентов · слияние колонн на ходу</p>
  <div class="speed-bar">
    <label>Скорость симуляции:</label>
    <button onclick="setSpeed(0.25)">0.25×</button>
    <button onclick="setSpeed(0.5)">0.5×</button>
    <button onclick="setSpeed(1)" class="active" id="btn-1">1×</button>
    <button onclick="setSpeed(2)">2×</button>
    <button onclick="setSpeed(4)">4×</button>
    <span id="speed-val">1×</span>
  </div>
</header>
<main>
  <div id="canvas-wrap"><svg id="graph" viewBox="0 0 820 620"></svg></div>
  <div id="sidebar">
    <div id="tick">Такт: —</div>
    <div id="agents"></div>
  </div>
</main>
<footer>60 FPS интерполяция · опрос Redis ~250 мс · Квадраты = грузовики</footer>
<script>
const COLORS = {
  Truck_1:'#e74c3c', Truck_2:'#3498db', Truck_3:'#2ecc71',
  Truck_4:'#f39c12', Truck_5:'#9b59b6'
};
const STATE_RU = {
  IDLE:'Ожидание', MOVING_SOLO:'Solo', MERGING:'Слияние',
  IN_PLATOON:'Колонна', PREPARING_SPLIT:'Расформирование', ARRIVED:'Доставка'
};
const SPUR_NODES = new Set(['K','L','M']);
let graphData = null;
let simSpeed = 1;
/** id -> { wx, wy, snap } — мировые координаты + последний снимок для экстраполяции */
let agentRender = {};
let lastPollMs = performance.now();
let simSpeedMult = 1;
const TICK_SEC = 0.4;

function worldOnEdge(layout, ef, et, prog, len) {
  const t = Math.min(1, Math.max(0, prog / Math.max(len, 1)));
  const [x1,y1] = layout[ef];
  const [x2,y2] = layout[et];
  return [x1 + (x2-x1)*t, y1 + (y2-y1)*t];
}

function agentWorldXY(snap, layout, dtSec) {
  if (snap.edge_from && snap.edge_to && snap.edge_length > 0) {
    const roads = graphData ? graphData.graph : {};
    let ef = snap.edge_from, et = snap.edge_to;
    let len = snap.edge_length;
    let prog = snap.edge_progress + (snap.speed || 0) * dtSec * simSpeedMult / TICK_SEC;
    const route = snap.route || [];
    while (prog >= len && route.length > 1) {
      prog -= len;
      const i = route.indexOf(ef);
      if (i < 0 || i + 1 >= route.length) { prog = len; break; }
      const node = route[i + 1];
      if (node !== et) { ef = route[i]; et = node; len = snap.edge_length; prog = len; break; }
      if (i + 2 >= route.length) return layout[node] || worldOnEdge(layout, ef, et, len, len);
      ef = node;
      et = route[i + 2];
      len = (roads[ef] && roads[ef][et]) ? roads[ef][et] : len;
    }
    prog = Math.min(Math.max(0, prog), len);
    return worldOnEdge(layout, ef, et, prog, len);
  }
  if (snap.position && snap.position.length === 2) return snap.position;
  return [0, 0];
}

function lerp(a, b, t) { return a + (b - a) * t; }

function animateFrame(now) {
  if (!graphData) { requestAnimationFrame(animateFrame); return; }
  const layout = graphData.layout;
  const dyn = document.getElementById('dynamic');
  if (!dyn) { requestAnimationFrame(animateFrame); return; }
  const dtSec = Math.min(0.5, (now - lastPollMs) / 1000);
  dyn.innerHTML = '';
  for (const [id, r] of Object.entries(agentRender)) {
    const snap = r.snap;
    if (!snap) continue;
    const [twx, twy] = agentWorldXY(snap, layout, dtSec);
    const jump = Math.hypot(twx - r.wx, twy - r.wy);
    if (jump > 55) { r.wx = twx; r.wy = twy; }
    else {
      r.wx = lerp(r.wx, twx, 0.18);
      r.wy = lerp(r.wy, twy, 0.18);
    }
    const [x, y] = scale(r.wx, r.wy, layout);
    const color = COLORS[id] || '#fff';
    dyn.innerHTML += `<rect class="truck" x="${x-10}" y="${y-10}" width="20" height="20"
      fill="${color}" stroke="white" stroke-width="2" rx="2"/>`;
    dyn.innerHTML += `<text x="${x}" y="${y-16}" fill="${color}" font-size="10"
      font-weight="bold" text-anchor="middle">${id.replace('Truck_','T')}</text>`;
    const partnerId = snap.platoon_partner;
    if (partnerId && agentRender[partnerId]) {
      const p = agentRender[partnerId];
      const [px, py] = scale(p.wx, p.wy, layout);
      dyn.innerHTML += `<line class="platoon-line" x1="${x}" y1="${y}" x2="${px}" y2="${py}" stroke="${color}"/>`;
    }
  }
  requestAnimationFrame(animateFrame);
}

async function setSpeed(mult) {
  simSpeed = mult;
  document.getElementById('speed-val').textContent = mult + '×';
  document.querySelectorAll('.speed-bar button').forEach(b => b.classList.remove('active'));
  const btn = document.getElementById('btn-' + mult);
  if (btn) btn.classList.add('active');
  await fetch('/api/sim/speed', { method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({multiplier: mult}) });
}

function scale(x, y, layout) {
  const xs = Object.values(layout).map(p=>p[0]);
  const ys = Object.values(layout).map(p=>p[1]);
  const minX = Math.min(...xs)-40, maxX = Math.max(...xs)+40;
  const minY = Math.min(...ys)-40, maxY = Math.max(...ys)+40;
  return [
    (x-minX)/(maxX-minX)*760+30,
    (y-minY)/(maxY-minY)*560+30
  ];
}

function drawGraph(g) {
  const svg = document.getElementById('graph');
  svg.innerHTML = '';
  const layout = g.layout, roads = g.graph;
  const drawn = new Set();
  for (const [src, neighbors] of Object.entries(roads)) {
    const [x1,y1] = scale(...layout[src], layout);
    for (const [dst, len] of Object.entries(neighbors)) {
      const key = [src,dst].sort().join('-');
      if (drawn.has(key)) continue;
      drawn.add(key);
      const [x2,y2] = scale(...layout[dst], layout);
      svg.innerHTML += `<line class="road" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
      svg.innerHTML += `<text class="edge-label" x="${(x1+x2)/2}" y="${(y1+y2)/2-6}">${len}</text>`;
    }
  }
  for (const [node, pos] of Object.entries(layout)) {
    const [x,y] = scale(...pos, layout);
    const isSpur = SPUR_NODES.has(node);
    const cls = isSpur ? 'spur-node' : 'node-circle';
    svg.innerHTML += `<circle class="${cls}" cx="${x}" cy="${y}" r="${isSpur?14:18}"/>`;
    svg.innerHTML += `<text class="node-text" x="${x}" y="${y}">${node}</text>`;
  }
  svg.innerHTML += '<g id="dynamic"></g>';
}

function syncAgents(agents) {
  if (!graphData) return;
  const layout = graphData.layout;
  for (const [id, snap] of Object.entries(agents)) {
    const [wx, wy] = agentWorldXY(snap, layout, 0);
    if (!agentRender[id]) {
      agentRender[id] = { wx, wy, snap };
    } else {
      agentRender[id].snap = snap;
    }
  }
  for (const id of Object.keys(agentRender)) {
    if (!agents[id]) delete agentRender[id];
  }
}

function updateSidebar(tick, agents, speedMult) {
  document.getElementById('tick').textContent = 'Такт: ' + (tick ?? '—') + '  ·  ' + (speedMult || 1) + '×';
  const box = document.getElementById('agents');
  box.innerHTML = '';
  for (const id of Object.keys(agents).sort()) {
    const s = agents[id], color = COLORS[id]||'#fff';
    const cargo = s.cargo || {};
    let html = `<div class="agent-card" style="--color:${color}"><h3>${id}</h3>`;
    html += `<p>Состояние: ${STATE_RU[s.state]||s.state}</p>`;
    html += `<p>Кошелёк: ${s.wallet}</p>`;
    if (cargo.from_node) html += `<p>Груз: ${cargo.from_node} → ${cargo.to_node}</p>`;
    if (s.edge_from) html += `<p>Ребро: ${s.edge_from}→${s.edge_to} (${Math.round(s.edge_progress)}/${Math.round(s.edge_length)})</p>`;
    if (s.speed != null) html += `<p>Скорость: ${s.speed}</p>`;
    if (s.platoon_partner) html += `<p>Колонна: ${s.platoon_partner}</p>`;
    if (s.merge_edge && s.state === 'MERGING') html += `<p>→ ${s.merge_edge}</p>`;
    html += '</div>';
    box.innerHTML += html;
  }
}

async function refresh() {
  try {
    const r = await fetch('/api/state');
    const d = await r.json();
    lastPollMs = performance.now();
    simSpeedMult = d.speed_multiplier || 1;
    syncAgents(d.agents);
    updateSidebar(d.tick, d.agents, d.speed_multiplier);
  } catch(e) { console.warn(e); }
}

async function init() {
  const r = await fetch('/api/graph');
  graphData = await r.json();
  drawGraph(graphData);
  requestAnimationFrame(animateFrame);
  setInterval(refresh, 250);
  refresh();
}
init();
</script>
</body>
</html>"""


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


class DashboardHandler(BaseHTTPRequestHandler):
    store = StateStore()
    graph = graph_config()

    def log_message(self, fmt: str, *args) -> None:
        pass

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            self._send(200, DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/graph":
            body = json.dumps(self.graph, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
        elif self.path == "/api/state":
            agents = self.store.get_all_agents()
            meta = self.store.get_sim_meta() or {}
            payload = json.dumps(
                {
                    "tick": meta.get("tick"),
                    "speed_multiplier": meta.get("speed_multiplier", 1.0),
                    "agents": agents,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
        else:
            self._send(404, b'{"error":"not found"}', "application/json")

    def do_POST(self) -> None:
        if self.path == "/api/sim/speed":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            data = json.loads(body.decode("utf-8"))
            mult = float(data.get("multiplier", 1.0))
            self.store.set_speed_multiplier(mult)
            self._send(200, json.dumps({"multiplier": mult}).encode(), "application/json")
        else:
            self._send(404, b'{"error":"not found"}', "application/json")


def main() -> None:
    port = settings().get("gui", {}).get("port", GUI_PORT)
    server = ReusableHTTPServer(("127.0.0.1", port), DashboardHandler)
    url = f"http://127.0.0.1:{port}/"
    print(f"[GUI] Dashboard: {url}")
    Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[GUI] Остановлен.")


if __name__ == "__main__":
    main()
