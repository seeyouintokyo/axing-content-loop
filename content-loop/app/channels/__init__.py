"""通知与拍板通道插件体系（对齐 agent-autoloop 通道扩展方向：加新通道只加文件不改旧代码）。"""

from __future__ import annotations

import importlib
import os
import pkgutil
import sys
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _muted() -> bool:
    """测试环境（unittest / pytest）或设了 AXING_NO_NOTIFY=1 时不往外发通知。"""
    return bool(os.environ.get("AXING_NO_NOTIFY")) or "unittest.runner" in sys.modules or "_pytest" in sys.modules


@dataclass
class NotifyMessage:
    """发往各通道的统一通知卡片结构。"""

    event: str          # review_waiting | run_completed | run_error | radar_ready | test
    title: str
    body: str
    run_id: str = ""
    action_url: str = ""
    level: str = "info"  # info | warn | ok | error
    meta: dict[str, Any] = field(default_factory=dict)


class BaseChannel(ABC):
    """所有通知通道（桌面通知 / 飞书 / 钉钉 / 企微 / Webhook）的统一基类。"""

    name: str = ""
    label: str = ""
    order: int = 100

    @abstractmethod
    def is_configured(self) -> bool:
        """当前通道是否已配置可用。"""

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "configured": self.is_configured(),
        }

    @abstractmethod
    def send(self, msg: NotifyMessage) -> dict[str, Any]:
        """发送一条通知，返回发送结果。"""


class ChannelRegistry:
    """自动发现并管理 app/channels/*.py 下的全部通道插件。"""

    def __init__(self) -> None:
        self._channels: dict[str, BaseChannel] = {}
        self._discovered = False

    def register(self, ch: BaseChannel) -> None:
        if not ch.name:
            raise ValueError(f"通道 {type(ch).__name__} 缺少 name")
        self._channels[ch.name] = ch

    def discover(self) -> None:
        if self._discovered:
            return
        pkg_path = Path(__file__).resolve().parent
        for mod_info in pkgutil.iter_modules([str(pkg_path)]):
            if mod_info.name.startswith("_"):
                continue
            importlib.import_module(f"{__name__}.{mod_info.name}")
        for cls in BaseChannel.__subclasses__():
            if cls.name and cls.name not in self._channels:
                self.register(cls())
        self._discovered = True

    def list_all(self) -> list[BaseChannel]:
        self.discover()
        return sorted(self._channels.values(), key=lambda c: (c.order, c.name))

    def broadcast(self, msg: NotifyMessage, async_send: bool = True) -> list[dict[str, Any]]:
        """向所有已配置的通道发送通知（单通道失败不影响主流程）。

        跑自动测试时一律不发：测试会故意触发熔断等报错，不能发到阿星真实的飞书 / 桌面。
        """
        if _muted():
            return []
        self.discover()
        targets = [c for c in self.list_all() if c.is_configured()]
        if not targets:
            return []

        def _do_send() -> list[dict[str, Any]]:
            results: list[dict[str, Any]] = []
            for ch in targets:
                try:
                    res = ch.send(msg)
                    results.append({"channel": ch.name, "ok": True, **res})
                except Exception as e:  # noqa: BLE001
                    results.append({"channel": ch.name, "ok": False, "error": str(e)})
            return results

        if async_send:
            threading.Thread(target=_do_send, daemon=True).start()
            return [{"channel": c.name, "queued": True} for c in targets]
        return _do_send()


channels = ChannelRegistry()
