"""
Map Service — HTTP-сервис цифровой карты (граф дорог).
Агенты запрашивают локальный участок графа; не управляет агентами.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common.config import graph_config, settings


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


class MapHandler(BaseHTTPRequestHandler):
    graph_data = graph_config()

    def log_message(self, format: str, *args) -> None:
        pass

    def _json_response(self, data: dict, code: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._json_response({"status": "ok"})
        elif parsed.path == "/graph":
            self._json_response(self.graph_data)
        elif parsed.path == "/graph/neighbors":
            qs = parse_qs(parsed.query)
            node = qs.get("node", [""])[0]
            neighbors = self.graph_data["graph"].get(node, {})
            self._json_response({"node": node, "neighbors": neighbors})
        elif parsed.path == "/graph/path":
            qs = parse_qs(parsed.query)
            start = qs.get("from", ["A"])[0]
            goal = qs.get("to", ["J"])[0]
            from common.graph import RoadGraph

            g = RoadGraph(self.graph_data["graph"])
            path, cost = g.dijkstra(start, goal)
            self._json_response({"from": start, "to": goal, "path": path, "cost": cost})
        else:
            self._json_response({"error": "not found"}, 404)


def main() -> None:
    cfg = settings()["map_service"]
    server = ReusableHTTPServer((cfg["host"], cfg["port"]), MapHandler)
    print(f"[MapService] http://{cfg['host']}:{cfg['port']}/graph")
    server.serve_forever()


if __name__ == "__main__":
    main()
