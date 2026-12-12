"""内置定时选题雷达调度器（零外部依赖，每天按设定时间自动抓一次公开信号，一天一次不刷屏）。"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .config import STATE_DIR, ensure_dirs

SCHEDULER_FILE = STATE_DIR / "scheduler.json"


class RadarScheduler:
    """每日定时自动抓取选题雷达的轻量后台调度器。"""

    def __init__(
        self,
        trigger_fn: Callable[[list[str]], None],
        state_file: Path = SCHEDULER_FILE,
    ) -> None:
        ensure_dirs()
        self._trigger_fn = trigger_fn
        self._state_file = state_file
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cfg = self._load()

    def _load(self) -> dict[str, Any]:
        env_enabled = os.environ.get("RADAR_CRON_ENABLED", "").lower() in ("1", "true", "yes")
        env_time = os.environ.get("RADAR_CRON_TIME", "09:00").strip()
        default = {
            "enabled": env_enabled,
            "time": env_time if re.match(r"^\d{2}:\d{2}$", env_time) else "09:00",
            "sources": ["hn", "github", "x"],
            "last_run_date": "",
            "last_triggered_at": "",
        }
        if not self._state_file.exists():
            return default
        try:
            saved = json.loads(self._state_file.read_text(encoding="utf-8"))
            default.update(saved)
            return default
        except Exception:
            return default

    def _save(self) -> None:
        tmp = self._state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._state_file)

    def get_config(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._cfg))

    def update_config(
        self,
        enabled: bool | None = None,
        time_str: str | None = None,
        sources: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self._cfg["enabled"] = bool(enabled)
            if time_str is not None:
                t = time_str.strip()
                if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
                    raise ValueError("定时格式必须为 HH:MM（如 09:00）")
                self._cfg["time"] = t
            if sources is not None and sources:
                self._cfg["sources"] = list(sources)
            self._save()
            return json.loads(json.dumps(self._cfg))

    def check_once(self, now: datetime | None = None) -> bool:
        """检查当前时刻是否应触发今日定时抓取；返回 True 表示已触发。"""
        now = now or datetime.now()
        today = now.strftime("%Y-%m-%d")
        hhmm = now.strftime("%H:%M")

        with self._lock:
            if not self._cfg.get("enabled"):
                return False
            if self._cfg.get("last_run_date") == today:
                return False
            target = str(self._cfg.get("time") or "09:00")
            if hhmm < target:
                return False
            sources = list(self._cfg.get("sources") or ["hn", "github", "x"])
            self._cfg["last_run_date"] = today
            self._cfg["last_triggered_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
            self._save()

        self._trigger_fn(sources)
        return True

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def _loop() -> None:
            while not self._stop.wait(30):
                try:
                    self.check_once()
                except Exception:  # noqa: BLE001
                    pass

        self._thread = threading.Thread(target=_loop, daemon=True, name="radar-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
