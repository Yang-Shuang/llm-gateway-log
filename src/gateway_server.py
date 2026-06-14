import json
import threading
import time
import uuid
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import List, Optional
from urllib.parse import urlparse

from src.logger import format_timestamp


class GatewayHandler(BaseHTTPRequestHandler):
    target_host: str = ""
    log_worker = None
    log_stream: bool = False

    def do_GET(self):
        self._forward_request()

    def do_POST(self):
        self._forward_request()

    def do_PUT(self):
        self._forward_request()

    def do_DELETE(self):
        self._forward_request()

    def do_PATCH(self):
        self._forward_request()

    def do_OPTIONS(self):
        self._forward_request()

    def _forward_request(self):
        request_id = str(uuid.uuid4())
        req_timestamp = format_timestamp()

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else b""

        headers_dict = dict(self.headers)

        self.log_worker.put({
            "type": "request",
            "timestamp": req_timestamp,
            "request_id": request_id,
            "method": self.command,
            "path": self.path,
            "headers": headers_dict,
            "body": body.decode("utf-8", errors="replace"),
        })

        try:
            parsed = urlparse(self.target_host)
            is_https = parsed.scheme == "https"
            netloc = parsed.netloc

            if is_https:
                conn = HTTPSConnection(netloc, timeout=300)
            else:
                conn = HTTPConnection(netloc, timeout=300)

            req_headers = {}
            for key, value in self.headers.items():
                if key.lower() not in ("host", "content-length"):
                    req_headers[key] = value

            start_time = time.time()

            conn.request(
                self.command,
                self.path,
                body=body if body else None,
                headers=req_headers,
            )

            resp = conn.getresponse()
            status_code = resp.status
            resp_headers = dict(resp.getheaders())

            self.send_response(status_code)
            for key, value in resp.getheaders():
                if key.lower() not in ("transfer-encoding", "content-length"):
                    self.send_header(key, value)
            self.end_headers()

            chunks: List[bytes] = []
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                chunks.append(chunk)
                self.wfile.write(chunk)
                self.wfile.flush()
                if self.log_stream:
                    self.log_worker.put({
                        "type": "stream_chunk",
                        "timestamp": format_timestamp(),
                        "request_id": request_id,
                        "chunk": chunk.decode("utf-8", errors="replace"),
                    })

            duration_ms = int((time.time() - start_time) * 1000)
            resp_body = b"".join(chunks)

            conn.close()

            self.log_worker.put({
                "type": "response",
                "timestamp": format_timestamp(),
                "request_id": request_id,
                "status_code": status_code,
                "headers": resp_headers,
                "body": resp_body.decode("utf-8", errors="replace"),
                "duration_ms": duration_ms,
            })

        except Exception as e:
            try:
                error_body = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(error_body)))
                self.end_headers()
                self.wfile.write(error_body)
            except Exception:
                pass

            self.log_worker.put({
                "type": "response",
                "timestamp": format_timestamp(),
                "request_id": request_id,
                "status_code": 502,
                "headers": {},
                "body": "",
                "duration_ms": 0,
            })

    def log_message(self, format, *args):
        pass


class GatewayServer:
    def __init__(self, port: int, target_host: str, log_worker,
                 log_stream: bool = False):
        self.port = port
        self.target_host = target_host
        self.log_worker = log_worker
        self.log_stream = log_stream
        self._thread: Optional[threading.Thread] = None
        self._server: Optional[HTTPServer] = None

    def start(self):
        GatewayHandler.target_host = self.target_host
        GatewayHandler.log_worker = self.log_worker
        GatewayHandler.log_stream = self.log_stream

        self._server = HTTPServer(("0.0.0.0", self.port), GatewayHandler)
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        daemon=True)
        self._thread.start()
        print(f"\033[34m[I] 网关已启动 - 监听端口: {self.port}, "
              f"转发目标: {self.target_host}\033[0m")

    def stop(self):
        if self._server:
            self._server.shutdown()
