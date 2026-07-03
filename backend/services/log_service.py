"""Small, UI-friendly log dispatcher for editor operations."""

from PySide6.QtCore import QObject, Signal


class LogService(QObject):
    log_emitted = Signal(str, str)
    _instance = None

    @classmethod
    def instance(cls) -> "LogService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _write(self, level: str, message: str) -> None:
        self.log_emitted.emit(level, message)
        try:
            print(f"[{level.upper()}] {message}")
        except UnicodeEncodeError:
            print(f"[{level.upper()}] {message.encode('ascii', errors='replace').decode()}")

    def info(self, message: str) -> None:
        self._write("info", message)

    def warning(self, message: str) -> None:
        self._write("warning", message)

    def error(self, message: str) -> None:
        self._write("error", message)

    def success(self, message: str) -> None:
        self._write("success", message)
