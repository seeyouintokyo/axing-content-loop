"""口播环节测试：DeepSeek 调用、引擎选择、提词器稿清理与落盘。"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.adapters import AdapterContext
from app import videoscript
from app.adapters import script as script_mod
from app.adapters.cli_runner import call_deepseek
from app.config import resolve_script_engine


class _FakeResp:
    """模拟 DeepSeek 流式返回：把一个完整结果拆成 SSE 行。"""

    def __init__(self, payload: dict) -> None:
        choice = payload["choices"][0]
        content = choice["message"]["content"]
        chunks = [{"choices": [{"delta": {"reasoning_content": choice["message"].get("reasoning_content", "")}}]}]
        chunks += [{"choices": [{"delta": {"content": c}}]} for c in [content[: len(content) // 2], content[len(content) // 2 :]]]
        chunks.append({"choices": [{"delta": {}, "finish_reason": choice["finish_reason"]}]})
        self._lines = [f"data: {json.dumps(c, ensure_ascii=False)}\n".encode() for c in chunks] + [b"data: [DONE]\n"]

    def __iter__(self):  # noqa: ANN204
        return iter(self._lines)

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _payload(content: str, finish: str = "stop") -> dict:
    return {
        "choices": [
            {
                "message": {"content": content, "reasoning_content": "推理过程不该出现"},
                "finish_reason": finish,
            }
        ]
    }


class TestDeepSeek(unittest.TestCase):
    def test_returns_content_and_sends_auth(self) -> None:
        seen: dict = {}

        def fake_urlopen(req, timeout=0):  # noqa: ANN001
            seen["auth"] = req.get_header("Authorization")
            seen["body"] = json.loads(req.data.decode("utf-8"))
            seen["url"] = req.full_url
            return _FakeResp(_payload("正文"))

        env = {"DEEPSEEK_API_KEY": "sk-test", "DEEPSEEK_MODEL": "deepseek-v4-pro"}
        with mock.patch.dict(os.environ, env), mock.patch(
            "app.adapters.cli_runner.urllib.request.urlopen", fake_urlopen
        ):
            out = call_deepseek("写稿", system="规则")
        self.assertEqual(out, "正文")
        self.assertEqual(seen["auth"], "Bearer sk-test")
        self.assertEqual(seen["body"]["model"], "deepseek-v4-pro")
        self.assertEqual(seen["body"]["messages"][0], {"role": "system", "content": "规则"})
        self.assertTrue(seen["url"].endswith("/chat/completions"))

    def test_retries_when_connection_drops(self) -> None:
        import http.client

        calls = {"n": 0}

        def flaky(req, timeout=0):  # noqa: ANN001
            calls["n"] += 1
            if calls["n"] == 1:
                raise http.client.IncompleteRead(b"x" * 4083)
            return _FakeResp(_payload("第二次成功"))

        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}), \
            mock.patch("app.adapters.cli_runner.urllib.request.urlopen", flaky), \
            mock.patch("app.adapters.cli_runner.time.sleep"):
            self.assertEqual(call_deepseek("写稿"), "第二次成功")
        self.assertEqual(calls["n"], 2)

    def test_truncated_output_raises(self) -> None:
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}), mock.patch(
            "app.adapters.cli_runner.urllib.request.urlopen",
            lambda req, timeout=0: _FakeResp(_payload("半截", finish="length")),
        ):
            with self.assertRaises(RuntimeError):
                call_deepseek("写稿")

    def test_missing_key_raises(self) -> None:
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
            with self.assertRaises(RuntimeError):
                call_deepseek("写稿")


class TestScriptEngine(unittest.TestCase):
    def test_resolve_order(self) -> None:
        """口播 / 课程 / 核对跟着全局“写作用谁”走；SCRIPT_WRITER 可以单独指定。"""
        base = {"SCRIPT_WRITER": "", "DEFAULT_WRITER": "", "GEMINI_API_KEY": "", "DEEPSEEK_API_KEY": ""}
        with mock.patch.dict(os.environ, {**base, "SCRIPT_WRITER": "claude", "DEEPSEEK_API_KEY": "k"}):
            self.assertEqual(resolve_script_engine("codex"), "claude")
        with mock.patch.dict(os.environ, {**base, "DEFAULT_WRITER": "gemini", "DEEPSEEK_API_KEY": "k"}):
            self.assertEqual(resolve_script_engine("codex"), "gemini")  # 全局选了谁就用谁
        with mock.patch.dict(os.environ, {**base, "GEMINI_API_KEY": "g", "DEEPSEEK_API_KEY": "k"}):
            self.assertEqual(resolve_script_engine(), "gemini")  # 没选时 Gemini 优先
        with mock.patch.dict(os.environ, {**base, "DEEPSEEK_API_KEY": "k"}):
            self.assertEqual(resolve_script_engine(), "deepseek")
        with mock.patch.dict(os.environ, base):
            self.assertEqual(resolve_script_engine("codex"), "codex")


SAMPLE = {
    "type": "工具教程",
    "one_line": "一条命令排好公众号",
    "segments": [
        {"name": "钩子", "rows": [
            {"line": "**我只敲了一条命令**", "shot": "人-全屏", "material": "", "source": ""},
            {"line": "关注👸号的都在问", "shot": "巨字", "material": "上屏：一条命令", "source": "母稿"},
        ]},
        {"name": "第一步", "rows": [
            {"line": "先打开终端，", "shot": "人-小头像", "material": "录：打开终端", "source": ""},
            {"line": "输入命令就行", "shot": "不存在的类型", "material": "", "source": ""},
        ]},
        {"name": "空段", "rows": [{"line": "  ", "shot": "人-全屏"}]},
        {"name": "署名", "rows": [{"line": "OK，我是阿星。", "shot": "人-全屏"}]},
    ],
    "missing": ["终端录屏"],
}


class TestVideoScript(unittest.TestCase):
    def test_teleprompter_joins_lines_into_paragraphs(self) -> None:
        data = videoscript.normalize_script(SAMPLE)
        self.assertEqual(len(data["segments"]), 3)  # 空段被丢掉
        self.assertEqual(data["segments"][1]["rows"][1]["shot"], "不存在的类型")
        text = videoscript.render_spoken(data)
        self.assertEqual(
            text,
            "我只敲了一条命令，关注公众号的都在问。\n\n先打开终端，输入命令就行。\n\nOK，我是阿星。\n",
        )

    def test_teleprompter_has_screen_cues(self) -> None:
        """阿星常用的提词器格式：〔录屏操作〕一行，下面是要念的话；模型写了 action 优先用 action。"""
        data = videoscript.normalize_script(SAMPLE)
        tele = videoscript.render_teleprompter(data, "标题", "DeepSeek")
        self.assertTrue(tele.startswith("标题 · 录屏提词器（DeepSeek 写）\n〔〕里是录屏操作，不用念。"))
        self.assertIn("〔录：打开终端〕\n先打开终端，输入命令就行。", tele)
        data["segments"][1]["action"] = "点「终端」图标"
        self.assertIn("〔点「终端」图标〕\n先打开终端", videoscript.render_teleprompter(data))
        self.assertNotIn("〔", videoscript.render_spoken(data))

    def test_table_and_teleprompter_match_word_for_word(self) -> None:
        data = videoscript.normalize_script(SAMPLE)
        table = videoscript.render_edit_table(data, "标题")
        tele = videoscript.render_spoken(data)
        spoken = [ln.split("|")[3].strip() for ln in table.splitlines() if ln.startswith("| ") and "–" in ln]
        joined = re.sub(r"[\s，。,]", "", "".join(spoken)).replace("👸号", "公众号")
        self.assertEqual(joined, re.sub(r"[\s，。,]", "", tele))
        self.assertIn("| 巨字 | 上屏：一条命令 | 母稿 |", table)
        self.assertIn("- [ ] 终端录屏", table)

    def test_extract_json_from_fenced_output(self) -> None:
        raw = "好的：\n```json\n" + json.dumps(SAMPLE, ensure_ascii=False) + "\n```"
        self.assertEqual(videoscript.extract_json_object(raw)["type"], "工具教程")

    def test_article_adapter_writes_both_versions(self) -> None:
        captured: dict = {}

        def fake_llm(prompt, engine, system="", timeout=0, json_mode=False, effort=""):  # noqa: ANN001
            captured.update(prompt=prompt, engine=engine, system=system, json_mode=json_mode)
            return json.dumps(SAMPLE, ensure_ascii=False)

        with tempfile.TemporaryDirectory(prefix="axing-script-") as tmp:
            out_dir = Path(tmp)
            (out_dir / "文章母稿.md").write_text("# 标题\n\n母稿正文", encoding="utf-8")
            skill = out_dir / "SKILL.md"
            skill.write_text("阿星视频脚本规则X", encoding="utf-8")
            ctx = AdapterContext(
                run={"title": "标题", "writer": "codex"},
                output_dir=out_dir,
                assets_dir=out_dir / "_资源",
            )
            with mock.patch.dict(os.environ, {"SCRIPT_WRITER": "", "DEFAULT_WRITER": "", "GEMINI_API_KEY": "", "DEEPSEEK_API_KEY": "k"}), \
                mock.patch.object(videoscript, "call_llm", fake_llm), \
                mock.patch.object(videoscript, "FORMAT_RULES_FILE", skill):
                res = script_mod.ScriptAdapter().run(ctx)
            tele = (out_dir / "短视频脚本_提词器.txt").read_text(encoding="utf-8")
            table = (out_dir / "短视频脚本_剪辑版.md").read_text(encoding="utf-8")

        self.assertEqual(captured["engine"], "deepseek")
        self.assertTrue(captured["json_mode"])
        self.assertIn("阿星视频脚本规则X", captured["system"])
        self.assertIn("母稿正文", captured["prompt"])
        self.assertTrue(tele.startswith("标题 · 录屏提词器"))
        self.assertIn("\n我只敲了一条命令，关注公众号的都在问。", tele)
        self.assertIn("| 画面类型 |", table)
        art = res["artifacts"]
        self.assertEqual(art["script_file"], "短视频脚本_提词器.txt")
        self.assertEqual(art["script_table_file"], "短视频脚本_剪辑版.md")
        self.assertEqual(art["script_missing"], ["终端录屏"])


if __name__ == "__main__":
    unittest.main()
