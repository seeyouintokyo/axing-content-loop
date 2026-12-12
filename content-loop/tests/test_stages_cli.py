"""用户阶段卡、手动待办、命令行认服务。"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from app import cli, stages, today


class TestStages(unittest.TestCase):
    def test_real_stage_file_parses(self) -> None:
        st = stages.list_stages()
        self.assertGreaterEqual(len(st), 5)
        self.assertTrue(all(s["id"].startswith("S") and s["card"] for s in st))
        block = stages.stage_block("S5")
        self.assertIn("决策窗口", block)
        self.assertNotIn("## S1", block)  # 只给选中的那一张卡
        self.assertEqual(stages.stage_block(""), "")
        with self.assertRaises(KeyError):
            stages.stage_block("S99")


class TestManualTodo(unittest.TestCase):
    def test_add_and_show(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(today, "TODAY_STATE", root / "today.json"), \
                mock.patch.object(today, "STATE_DIR", root), \
                mock.patch.object(today, "load_projects", return_value=[]):
                today.add_manual("录工作台口播", scripts=["a/b_提词器.txt"], source="outputs/x")
                t = today.build_today(date(2026, 12, 3))
                self.assertEqual(t["picks"][0]["text"], "录工作台口播")
                self.assertEqual(t["picks"][0]["scripts"], ["a/b_提词器.txt"])
                today.mark_done(t["picks"][0]["id"])
                self.assertTrue(today.build_today(date(2026, 12, 3))["items"][0]["done"])
                with self.assertRaises(ValueError):
                    today.add_manual("  ")


class _Resp:
    def __init__(self, body: dict) -> None:
        self.body = json.dumps(body).encode()

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *a: object) -> None:
        return None


class TestServerDetection(unittest.TestCase):
    def test_ignores_other_apps_with_health(self) -> None:
        """本机别的服务也会回 {"ok": true}，不能把请求发给它。"""
        def fake(url, timeout=0):  # noqa: ANN001
            if ":8787/" in url:
                return _Resp({"ok": True})  # 别的 node 服务
            if ":8788/" in url:
                return _Resp({"ok": True, "adapters": [], "default_writer": "deepseek"})
            raise OSError("refused")

        with mock.patch("urllib.request.urlopen", fake), mock.patch("app.config.DEFAULT_PORT", 8787):
            self.assertEqual(cli._server(), "http://127.0.0.1:8788")


if __name__ == "__main__":
    unittest.main()


class TestCoverPrompts(unittest.TestCase):
    def test_split_into_two_single_image_prompts_with_refs(self) -> None:
        from app.adapters import AdapterContext
        from app.adapters import cover

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "_资源").mkdir()
            (out / "_资源" / "界面.png").write_bytes(b"png")
            me = out / "me.jpg"
            me.write_bytes(b"jpg")
            ctx = AdapterContext(run={"topic": {"attachments": [{"rel_path": "_资源/界面.png"}]}},
                                 output_dir=out, assets_dir=out / "_资源")
            with mock.patch.dict("os.environ", {"COVER_PORTRAIT": str(me), "COVER_REFS": ""}):
                portrait, refs = cover.cover_references(ctx)
            self.assertEqual(portrait, me)
            self.assertEqual(refs, [out / "_资源" / "界面.png"])
            stdout = "===== wechat / 1536x640 =====\n公众号提示词正文\n\n===== xhs / 1024x1536 =====\n小红书提示词正文\n"
            files = cover.write_split_prompts(out, stdout, portrait, refs)
            self.assertEqual([f.name for f in files], ["封面_提示词_公众号.md", "封面_提示词_小红书.md"])
            wechat = files[0].read_text(encoding="utf-8")
            self.assertIn("只出这一张图", wechat)
            self.assertIn("公众号提示词正文", wechat)
            self.assertNotIn("小红书提示词正文", wechat)
            self.assertIn(str(me), wechat)
            self.assertIn("界面.png", wechat)
            # 没配人像时要明确提醒，不能让模型自己编一张脸
            no_me = cover.write_split_prompts(out, stdout, None, [])[1].read_text(encoding="utf-8")
            self.assertIn("还没配", no_me)


class TestSettings(unittest.TestCase):
    def test_save_masks_and_allowlist(self) -> None:
        from app import settings

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("# COVER_API_KEY=\nDEFAULT_WRITER=codex\n", encoding="utf-8")
            with mock.patch.object(settings, "ENV_FILE", env_file), \
                mock.patch.dict("os.environ", {"COVER_API_KEY": "", "DEFAULT_WRITER": "codex"}):
                changed = settings.save_settings({"COVER_API_KEY": "sk-abcd1234", "DEFAULT_WRITER": "deepseek"})
                self.assertEqual(set(changed), {"生图 Key", "写作用谁（全局）"})
                text = env_file.read_text(encoding="utf-8")
                self.assertIn("COVER_API_KEY=sk-abcd1234", text)
                self.assertIn("DEFAULT_WRITER=deepseek", text)
                self.assertNotIn("# COVER_API_KEY=", text)  # 原来那行被替换，不是重复追加
                shown = {s["env"]: s for s in settings.get_settings()}
                self.assertEqual(shown["COVER_API_KEY"]["value"], "已配置 · …1234")  # 不回显完整 Key
                self.assertEqual(settings.save_settings({"COVER_API_KEY": ""}), [])  # 留空 = 不改
                with self.assertRaises(ValueError):
                    settings.save_settings({"PATH": "/tmp"})  # 白名单外不让写
                with self.assertRaises(ValueError):
                    settings.save_settings({"DEFAULT_WRITER": "chatgpt-web"})


class TestArticleFactCheck(unittest.TestCase):
    def test_check_article_parses_and_survives_errors(self) -> None:
        from app import factcheck

        seen = {}

        def fake(prompt, engine, **kw):  # noqa: ANN001
            seen["prompt"], seen["effort"] = prompt, kw.get("effort")
            return json.dumps({"issues": [{"quote": "有个朋友", "problem": "素材里没有"}, {"x": 1}]}, ensure_ascii=False)

        with mock.patch.object(factcheck, "call_llm", fake):
            issues = factcheck.check_article("# 标题\n有个朋友说……", {"one_liner": "素材原文"}, engine="deepseek")
        self.assertEqual(issues, [{"quote": "有个朋友", "problem": "素材里没有"}])
        self.assertIn("素材原文", seen["prompt"])
        self.assertEqual(seen["effort"], "high")
        with mock.patch.object(factcheck, "call_llm", side_effect=RuntimeError("断网")):
            self.assertIn("没跑成", factcheck.check_article("x", {}, engine="deepseek")[0]["problem"])
        md = factcheck.render_issues_md("标题", issues, "DeepSeek")
        self.assertIn("- [ ] “有个朋友”：素材里没有", md)


class TestRealUiCover(unittest.TestCase):
    def test_prompt_swaps_abstract_card_for_real_ui(self) -> None:
        from app import realui_cover

        base = "【产品展示区】白色卡片。卡片内部不得出现任何文字或字母，只用两三个浅灰色圆角色块、几条浅灰横线和一个亮红色圆角按钮示意界面结构。【人物】右下"
        out = realui_cover.real_ui_prompt(base)
        self.assertNotIn("只用两三个浅灰色圆角色块", out)
        self.assertIn("参考截图里的真实界面", out)
        self.assertIn("【人物】右下", out)  # 其他版式要求不动
        self.assertIn("参考截图", realui_cover.real_ui_prompt("没有那句的提示词"))  # 找不到那句就追加

    def test_svg_puts_tall_screenshot_in_phone_frame(self) -> None:
        from PIL import Image

        from app import svgcover

        with tempfile.TemporaryDirectory() as tmp:
            shot = Path(tmp) / "phone.png"
            Image.new("RGB", (430, 860), "black").save(shot)
            svg = svgcover.build_svg("小红书", {"line1": "甲", "line2": "乙", "line3": "丙"}, None, False, shot)
            self.assertIn('clipPath id="screen"', svg)  # 手机框
            wide = Path(tmp) / "wide.png"
            Image.new("RGB", (1600, 900), "white").save(wide)
            svg2 = svgcover.build_svg("公众号", {"line1": "甲", "line2": "乙", "line3": "丙"}, None, False, wide)
            self.assertNotIn('clipPath id="screen"', svg2)  # 横图还是放卡片
