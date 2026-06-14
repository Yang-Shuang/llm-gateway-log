# LLM Gateway Log 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个轻量级 HTTP 网关代理，全量转发请求到目标大模型 API，同时记录请求/响应日志，并提供浏览器端日志查看页面。

**Architecture:** 线程 + Queue 模式。Gateway Server 和 Static File Server 分别运行在独立线程，Log Worker 通过 `queue.Queue` 接收消息，在独立线程中顺序处理日志写入、控制台输出和协议解析。零第三方依赖，纯 Python 标准库。

**Tech Stack:** Python 3 标准库（socketserver, http.server, http.client, threading, queue, json, uuid），HTML + CSS + JS

---

## 文件结构

| 文件 | 职责 |
|------|------|
| `config.json` | 配置文件（端口、hosts 列表、log_stream） |
| `src/__init__.py` | 空文件，标识 Python 包 |
| `src/logger.py` | 日志级别枚举、ANSI 颜色代码、格式化函数 |
| `src/config.py` | 加载 config.json，根据 name 匹配 host |
| `src/protocol_parser.py` | 解析 OpenAI/Anthropic SSE 流式数据 |
| `src/log_worker.py` | 日志工作线程，从 Queue 取消息处理 |
| `src/gateway_server.py` | 网关服务器，监听端口、全量转发请求 |
| `gateway.py` | 入口脚本，加载配置、启动所有线程 |
| `static/index.html` | 日志查看页面 |

---

### Task 1: 日志工具模块 (`src/logger.py`)

**Files:**
- Create: `src/__init__.py`
- Create: `src/logger.py`

- [ ] **Step 1: 创建 `src/__init__.py`**

```bash
touch src/__init__.py
```

- [ ] **Step 2: 创建 `src/logger.py`**

```python
from datetime import datetime
from enum import Enum


class LogLevel(Enum):
    VERBOSE = ("V", "")
    DEBUG = ("D", "\033[32m")
    INFO = ("I", "\033[34m")
    ERROR = ("E", "\033[31m")

    @property
    def tag(self) -> str:
        return self.value[0]

    @property
    def color(self) -> str:
        return self.value[1]


COLOR_RESET = "\033[0m"


def format_timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H-%M-%S.%f")[:-3]


def format_log_line(timestamp: str, level: LogLevel, message: str) -> str:
    return f"{timestamp} [{level.tag}] {message}"


def format_console_line(timestamp: str, level: LogLevel, message: str) -> str:
    if level.color:
        return f"{level.color}{timestamp} [{level.tag}] {message}{COLOR_RESET}"
    return f"{timestamp} [{level.tag}] {message}"


def get_log_filename() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H-%M-%S") + ".log"
```

- [ ] **Step 3: 提交**

```bash
git add src/__init__.py src/logger.py
git commit -m "feat: add logger module with log levels, colors, and formatting"
```

---

### Task 2: 配置加载模块 (`src/config.py`)

**Files:**
- Create: `config.json`
- Create: `src/config.py`

- [ ] **Step 1: 创建 `config.json`**

```json
{
    "port": "6868",
    "htmlPort": "6767",
    "log_stream": false,
    "hosts": [
        {
            "name": "gpt",
            "host": "http://api.openai.com"
        },
        {
            "name": "claude",
            "host": "http://api.anthropic.com"
        }
    ]
}
```

- [ ] **Step 2: 创建 `src/config.py`**

