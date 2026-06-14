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
