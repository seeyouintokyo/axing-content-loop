"""架构核心测试：事件溯源重放、重启续跑、独立适配器注册、防死循环深度保护、文章项目目录规范。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from app.adapters import AdapterContext, registry
from app.adapters.cover import CoverAdapter
from app.adapters.layout import LayoutAdapter
from app.adapters.media import sanitize_missing_images
from app.adapters.radar import parse_rss_or_atom
from app.adapters.writer import write_task_brief
from app.channels import channels
from app.config import ASSETS_SUBDIR, LAYOUT_CLI, MAX_AUTO_RESUMES, MAX_TRIGGER_DEPTH
from app.delivery import build_delivery_manifest
from app.pipeline import ContentPipeline, LoopDepthError
from app.scheduler import RadarScheduler
from app.store import EventSourcedStore, slugify_zh


class TestArchitectureAndDelivery(unittest.TestCase):
    """验证对齐 agent-autoloop 与 starwrite 文章项目目录规范后的全部核心能力。"""

    def test_slugify_zh(self) -> None:
        self.assertEqual(slugify_zh("我用 AI 做了个工具！/测试"), "我用AI做了个工具测试")
        self.assertEqual(slugify_zh("   "), "未命名选题")

    def test_sanitize_missing_images(self) -> None:
        """验证不存在的本地假图路径会被拦截为待补文字，真实存在的 _资源/ 图片保留。"""
        with tempfile.TemporaryDirectory(prefix="axing-img-check-") as tmp:
            out_dir = Path(tmp)
            assets = out_dir / ASSETS_SUBDIR
            assets.mkdir()
            (assets / "新闻配图-01.jpg").write_bytes(b"fake-jpg-bytes")

            md = (
                "![真新闻图｜图源：新浪](_资源/新闻配图-01.jpg)\n\n"
                "![编造的图｜图源：待补](img/cover-banner.jpg)\n"
            )
            cleaned, removed = sanitize_missing_images(md, out_dir)
            self.assertEqual(removed, ["img/cover-banner.jpg"])
            self.assertIn("![真新闻图｜图源：新浪](_资源/新闻配图-01.jpg)", cleaned)
            self.assertIn("[[待补配图：编造的图｜图源：待补]]", cleaned)
            self.assertNotIn("img/cover-banner.jpg", cleaned)

    def test_adapter_registry_autodiscovery(self) -> None:
        registry.discover()
        names = {ad.name for ad in registry.list_all()}
        self.assertTrue({"radar", "media", "writer", "layout", "cover", "script"}.issubset(names))
        downstream_names = {ad.name for ad in registry.list_by_kind("downstream")}
        self.assertEqual(downstream_names, {"layout", "cover", "script", "xhs"})

    def test_channels_and_scheduler(self) -> None:
        """验证通知通道自动发现，以及每日定时雷达同一天只触发一次。"""
        channels.discover()
        ch_names = {c.name for c in channels.list_all()}
        self.assertTrue({"desktop", "feishu", "webhook"}.issubset(ch_names))

        fired: list[list[str]] = []
        with tempfile.TemporaryDirectory(prefix="axing-sched-") as tmp:
            sched = RadarScheduler(
                trigger_fn=lambda srcs: fired.append(srcs),
                state_file=Path(tmp) / "scheduler.json",
            )
            sched.update_config(enabled=True, time_str="09:00", sources=["hn", "github"])
            # 08:59 不触发
            self.assertFalse(sched.check_once(datetime(2026, 11, 24, 8, 59)))
            # 09:00 触发一次
            self.assertTrue(sched.check_once(datetime(2026, 11, 24, 9, 0)))
            # 同一天 09:30 不重复触发
            self.assertFalse(sched.check_once(datetime(2026, 11, 24, 9, 30)))
            # 第二天 09:05 再次触发
            self.assertTrue(sched.check_once(datetime(2026, 11, 25, 9, 5)))
            self.assertEqual(len(fired), 2)

    def test_parse_rss_and_atom(self) -> None:
        rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><item>
          <title>AI Tool Demo</title>
          <link>https://example.com/1</link>
          <description>&lt;p&gt;Hello world&lt;/p&gt;</description>
        </item></channel></rss>"""
        items = parse_rss_or_atom(rss, "测试源", limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "rss:测试源")
        self.assertEqual(items[0]["title"], "AI Tool Demo")
        self.assertEqual(items[0]["snippet"], "Hello world")

    def test_event_sourcing_replay_and_restart_resume_gate(self) -> None:
        """验证追加式事件日志、重启后无损恢复挂起态，以及触发层数上限熔断。"""
        with tempfile.TemporaryDirectory(prefix="axing-events-test-") as tmp:
            tmp_dir = Path(tmp)
            events_file = tmp_dir / "events.jsonl"
            radar_file = tmp_dir / "radar.json"
            out_dir = tmp_dir / "outputs" / "20261124_测试文章"
            out_dir.mkdir(parents=True)
            (out_dir / ASSETS_SUBDIR).mkdir()
            (out_dir / "文章母稿.md").write_text("# 测试\n\n先说结论：能重启恢复。\n", encoding="utf-8")

            # 第 1 个进程生命周期：建单 -> 写完初稿 -> 挂起等拍板
            store1 = EventSourcedStore(events_file=events_file, radar_file=radar_file)
            store1.append_event(
                "run-1",
                "run.created",
                {
                    "title": "测试重启续跑",
                    "topic": {"title": "测试重启续跑"},
                    "writer": "codex",
                    "style_mode": "biscuit",
                    "output_dir": str(out_dir),
                    "downstream_stages": ["layout", "cover", "script"],
                },
                depth=0,
            )
            store1.append_event("run-1", "stage.started", {"stage": "draft"}, depth=1)
            store1.append_event(
                "run-1",
                "stage.succeeded",
                {"stage": "draft", "state": "done", "artifacts": {"draft_file": "文章母稿.md"}},
                depth=1,
            )
            store1.append_event("run-1", "review.requested", {}, depth=1)

            # 模拟服务完全重启：全新实例只从 events.jsonl 重放状态
            store2 = EventSourcedStore(events_file=events_file, radar_file=radar_file)
            restored = store2.get_run("run-1")
            self.assertIsNotNone(restored)
            assert restored is not None
            self.assertEqual(restored["status"], "waiting_approval")
            self.assertEqual(restored["stages"]["review"], "waiting")

            # 挂起等待拍板的任务重启后不会擅自推进（零进程占用）
            pipe2 = ContentPipeline(store2)
            resumed = pipe2.resume_incomplete_runs()
            self.assertEqual(resumed, [])

            # 验证防死循环深度保护
            with self.assertRaises(LoopDepthError):
                pipe2._guard_depth("run-1", "draft", MAX_TRIGGER_DEPTH + 1)
            after_guard = store2.get_run("run-1")
            assert after_guard is not None
            self.assertEqual(after_guard["status"], "loop_guarded")

    def _make_run(self, tmp_dir: Path) -> tuple[EventSourcedStore, ContentPipeline]:
        out_dir = tmp_dir / "outputs" / "run"
        (out_dir / ASSETS_SUBDIR).mkdir(parents=True)
        (out_dir / "文章母稿.md").write_text("# 测试\n", encoding="utf-8")
        st = EventSourcedStore(events_file=tmp_dir / "events.jsonl", radar_file=tmp_dir / "radar.json")
        st.append_event(
            "run-1",
            "run.created",
            {"title": "t", "topic": {"title": "t"}, "output_dir": str(out_dir),
             "downstream_stages": ["layout", "cover", "script"]},
            depth=0,
        )
        pipe = ContentPipeline(st)
        # 不真的调用写作 / 下游适配器
        pipe._dispatch_draft = lambda run_id, feedback="", depth=1: None  # type: ignore[method-assign]
        pipe._dispatch_downstream_batch = lambda run_id, adapters, options, depth: None  # type: ignore[method-assign]
        return st, pipe

    def test_human_actions_do_not_trip_loop_guard(self) -> None:
        """人工打回 / 通过 / 重试再多次，也不会被防死循环熔断。"""
        registry.discover()
        with tempfile.TemporaryDirectory(prefix="axing-depth-") as tmp:
            st, pipe = self._make_run(Path(tmp))
            st.append_event("run-1", "review.requested", {}, depth=1)
            for _ in range(MAX_TRIGGER_DEPTH * 2):
                pipe.reject_and_redraft("run-1", feedback="再改改")
            pipe.approve_and_fanout("run-1")
            for _ in range(MAX_TRIGGER_DEPTH * 2):
                pipe.retry_downstream("run-1", "cover")
            run = st.get_run("run-1")
            assert run is not None
            self.assertNotEqual(run["status"], "loop_guarded")
            self.assertLessEqual(run["depth"], 1)

    def test_auto_resume_is_capped(self) -> None:
        """重启后自动续跑最多 MAX_AUTO_RESUMES 次，之后停下等人处理。"""
        with tempfile.TemporaryDirectory(prefix="axing-resume-") as tmp:
            st, pipe = self._make_run(Path(tmp))
            st.append_event("run-1", "stage.started", {"stage": "draft"}, depth=1)
            resumed_times = sum(len(pipe.resume_incomplete_runs()) for _ in range(MAX_AUTO_RESUMES + 2))
            self.assertEqual(resumed_times, MAX_AUTO_RESUMES)
            run = st.get_run("run-1")
            assert run is not None
            self.assertEqual(run["status"], "loop_guarded")

    def test_admin_token_compare(self) -> None:
        from app.server import token_matches

        self.assertTrue(token_matches("s3cret", "s3cret"))
        self.assertFalse(token_matches("wrong", "s3cret"))
        self.assertFalse(token_matches("", "s3cret"))

    def test_starwrite_project_layout_and_manifest_rules(self) -> None:
        """验证文章项目目录规范：中文平铺 + _资源/ + 交付清单无绝对路径/Key。"""
        if not LAYOUT_CLI.exists():
            self.skipTest(f"本机没有外部排版仓：{LAYOUT_CLI}")
        with tempfile.TemporaryDirectory(prefix="axing-project-test-") as tmp:
            out_dir = Path(tmp) / "20261124_示例文章项目"
            assets_dir = out_dir / ASSETS_SUBDIR
            out_dir.mkdir(parents=True)
            assets_dir.mkdir(parents=True)

            run = {
                "id": "20261124_示例文章项目",
                "title": "测试标题：文章项目目录规范",
                "topic": {"title": "测试标题", "one_liner": "验证中文平铺与 _资源/ 隔离"},
                "writer": "codex",
                "style_mode": "biscuit",
                "created_at": "2026-11-24 00:30:00",
                "updated_at": "2026-11-24 00:31:00",
                "output_dir": str(out_dir),
                "stages": {
                    "radar": "done",
                    "draft": "done",
                    "review": "approved",
                    "layout": "done",
                    "cover": "dry_run",
                    "script": "done",
                },
                "cover_lines": {
                    "line1": "本地内容总控台",
                    "line2": "重启不丢进度",
                    "line3": "事件日志加独立适配器",
                },
                "artifacts": {},
                "errors": {},
            }

            write_task_brief(out_dir, run)
            (out_dir / "文章母稿.md").write_text(
                "# 测试标题：文章项目目录规范\n\n"
                "先说结论：把辅助资源收进 `_资源/`，根目录只留面向人的中文主文件。\n\n"
                "1、事件日志让状态可重放。\n\n"
                "2、独立适配器让扩能力不用改旧代码。\n",
                encoding="utf-8",
            )

            ctx = AdapterContext(
                run=run,
                output_dir=out_dir,
                assets_dir=assets_dir,
                options={"force_dry_run": True},
            )
            layout_res = LayoutAdapter().run(ctx)
            cover_res = CoverAdapter().run(ctx)

            # 根目录中文主文件存在
            self.assertTrue((out_dir / "任务说明.md").exists())
            self.assertTrue((out_dir / "文章母稿.md").exists())
            self.assertTrue((out_dir / "公众号排版.html").exists())
            self.assertTrue((out_dir / "封面_提示词.md").exists())

            # 辅助预览页已归入 _资源/，根目录不留杂项
            self.assertFalse((out_dir / "公众号排版_换风格_预览.html").exists())
            self.assertTrue((assets_dir / "公众号排版_换风格_预览.html").exists())
            self.assertEqual(layout_res["artifacts"]["layout_preview"], f"{ASSETS_SUBDIR}/公众号排版_换风格_预览.html")
            # 没有生图 Key：两种尺寸的提示词分开写；本机能跑 Chrome 时还会出两张 SVG 版封面
            self.assertTrue((out_dir / "封面_提示词_公众号.md").exists())
            self.assertTrue((out_dir / "封面_提示词_小红书.md").exists())
            self.assertIn(cover_res["state"], ("dry_run", "done"))
            if cover_res["state"] == "done":
                self.assertEqual(cover_res["cover_mode"], "svg")
                self.assertEqual(cover_res["artifacts"]["cover_images"], ["封面_公众号_SVG版.png", "封面_小红书_SVG版.png"])
                self.assertTrue(all((out_dir / n).exists() for n in cover_res["artifacts"]["cover_images"]))

            (out_dir / "短视频脚本.md").write_text("# 90秒口播脚本\n\n**【拍错了】** 略\n**【可以保留】** 略\n", encoding="utf-8")
            run["artifacts"].update(layout_res["artifacts"])
            manifest = build_delivery_manifest(run)
            text = manifest.read_text(encoding="utf-8")

            # 交付清单符合规范：有中文产物名，不含本地绝对路径
            self.assertIn("任务说明.md", text)
            self.assertIn("文章母稿.md", text)
            self.assertIn("公众号排版.html", text)
            self.assertIn("短视频脚本.md", text)
            self.assertNotIn(str(out_dir), text)



class TestNoRealNotifyInTests(unittest.TestCase):
    def test_broadcast_is_muted_under_tests(self) -> None:
        from app.channels import NotifyMessage

        self.assertEqual(channels.broadcast(NotifyMessage(event="t", title="t", body="t"), async_send=False), [])

if __name__ == "__main__":
    unittest.main()
