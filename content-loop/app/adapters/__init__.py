"""独立适配器插件体系：自动发现 app/adapters/*.py，加能力只加文件不改旧代码。"""

from __future__ import annotations

import importlib
import pkgutil
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AdapterContext:
    """传递给适配器的标准只读/输出上下文。"""

    run: dict[str, Any]
    output_dir: Path
    assets_dir: Path
    options: dict[str, Any] = field(default_factory=dict)


class BaseAdapter(ABC):
    """所有内容生产能力适配器的统一协议。"""

    name: str = ""          # 唯一标识，如 radar / writer / layout / cover / script
    stage: str = ""         # 对应的流水线状态灯名
    kind: str = "downstream"  # radar | draft | downstream
    label: str = ""         # 中文展示名
    order: int = 100        # 展示与执行顺序

    def is_available(self) -> dict[str, Any]:
        """健康检查信息，子类可覆盖。"""
        return {"ok": True}

    @abstractmethod
    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        """执行该能力并返回结构化结果（含 artifacts / state / log）。"""


class AdapterRegistry:
    """自动发现并管理所有独立适配器。"""

    def __init__(self) -> None:
        self._adapters: dict[str, BaseAdapter] = {}
        self._discovered = False

    def register(self, adapter: BaseAdapter) -> None:
        if not adapter.name:
            raise ValueError(f"适配器 {type(adapter).__name__} 缺少 name")
        self._adapters[adapter.name] = adapter

    def discover(self) -> None:
        """扫描 app/adapters/ 目录，自动加载并注册全部 BaseAdapter 子类。"""
        if self._discovered:
            return
        pkg_path = Path(__file__).resolve().parent
        for mod_info in pkgutil.iter_modules([str(pkg_path)]):
            if mod_info.name.startswith("_") or mod_info.name == "cli_runner":
                continue
            importlib.import_module(f"{__name__}.{mod_info.name}")

        for cls in BaseAdapter.__subclasses__():
            if cls.name and cls.name not in self._adapters:
                self.register(cls())
        self._discovered = True

    def get(self, name: str) -> BaseAdapter:
        self.discover()
        if name not in self._adapters:
            raise KeyError(f"未注册的适配器：{name}")
        return self._adapters[name]

    def by_stage(self, stage: str) -> BaseAdapter:
        self.discover()
        for ad in self._adapters.values():
            if ad.stage == stage:
                return ad
        raise KeyError(f"未找到阶段 {stage} 对应的适配器")

    def list_by_kind(self, kind: str) -> list[BaseAdapter]:
        self.discover()
        items = [a for a in self._adapters.values() if a.kind == kind]
        return sorted(items, key=lambda a: (a.order, a.name))

    def list_all(self) -> list[BaseAdapter]:
        self.discover()
        return sorted(self._adapters.values(), key=lambda a: (a.order, a.name))


registry = AdapterRegistry()
