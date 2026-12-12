"""独立通知通道：通用 Webhook（配置 GENERIC_WEBHOOK_URL 自动启用，兼容企微/钉钉/Slack 中转）。"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

from . import BaseChannel, NotifyMessage


class GenericWebhookChannel(BaseChannel):
    """通用 JSON Webhook 通道。"""

    name = "webhook"
    label = "通用Webhook"
    order = 30

    def is_configured(self) -> bool:
        return bool(os.environ.get("GENERIC_WEBHOOK_URL", "").strip())

    def send(self, msg: NotifyMessage) -> dict[str, Any]:
        url = os.environ.get("GENERIC_WEBHOOK_URL", "").strip()
        if not url:
            return {"skipped": True}

        body = {
            "event": msg.event,
            "title": msg.title,
            "body": msg.body,
            "run_id": msg.run_id,
            "action_url": msg.action_url,
            "level": msg.level,
            "meta": msg.meta,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return {"delivered": True, "status": resp.status}