```python
import json
import os
import sys
from dataclasses import dataclass


@dataclass
class Config:
    port: int
    html_port: int
    log_stream: bool
    target_host: str
    target_name: str


def _find_config_path() -> str:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(script_dir), "config.json")


def load_config(name: str) -> Config:
    config_path = _find_config_path()
    if not os.path.exists(config_path):
        print(f"\033[31m[E] 配置文件不存在: {config_path}\033[0m")
        sys.exit(1)

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"\033[31m[E] 配置文件格式错误: {e}\033[0m")
        sys.exit(1)

    hosts = data.get("hosts", [])
    matched = None
    available_names = []
    for item in hosts:
        n = item.get("name", "")
        available_names.append(n)
        if n == name:
            matched = item
            break

    if matched is None:
        print(f"\033[31m[E] 未找到匹配的 host: '{name}'\033[0m")
        print(f"\033[34m[I] 可用的 name: {', '.join(available_names)}\033[0m")
        sys.exit(1)

    return Config(
        port=int(data.get("port", 6868)),
        html_port=int(data.get("htmlPort", 6767)),
        log_stream=bool(data.get("log_stream", False)),
        target_host=matched["host"].rstrip("/"),
        target_name=matched["name"],
    )
```

- [ ] **Step 3: 提交**

```bash
git add config.json src/config.py
git commit -m "feat: add config loader with config.json support"
```

---

### Task 3: 协议解析模块 (`src/protocol_parser.py`)

**Files:**
- Create: `src/protocol_parser.py`

- [ ] **Step 1: 创建 `src/protocol_parser.py`**

```python
import json
from typing import List, Optional, Tuple


def parse_openai_sse(body: str) -> List[Tuple[str, str]]:
    results: List[Tuple[str, str]] = []
    reasoning_parts: List[str] = []
    content_parts: List[str] = []
    tool_calls: List[dict] = []

    for line in body.split("\n"):
        line = line.strip()
        if not line.startswith("data: "):
            continue
        data_str = line[6:]
        if data_str == "[DONE]":
            continue
        try:
            data = json.loads(data_str)
        except json.JSONDecodeError:
            continue

        choices = data.get("choices", [])
        for choice in choices:
            delta = choice.get("delta", {})
            rc = delta.get("reasoning_content")
            if rc:
                reasoning_parts.append(rc)
            c = delta.get("content")
            if c:
                content_parts.append(c)
            tc = delta.get("tool_calls")
            if tc:
                tool_calls.extend(tc)

    if reasoning_parts:
        results.append(("思考内容", "".join(reasoning_parts)))
    if content_parts:
        results.append(("输出内容", "".join(content_parts)))
    for tc in tool_calls:
        results.append(("工具调用", json.dumps(tc, ensure_ascii=False)))

    return results


def parse_anthropic_sse(body: str) -> List[Tuple[str, str]]:
    results: List[Tuple[str, str]] = []
    thinking_parts: List[str] = []
    text_parts: List[str] = []
    tool_uses: List[dict] = []
    current_tool: Optional[dict] = None
    input_json_parts: List[str] = []

    lines = body.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("data: "):
            data_str = line[6:]
            try:
                data = json.loads(data_str)
            except json.JSONDecodeError:
                i += 1
                continue

            msg_type = data.get("type", "")
            if msg_type == "content_block_start":
                cb = data.get("content_block", {})
                if cb.get("type") == "tool_use":
                    if current_tool:
                        current_tool["input"] = json.loads(
                            "".join(input_json_parts) or "{}")
                        tool_uses.append(current_tool)
                    current_tool = {
                        "name": cb.get("name", ""),
                        "id": cb.get("id", ""),
                    }
                    input_json_parts = []
            elif msg_type == "content_block_delta":
                delta = data.get("delta", {})
                delta_type = delta.get("type", "")
                if delta_type == "thinking":
                    t = delta.get("thinking", "")
                    if t:
                        thinking_parts.append(t)
                elif delta_type == "text_delta":
                    t = delta.get("text", "")
                    if t:
                        text_parts.append(t)
                elif delta_type == "input_json_delta":
                    pj = delta.get("partial_json", "")
                    if pj:
                        input_json_parts.append(pj)
            elif msg_type == "content_block_stop":
                if current_tool and input_json_parts:
                    try:
                        current_tool["input"] = json.loads(
                            "".join(input_json_parts))
                    except json.JSONDecodeError:
                        current_tool["input"] = "".join(input_json_parts)
                    tool_uses.append(current_tool)
                    current_tool = None
                    input_json_parts = []
        i += 1

    if current_tool:
        try:
            current_tool["input"] = json.loads(
                "".join(input_json_parts) or "{}")
        except json.JSONDecodeError:
            current_tool["input"] = "".join(input_json_parts)
        tool_uses.append(current_tool)

    if thinking_parts:
        results.append(("思考内容", "".join(thinking_parts)))
    if text_parts:
        results.append(("输出内容", "".join(text_parts)))
    for tu in tool_uses:
        results.append(("工具调用", json.dumps(tu, ensure_ascii=False)))

    return results


def parse_response_body(body: str) -> List[Tuple[str, str]]:
    if not body.strip():
        return []

    if "event: " in body:
        return parse_anthropic_sse(body)

    if "data: " in body:
        return parse_openai_sse(body)

    return []
```

