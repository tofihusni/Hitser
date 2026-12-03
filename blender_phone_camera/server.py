"""Servidor local que recibe los controles del celular. No importa bpy."""

import hmac
import json
import queue
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:  # dentro del paquete de Blender
    from .motion import AXES, sanitize
except ImportError:  # al probar con unittest desde esta carpeta
    from motion import AXES, sanitize

WEB_FILE = Path(__file__).parent / "web" / "index.html"
ALLOWED_COMMANDS = {"record_start", "record_stop"}
AXIS_TIMEOUT = 0.5  # s; si el celular deja de mandar, la cámara se queda quieta
MAX_BODY = 4096


class ControlState:
    def __init__(self):
        self.token = secrets.token_urlsafe(8)
        self._lock = threading.Lock()
        self._axes = {k: 0.0 for k in AXES}
        self._last_input = 0.0
        self.commands = queue.Queue()
        self.status = {"recording": False, "frame": 0}

    def set_axes(self, data, now):
        with self._lock:
            for k in AXES:
                if k in data:
                    self._axes[k] = sanitize(data[k])
            self._last_input = now

    def get_axes(self, now):
        with self._lock:
            if now - self._last_input > AXIS_TIMEOUT:
                return {k: 0.0 for k in AXES}
            return dict(self._axes)


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _authorized(self):
            sent = self.headers.get("X-Token", "")
            return hmac.compare_digest(sent, state.token)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > MAX_BODY:
                return None
            try:
                data = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeDecodeError):
                return None
            return data if isinstance(data, dict) else None

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, WEB_FILE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/status":
                if not self._authorized():
                    return self._send(403)
                self._send(200, json.dumps(state.status).encode())
            else:
                self._send(404)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if not self._authorized():
                return self._send(403)
            data = self._read_json()
            if data is None:
                return self._send(400)
            if path == "/input":
                state.set_axes(data, time.monotonic())
                return self._send(204)
            if path == "/command":
                name = data.get("name")
                if name not in ALLOWED_COMMANDS:
                    return self._send(400)
                state.commands.put(name)
                return self._send(204)
            self._send(404)

        def log_message(self, fmt, *args):
            pass  # sin ruido en la consola de Blender

    return Handler


class PhoneServer:
    def __init__(self, host="0.0.0.0", port=8765):
        self.state = ControlState()
        self.httpd = ThreadingHTTPServer((host, port), make_handler(self.state))
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def port(self):
        return self.httpd.server_address[1]

    def start(self):
        self._thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
