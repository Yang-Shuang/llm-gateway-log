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