- [ ] **Step 2: 提交**

```bash
git add src/protocol_parser.py
git commit -m "feat: add protocol parser for OpenAI and Anthropic SSE"
```

---

### Task 4: 日志工作线程 (`src/log_worker.py`)

**Files:**
- Create: `src/log_worker.py`

- [ ] **Step 1: 创建 `src/log_worker.py`**

```python
import os
import queue
import threading
from typing import Optional

from src.logger import (
    LogLevel,
    format_timestamp,
    format_log_line,
    format_console_line,
    get_log_filename,
)
from src.protocol_parser import parse_response_body


class LogWorker:
    def __init__(self, log_dir: str):
        self.queue: queue.Queue = queue.Queue()
        self.log_dir = log_dir
        self.log_file: Optional[str] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        os.makedirs(self.log_dir, exist_ok=True)
        filename = get_log_filename()
        self.log_file = os.path.join(self.log_dir, filename)
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self.queue.put(None)

    def put(self, msg: dict):
        self.queue.put(msg)

    def _run(self):
        while self._running:
            try:
                msg = self.queue.get(timeout=1)
            except queue.Empty:
                continue
            if msg is None:
                break
            self._process(msg)

    def _process(self, msg: dict):
        msg_type = msg.get("type", "")
        timestamp = msg.get("timestamp", format_timestamp())

        if msg_type == "request":
            self._write_log(
                timestamp, LogLevel.INFO,
                f"{msg.get('method', '')} {msg.get('path', '')} - 请求到达"
            )
            headers_str = str(msg.get("headers", {}))
            self._write_log(
                timestamp, LogLevel.DEBUG,
                f"Request Headers: {headers_str}"
            )
            body = msg.get("body", "")
            if body:
                self._write_log(
                    timestamp, LogLevel.DEBUG,
                    f"Request Body: {body[:500]}"
                )

        elif msg_type == "response":
            status = msg.get("status_code", 0)
            duration = msg.get("duration_ms", 0)
            self._write_log(
                timestamp, LogLevel.INFO,
                f"响应完成 - status={status}, 耗时={duration}ms"
            )
            body = msg.get("body", "")
            if body:
                parsed = parse_response_body(body)
                for category, content in parsed:
                    self._write_log(
                        timestamp, LogLevel.VERBOSE,
                        f"{category}: {content}"
                    )

        elif msg_type == "stream_chunk":
            chunk = msg.get("chunk", "")
            self._write_log(
                timestamp, LogLevel.VERBOSE,
                f"stream chunk: {chunk.rstrip()}"
            )

    def _write_log(self, timestamp: str, level: LogLevel, message: str):
        line = format_log_line(timestamp, level, message)
        console_line = format_console_line(timestamp, level, message)

        print(console_line)

        if self.log_file:
            try:
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except IOError as e:
                print(f"\033[31m[E] 日志写入失败: {e}\033[0m")
```

- [ ] **Step 2: 提交**

```bash
git add src/log_worker.py
git commit -m "feat: add log worker with queue-based async logging"
```

---

### Task 5: 网关服务器 (`src/gateway_server.py`)

