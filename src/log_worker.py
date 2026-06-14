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
                    f"Request Body: {body}"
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
                if parsed:
                    for category, content in parsed:
                        self._write_log(
                            timestamp, LogLevel.VERBOSE,
                            f"{category}: {content}"
                        )
                else:
                    self._write_log(
                        timestamp, LogLevel.DEBUG,
                        f"Response Body: {body}"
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
