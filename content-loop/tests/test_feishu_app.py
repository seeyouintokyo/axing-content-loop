"""飞书拍板交互逻辑测试（不连飞书，用假的流水线和发送函数）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.channels.feishu_app import ApprovalBot, BindingStore, draft_summary, review_card


class FakeStore:
    def __init__(self, runs: dict[str, dict[str, Any]]) -> None:
        self.runs = runs

    def list_runs(self) -> list[dict[str, Any]]:
        return list(self.runs.values())

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.runs.get(run_id)


class FakePipeline:
    def __init__(self, runs: dict[str, dict[str, Any]]) -> None:
        self.store = FakeStore(runs)
        self.calls: list[tuple[str, str, str]] = []

    def approve_and_fanout(self, run_id: str) -> None:
        self.calls.append(("approve", run_id, ""))
        self.store.runs[run_id]["status"] = "publishing"

    def reject_and_redraft(self, run_id: str, feedback: str) -> None:
        self.calls.append(("reject", run_id, feedback))
        self.store.runs[run_id]["status"] = "drafting"


class TestFeishuApproval(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        out = tmp / "run-a"
        out.mkdir()
        (out / "文章母稿.md").write_text("# 标题\n\n先说结论：能在手机上拍板。\n\n第二段。\n", encoding="utf-8")
        self.runs = {
            "run-a": {"id": "run-a", "title": "标题", "status": "waiting_approval", "output_dir": str(out)},
        }
        self.pipe = FakePipeline(self.runs)
        self.sent: list[tuple[str, str]] = []
        self.bindings = BindingStore(tmp / "feishu.json")
        self.bot = ApprovalBot(
            send_text=lambda chat, text: self.sent.append((chat, text)),
            bindings=self.bindings,
            pipeline_getter=lambda: self.pipe,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_bind_then_only_owner_can_approve(self) -> None:
        self.assertIn("绑定", self.bot.on_text("ou_me", "oc_1", "p2p", "你好"))
        self.assertIn("已绑定", self.bot.on_text("ou_me", "oc_1", "p2p", "绑定"))
        kind, _ = self.bot.on_action("ou_stranger", {"action": "approve", "run_id": "run-a"})
        self.assertEqual(kind, "error")
        self.assertEqual(self.pipe.calls, [])
        self.assertEqual(self.bot.on_text("ou_stranger", "oc_2", "p2p", "通过"), "")
        kind, _ = self.bot.on_action("ou_me", {"action": "approve", "run_id": "run-a"})
        self.assertEqual(kind, "success")
        self.assertEqual(self.pipe.calls, [("approve", "run-a", "")])
        # 重复点通过不会再派发一次
        kind, _ = self.bot.on_action("ou_me", {"action": "approve", "run_id": "run-a"})
        self.assertEqual(len(self.pipe.calls), 1)

    def test_reply_to_card_rejects_with_feedback(self) -> None:
        self.bindings.bind("ou_me", "oc_1")
        self.bindings.remember_card("om_card", "run-a")
        reply = self.bot.on_text("ou_me", "oc_1", "p2p", "开头再短一点", parent_id="om_card")
        self.assertIn("已打回", reply)
        self.assertEqual(self.pipe.calls, [("reject", "run-a", "开头再短一点")])

    def test_text_command_when_single_waiting(self) -> None:
        self.bindings.bind("ou_me", "oc_1")
        self.assertIn("已通过", self.bot.on_text("ou_me", "oc_1", "p2p", "通过"))
        self.assertEqual(self.pipe.calls, [("approve", "run-a", "")])

    def test_fulltext_and_card(self) -> None:
        self.bindings.bind("ou_me", "oc_1")
        kind, _ = self.bot.on_action("ou_me", {"action": "fulltext", "run_id": "run-a"})
        self.assertEqual(kind, "success")
        self.assertEqual(self.sent[0][0], "oc_1")
        self.assertIn("先说结论", self.sent[0][1])
        summary = draft_summary(self.runs["run-a"])
        self.assertTrue(summary.startswith("先说结论"))
        card = review_card(self.runs["run-a"], summary)
        values = [b["value"]["action"] for b in card["elements"][1]["actions"]]
        self.assertEqual(values, ["approve", "fulltext"])


if __name__ == "__main__":
    unittest.main()