**Files:**
- Create: `src/gateway_server.py`

- [ ] **Step 1: 创建 `src/gateway_server.py`**

```python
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
```

- [ ] **Step 2: 提交**

```bash
git add src/gateway_server.py
git commit -m "feat: add gateway server with full request forwarding"
```

---

### Task 6: 入口脚本 (`gateway.py`)

**Files:**
- Create: `gateway.py`

- [ ] **Step 1: 创建 `gateway.py`**

```python
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, HTTPServer

from src.config import load_config
from src.gateway_server import GatewayServer
from src.log_worker import LogWorker


class RedirectHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self.path = "/static/index.html"
        super().do_GET()

    def log_message(self, format, *args):
        pass


def run_static_server(port: int, root_dir: str):
    os.chdir(root_dir)
    server = HTTPServer(("0.0.0.0", port), RedirectHandler)
    print(f"\033[34m[I] 日志查看页面已启动: http://localhost:{port}\033[0m")
    server.serve_forever()


def main():
    if len(sys.argv) < 2:
        print("用法: python gateway.py <name>")
        print("示例: python gateway.py gpt")
        sys.exit(1)

    name = sys.argv[1]
    config = load_config(name)

    project_dir = os.path.dirname(os.path.abspath(__file__))
    log_dir = os.path.join(project_dir, "logs")

    log_worker = LogWorker(log_dir)
    log_worker.start()

    gateway = GatewayServer(
        port=config.port,
        target_host=config.target_host,
        log_worker=log_worker,
        log_stream=config.log_stream,
    )
    gateway.start()

    static_thread = threading.Thread(
        target=run_static_server,
        args=(config.html_port, project_dir),
        daemon=True,
    )
    static_thread.start()

    print(f"\033[34m[I] 服务已启动，按 Ctrl+C 停止\033[0m")
    try:
        while True:
            threading.Event().wait(1)
    except KeyboardInterrupt:
        print("\n\033[34m[I] 正在停止服务...\033[0m")
        gateway.stop()
        log_worker.stop()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 提交**

```bash
git add gateway.py
git commit -m "feat: add entry point with gateway, static server, and log worker"
```

---

### Task 7: HTML 日志查看页面 (`static/index.html`)

**Files:**
- Create: `static/index.html`

- [ ] **Step 1: 创建 `static/index.html`**

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LLM Gateway Log</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
       background: #1e1e1e; color: #d4d4d4; display: flex; height: 100vh; }
.sidebar { width: 260px; min-width: 260px; background: #252526;
           border-right: 1px solid #3c3c3c; display: flex;
           flex-direction: column; overflow: hidden; }
.sidebar-header { padding: 16px; font-size: 14px; font-weight: bold;
                  color: #ccc; border-bottom: 1px solid #3c3c3c;
                  letter-spacing: 1px; }
.file-list { flex: 1; overflow-y: auto; padding: 4px 0; }
.file-item { padding: 8px 16px; cursor: pointer; font-size: 13px;
             color: #ccc; white-space: nowrap; overflow: hidden;
             text-overflow: ellipsis; transition: background 0.15s; }
.file-item:hover { background: #2a2d2e; }
.file-item.active { background: #094771; color: #fff; }
.sidebar-footer { padding: 12px 16px; border-top: 1px solid #3c3c3c;
                  display: flex; align-items: center; gap: 10px; }
.sidebar-footer label { font-size: 13px; color: #999; cursor: pointer;
                        user-select: none; }
.toggle-switch { position: relative; width: 40px; height: 20px;
                 flex-shrink: 0; }
.toggle-switch input { opacity: 0; width: 0; height: 0; }
.toggle-slider { position: absolute; cursor: pointer; top: 0; left: 0;
                 right: 0; bottom: 0; background: #555;
                 border-radius: 10px; transition: 0.2s; }
.toggle-slider:before { position: absolute; content: ""; height: 14px;
                        width: 14px; left: 3px; bottom: 3px;
                        background: #fff; border-radius: 50%;
                        transition: 0.2s; }
.toggle-switch input:checked + .toggle-slider { background: #007acc; }
.toggle-switch input:checked + .toggle-slider:before {
    transform: translateX(20px); }
.content { flex: 1; display: flex; flex-direction: column;
           overflow: hidden; }
.content-header { padding: 12px 20px; font-size: 13px; color: #999;
                  border-bottom: 1px solid #3c3c3c;
                  background: #1e1e1e; }
.log-viewer { flex: 1; overflow-y: auto; padding: 8px 0;
              font-size: 13px; line-height: 1.6; }
.log-line { padding: 1px 20px; white-space: pre-wrap;
            word-break: break-all; }
.log-line.nowrap { white-space: pre; }
.log-line .v { color: #d4d4d4; }
.log-line .d { color: #4ec9b0; }
.log-line .i { color: #569cd6; }
.log-line .e { color: #f44747; }
.empty-state { display: flex; align-items: center; justify-content: center;
               height: 100%; color: #666; font-size: 14px; }
.loading { display: flex; align-items: center; justify-content: center;
           height: 100%; color: #666; font-size: 14px; }
</style>
</head>
<body>
<div class="sidebar">
  <div class="sidebar-header">日志文件列表</div>
  <div class="file-list" id="fileList">
    <div class="loading">加载中...</div>
  </div>
  <div class="sidebar-footer">
    <label class="toggle-switch">
      <input type="checkbox" id="wrapToggle" checked>
      <span class="toggle-slider"></span>
    </label>
    <label for="wrapToggle">自动换行</label>
  </div>
</div>
<div class="content">
  <div class="content-header" id="contentHeader">请选择日志文件</div>
  <div class="log-viewer" id="logViewer">
    <div class="empty-state">请从左侧选择一个日志文件查看</div>
  </div>
</div>
<script>
const API_BASE = window.location.origin;
const fileList = document.getElementById('fileList');
const logViewer = document.getElementById('logViewer');
const contentHeader = document.getElementById('contentHeader');
const wrapToggle = document.getElementById('wrapToggle');
let currentFile = null;
let currentContent = '';
let pollTimer = null;
let scrollToBottom = true;

function getLevelClass(line) {
  if (line.includes(' [V] ')) return 'v';
  if (line.includes(' [D] ')) return 'd';
  if (line.includes(' [I] ')) return 'i';
  if (line.includes(' [E] ')) return 'e';
  return '';
}

function renderLogLines(text) {
  const lines = text.split('\n');
  const wrapClass = wrapToggle.checked ? '' : 'nowrap';
  return lines.map(line => {
    const cls = getLevelClass(line);
    const escaped = line.replace(/&/g, '&amp;').replace(/</g, '&lt;')
                        .replace(/>/g, '&gt;');
    return `<div class="log-line ${wrapClass}"><span class="${cls}">${escaped}</span></div>`;
  }).join('');
}

async function fetchFileList() {
  try {
    const resp = await fetch(API_BASE + '/logs/');
    const html = await resp.text();
    const parser = new DOMParser();
    const doc = parser.parseFromString(html, 'text/html');
    const links = doc.querySelectorAll('a');
    const logFiles = [];
    links.forEach(a => {
      const href = a.getAttribute('href');
      if (href && href.endsWith('.log')) {
        logFiles.push(href);
      }
    });
    logFiles.sort().reverse();
    return logFiles;
  } catch (e) {
    console.error('获取文件列表失败:', e);
    return [];
  }
}

function renderFileList(files) {
  if (files.length === 0) {
    fileList.innerHTML = '<div class="empty-state">暂无日志文件</div>';
    return;
  }
  fileList.innerHTML = files.map(f => {
    const active = f === currentFile ? ' active' : '';
    return `<div class="file-item${active}" data-file="${f}">${f}</div>`;
  }).join('');

  fileList.querySelectorAll('.file-item').forEach(item => {
    item.addEventListener('click', () => {
      selectFile(item.dataset.file);
    });
  });
}

async function selectFile(filename) {
  currentFile = filename;
  currentContent = '';
  contentHeader.textContent = filename;
  logViewer.innerHTML = '<div class="loading">加载中...</div>';

  try {
    const resp = await fetch(API_BASE + '/logs/' + filename);
    const text = await resp.text();
    currentContent = text;
    logViewer.innerHTML = renderLogLines(text);
    scrollToBottomIfNeeded();
  } catch (e) {
    logViewer.innerHTML = '<div class="empty-state">加载失败</div>';
    console.error('加载日志失败:', e);
  }

  startPolling();
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if (!currentFile) return;
    try {
      const resp = await fetch(API_BASE + '/logs/' + currentFile);
      const text = await resp.text();
      if (text !== currentContent) {
        currentContent = text;
        const wasAtBottom = logViewer.scrollHeight - logViewer.scrollTop
                            - logViewer.clientHeight < 50;
        logViewer.innerHTML = renderLogLines(text);
        if (wasAtBottom || scrollToBottom) {
          logViewer.scrollTop = logViewer.scrollHeight;
        }
      }
    } catch (e) {}
  }, 1000);
}

function scrollToBottomIfNeeded() {
  logViewer.scrollTop = logViewer.scrollHeight;
}

logViewer.addEventListener('scroll', () => {
  scrollToBottom = logViewer.scrollHeight - logViewer.scrollTop
                   - logViewer.clientHeight < 50;
});

wrapToggle.addEventListener('change', () => {
  if (currentContent) {
    logViewer.innerHTML = renderLogLines(currentContent);
    if (scrollToBottom) {
      logViewer.scrollTop = logViewer.scrollHeight;
    }
  }
});

(async function init() {
  const files = await fetchFileList();
  renderFileList(files);
  if (files.length > 0) {
    selectFile(files[0]);
  }
  setInterval(async () => {
    const files = await fetchFileList();
    renderFileList(files);
  }, 3000);
})();
</script>
</body>
</html>
```

