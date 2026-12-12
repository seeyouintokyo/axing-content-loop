"""飞书自建应用通道：手机上拍板（通过 / 打回 / 看全文）。

和 feishu.py（群自定义机器人，只能发通知）不同，这里用飞书「企业自建应用」：
- 发卡片：初稿写好后，机器人私聊发一张带「通过」「看全文」按钮的卡片；
- 收点击：用飞书长连接（WebSocket）接收按钮回调和消息，家里电脑开着就行，不用公网服务器；
- 打回：直接回复那张卡片写一句修改意见，AI 带着意见重写。

需要：
- 环境变量 FEISHU_APP_ID、FEISHU_APP_SECRET（写在 .env，不要提交）；
- pip install lark-oapi（可选依赖，没装就自动停用本通道）；
- 第一次使用时在飞书里私聊机器人发「绑定」，之后只有绑定的这个人能拍板。
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

from ..config import STATE_DIR
from . import BaseChannel, NotifyMessage

BIND_FILE = STATE_DIR / "feishu_app.json"
FULLTEXT_LIMIT = 12000  # 单条文本消息里放多少字的母稿

try:  # 可选依赖
    import lark_oapi as lark  # type: ignore[import-not-found]

    HAS_LARK = True
except Exception:  # noqa: BLE001
    lark = None  # type: ignore[assignment]
    HAS_LARK = False


# ---------------- 绑定信息（谁能拍板、卡片对应哪个任务） ----------------


class BindingStore:
    """把绑定的用户、会话以及「卡片消息 id → run_id」存在 .state/feishu_app.json。"""

    def __init__(self, path: Path = BIND_FILE) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def bind(self, open_id: str, chat_id: str) -> None:
        with self._lock:
            data = self.load()
            data.update({"open_id": open_id, "chat_id": chat_id})
            self._save(data)

    def remember_card(self, message_id: str, run_id: str) -> None:
        with self._lock:
            data = self.load()
            cards = data.setdefault("cards", {})
            cards[message_id] = run_id
            # 只保留最近 200 张卡片
            if len(cards) > 200:
                for k in list(cards)[: len(cards) - 200]:
                    cards.pop(k, None)
            self._save(data)

    def run_for_message(self, message_id: str) -> str:
        return str((self.load().get("cards") or {}).get(message_id) or "")


# ---------------- 卡片 ----------------


def draft_summary(run: dict[str, Any], max_chars: int = 160) -> str:
    """取母稿正文前几段作为卡片摘要。"""
    path = Path(run.get("output_dir") or "") / "文章母稿.md"
    if not path.exists():
        return ""
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    body = [ln for ln in lines if ln and not ln.startswith(("#", "!", "[[", "```"))]
    text = " ".join(body)
    return text[:max_chars] + ("……" if len(text) > max_chars else "")


def review_card(run: dict[str, Any], summary: str) -> dict[str, Any]:
    run_id = run.get("id", "")
    title = run.get("title") or "未命名选题"
    return {
        "config": {"wide_screen_mode": True},
        "header": {"template": "orange", "title": {"tag": "plain_text", "content": "初稿写好了，等你拍板"}},
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": f"**《{title}》**\n{summary or '（没读到摘要）'}"}},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "通过"},
                        "type": "primary",
                        "value": {"action": "approve", "run_id": run_id},
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "看全文"},
                        "type": "default",
                        "value": {"action": "fulltext", "run_id": run_id},
                    },
                ],
            },
            {"tag": "note", "elements": [{"tag": "plain_text", "content": "要打回：直接回复这张卡片，写一句修改意见"}]},
        ],
    }


def notice_card(msg: NotifyMessage) -> dict[str, Any]:
    color = {"warn": "orange", "ok": "green", "error": "red"}.get(msg.level, "blue")
    return {
        "config": {"wide_screen_mode": True},
        "header": {"template": color, "title": {"tag": "plain_text", "content": msg.title}},
        "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": msg.body}}],
    }


# ---------------- 交互逻辑（和飞书 SDK 解耦，便于测试） ----------------


class ApprovalBot:
    """处理按钮点击与文字消息，把它们翻译成流水线动作。"""

    def __init__(
        self,
        send_text: Callable[[str, str], None],
        bindings: BindingStore | None = None,
        pipeline_getter: Callable[[], Any] | None = None,
    ) -> None:
        self.send_text = send_text  # (chat_id, text)
        self.bindings = bindings or BindingStore()
        self._pipeline_getter = pipeline_getter

    @property
    def pipeline(self) -> Any:
        if self._pipeline_getter:
            return self._pipeline_getter()
        from ..pipeline import pipeline  # 延迟导入，避免循环依赖

        return pipeline

    def _is_owner(self, open_id: str) -> bool:
        owner = self.bindings.load().get("open_id")
        return bool(owner) and owner == open_id

    def _waiting_runs(self) -> list[dict[str, Any]]:
        return [r for r in self.pipeline.store.list_runs() if r.get("status") == "waiting_approval"]

    # 按钮点击 → 返回 toast 文案
    def on_action(self, open_id: str, value: dict[str, Any]) -> tuple[str, str]:
        if not self._is_owner(open_id):
            return "error", "只有绑定的作者能拍板。先私聊机器人发「绑定」"
        action = str(value.get("action") or "")
        run_id = str(value.get("run_id") or "")
        run = self.pipeline.store.get_run(run_id)
        if not run:
            return "error", "找不到这个任务"
        if action == "approve":
            if run.get("status") != "waiting_approval":
                return "info", "这篇已经处理过了"
            self.pipeline.approve_and_fanout(run_id)
            return "success", "已通过，排版、封面、口播开跑"
        if action == "fulltext":
            path = Path(run.get("output_dir") or "") / "文章母稿.md"
            if not path.exists():
                return "error", "还没有母稿"
            text = path.read_text(encoding="utf-8")
            if len(text) > FULLTEXT_LIMIT:
                text = text[:FULLTEXT_LIMIT] + "\n\n（太长了，后面请到电脑上看）"
            chat_id = self.bindings.load().get("chat_id", "")
            self.send_text(chat_id, text)
            return "success", "全文已发到聊天里"
        return "error", "不认识的操作"

    # 文字消息 → 回复文案（返回空串表示不回复）
    def on_text(self, open_id: str, chat_id: str, chat_type: str, text: str, parent_id: str = "") -> str:
        text = (text or "").strip()
        data = self.bindings.load()
        if not data.get("open_id"):
            if chat_type == "p2p" and text in ("绑定", "bind"):
                self.bindings.bind(open_id, chat_id)
                return "已绑定。以后初稿写好会私聊发卡片给你，只有你能拍板。"
            return "还没绑定：私聊我发「绑定」两个字。"
        if not self._is_owner(open_id):
            return ""  # 陌生人一律不理

        run_id = self.bindings.run_for_message(parent_id) if parent_id else ""
        cmd = re.match(r"^(通过|打回)\s*[:：]?\s*(.*)$", text, re.S)

        if not run_id:
            waiting = self._waiting_runs()
            if not parent_id and cmd and len(waiting) == 1:
                run_id = waiting[0]["id"]
            elif not parent_id:
                if len(waiting) > 1:
                    return f"现在有 {len(waiting)} 篇在等拍板，请直接回复对应的那张卡片。"
                return "现在没有等拍板的稿子。"
            else:
                return "这条消息没对上任何稿子，请回复初稿卡片。"

        run = self.pipeline.store.get_run(run_id)
        if not run or run.get("status") != "waiting_approval":
            return "这篇已经不在等拍板了。"

        if cmd and cmd.group(1) == "通过" and not cmd.group(2).strip():
            self.pipeline.approve_and_fanout(run_id)
            return "已通过，排版、封面、口播开跑。"
        feedback = cmd.group(2).strip() if cmd else text
        if not feedback:
            return "打回要写一句意见，比如：打回 开头再短一点"
        self.pipeline.reject_and_redraft(run_id, feedback=feedback)
        return f"已打回，AI 正在按「{feedback[:40]}」重写，写好再叫你。"


# ---------------- 通道插件 ----------------


class FeishuAppChannel(BaseChannel):
    name = "feishu_app"
    label = "飞书应用（手机拍板）"
    order = 15

    def __init__(self) -> None:
        self._client: Any = None
        self.bindings = BindingStore()
        self.bot = ApprovalBot(send_text=self._send_text, bindings=self.bindings)
        self._listener_started = False

    # 配置
    @staticmethod
    def _creds() -> tuple[str, str]:
        return os.environ.get("FEISHU_APP_ID", "").strip(), os.environ.get("FEISHU_APP_SECRET", "").strip()

    def is_configured(self) -> bool:
        app_id, secret = self._creds()
        return HAS_LARK and bool(app_id and secret)

    def status(self) -> dict[str, Any]:
        st = super().status()
        app_id, secret = self._creds()
        st["sdk_installed"] = HAS_LARK
        st["bound"] = bool(self.bindings.load().get("open_id"))
        if app_id and secret and not HAS_LARK:
            st["hint"] = "已配置 App ID，但没装 lark-oapi：pip install lark-oapi"
        return st

    @property
    def client(self) -> Any:
        if self._client is None:
            app_id, secret = self._creds()
            self._client = lark.Client.builder().app_id(app_id).app_secret(secret).build()
        return self._client

    # 发送
    def _send(self, chat_id: str, msg_type: str, content: dict[str, Any]) -> str:
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody  # type: ignore

        req = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(chat_id)
                .msg_type(msg_type)
                .content(json.dumps(content, ensure_ascii=False))
                .build()
            )
            .build()
        )
        resp = self.client.im.v1.message.create(req)
        if not resp.success():
            raise RuntimeError(f"飞书发送失败：{resp.code} {resp.msg}")
        return str(resp.data.message_id)

    def _send_text(self, chat_id: str, text: str) -> None:
        if chat_id:
            self._send(chat_id, "text", {"text": text})

    def send(self, msg: NotifyMessage) -> dict[str, Any]:
        chat_id = self.bindings.load().get("chat_id")
        if not chat_id:
            return {"skipped": True, "reason": "还没绑定：私聊机器人发「绑定」"}
        if msg.event == "review_waiting" and msg.run_id:
            from ..store import store

            run = store.get_run(msg.run_id) or {"id": msg.run_id, "title": msg.title}
            message_id = self._send(chat_id, "interactive", review_card(run, draft_summary(run)))
            self.bindings.remember_card(message_id, msg.run_id)
            return {"delivered": True, "message_id": message_id}
        message_id = self._send(chat_id, "interactive", notice_card(msg))
        return {"delivered": True, "message_id": message_id}

    # 接收（长连接）
    def start_listener(self) -> bool:
        """后台线程里开飞书长连接，接收按钮点击和私聊消息。"""
        if self._listener_started or not self.is_configured():
            return False
        self._listener_started = True
        threading.Thread(target=self._listen, name="feishu-ws", daemon=True).start()
        return True

    def _listen(self) -> None:
        import asyncio

        import lark_oapi.ws.client as ws_client  # type: ignore
        from lark_oapi.event.callback.model.p2_card_action_trigger import (  # type: ignore
            P2CardActionTriggerResponse,
        )

        # SDK 在导入时绑定了主线程的事件循环；换到本线程自己的循环里跑
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        ws_client.loop = loop

        def on_card(data: Any) -> Any:
            ev = data.event
            open_id = getattr(ev.operator, "open_id", "") or ""
            value = (ev.action.value if ev.action else None) or {}
            try:
                kind, text = self.bot.on_action(open_id, value)
            except Exception as e:  # noqa: BLE001
                kind, text = "error", f"出错了：{str(e)[:60]}"
            return P2CardActionTriggerResponse({"toast": {"type": kind, "content": text}})

        def on_message(data: Any) -> None:
            ev = data.event
            m = ev.message
            if m.message_type != "text":
                return
            try:
                text = json.loads(m.content or "{}").get("text", "")
            except Exception:  # noqa: BLE001
                return
            text = re.sub(r"@_user_\d+\s*", "", text)
            open_id = getattr(ev.sender.sender_id, "open_id", "") or ""
            reply = self.bot.on_text(open_id, m.chat_id, m.chat_type, text, parent_id=m.parent_id or "")
            if reply:
                try:
                    self._send_text(m.chat_id, reply)
                except Exception:  # noqa: BLE001
                    pass

        handler = (
            lark.EventDispatcherHandler.builder("", "")
            .register_p2_card_action_trigger(on_card)
            .register_p2_im_message_receive_v1(on_message)
            .build()
        )
        app_id, secret = self._creds()
        lark.ws.Client(app_id, secret, event_handler=handler, log_level=lark.LogLevel.WARNING).start()
