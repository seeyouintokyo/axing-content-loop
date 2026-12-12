"""独立通知通道：飞书自定义机器人交互卡片（配置 FEISHU_WEBHOOK_URL 自动启用）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.request
from typing import Any

from . import BaseChannel, NotifyMessage


def _feishu_sign(secret: str, timestamp: int) -> str:
    """飞书自定义机器人签名校验算法。"""
    string_to_sign = f"{timestamp}\n{secret}".encode("utf-8")
    hmac_code = hmac.new(string_to_sign, digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


class FeishuChannel(BaseChannel):
    """飞书机器人卡片通知通道（支持初稿拍板提醒与交付完成播报）。"""

    name = "feishu"
    label = "飞书机器人"
    order = 20

    def is_configured(self) -> bool:
        return bool(os.environ.get("FEISHU_WEBHOOK_URL", "").strip())

    def send(self, msg: NotifyMessage) -> dict[str, Any]:
        url = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
        if not url:
            return {"skipped": True}

        template_color = {
            "warn": "orange",
            "ok": "green",
            "error": "red",
            "info": "blue",
        }.get(msg.level, "blue")

        elements: list[dict[str, Any]] = [
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": msg.body},
            }
        ]
        # 本机地址在手机上打不开，就不放按钮了（手机拍板用 feishu_app 通道）
        is_local = any(h in msg.action_url for h in ("127.0.0.1", "localhost", "0.0.0.0"))
        if msg.action_url and not is_local:
            elements.append(
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "打开本地总控台查看 / 拍板"},
                            "type": "primary",
                            "url": msg.action_url,
                        }
                    ],
                }
            )

        payload: dict[str, Any] = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "template": template_color,
                    "title": {"tag": "plain_text", "content": f"阿星内容总控台 · {msg.title}"},
                },
                "elements": elements,
            },
        }
        secret = os.environ.get("FEISHU_WEBHOOK_SECRET", "").strip()
        if secret:
            ts = int(time.time())
            payload["timestamp"] = str(ts)
            payload["sign"] = _feishu_sign(secret, ts)

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", "ignore")
            data = json.loads(raw) if raw else {}
        if data.get("code", 0) not in (0, None):
            raise RuntimeError(f"飞书返回错误：{data.get('msg') or raw[:120]}")
        return {"delivered": True, "response": data}
