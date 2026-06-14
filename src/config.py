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