- [ ] **Step 2: 提交**

```bash
git add static/index.html
git commit -m "feat: add log viewer HTML page with sidebar and real-time refresh"
```

---

### Task 8: 更新 .gitignore 并验证

**Files:**
- Modify: `.gitignore`

- [ ] **Step 1: 更新 `.gitignore`，添加 logs 目录**

在 `.gitignore` 末尾追加：

```
# Project logs
logs/
```

- [ ] **Step 2: 验证项目结构**

```bash
ls -la
ls -la src/
ls -la static/
```

- [ ] **Step 3: 提交**

```bash
git add .gitignore
git commit -m "chore: add logs/ to gitignore"
```

---

### Task 9: 端到端验证

- [ ] **Step 1: 启动服务**

```bash
python gateway.py gpt
```

预期输出：
```
[I] 网关已启动 - 监听端口: 6868, 转发目标: http://api.openai.com
[I] 日志查看页面已启动: http://localhost:6767
[I] 服务已启动，按 Ctrl+C 停止
```

- [ ] **Step 2: 验证日志查看页面**

浏览器打开 `http://localhost:6767`，确认：
- 左侧显示日志文件列表
- 点击文件可查看内容
- 自动换行开关工作正常

- [ ] **Step 3: 验证网关转发**

```bash
curl -X POST http://localhost:6868/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer test" \
  -d '{"model":"gpt-4","messages":[{"role":"user","content":"hello"}]}'
```

确认：
- 控制台输出带颜色的日志
- `logs/` 目录下生成日志文件，内容不含颜色代码
- 日志文件内容格式正确

- [ ] **Step 4: 验证错误处理**

```bash
python gateway.py nonexistent
```

预期输出错误提示，列出可用的 name 列表。

- [ ] **Step 5: 验证 Ctrl+C 停止**

按 Ctrl+C，确认服务正常停止。

---
