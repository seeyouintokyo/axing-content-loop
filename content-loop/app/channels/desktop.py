"""独立通知通道：macOS 原生桌面通知（零配置默认可用，写完初稿自动弹窗提醒拍板）。"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from typing import Any

from . import BaseChannel, NotifyMessage


class DesktopChannel(BaseChannel):
    """macOS 系统通知中心通道。"""

    name = "desktop"
    label = "桌面通知"
    order = 10

    def is_configured(self) -> bool:
        disabled = os.environ.get("CONTENT_LOOP_DISABLE_DESKTOP_NOTIFY", "").lower() in ("1", "true", "yes")
        return (not disabled) and platform.system() == "Darwin" and bool(shutil.which("osascript"))

    def send(self, msg: NotifyMessage) -> dict[str, Any]:
        if not self.is_configured():
            return {"skipped": True}

        def _esc(s: str) -> str:
            return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")[:180]

        script = (
            f'display notification "{_esc(msg.body)}" '
            f'with title "阿星内容总控台" subtitle "{_esc(msg.title)}"'
        )
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            raise RuntimeError((res.stderr or "osascript 执行失败").strip()[:160])
        return {"delivered": True}
