"""独立适配器：文章母稿 → 录屏口播脚本，两版同出。

- `短视频脚本_剪辑版.md`：按字幕行的表格（秒数 / 画面类型 / 素材 / 来源），给剪辑用。
- `短视频脚本_提词器.txt`：同一批字幕行连成自然段，直接贴进提词器念。
- 引擎：配了 DEEPSEEK_API_KEY 默认 DeepSeek；.env 的 SCRIPT_WRITER 可改成 codex / claude。
- 规则：axing-video-script/SKILL.md（只读）。
"""

from __future__ import annotations

from typing import Any

from ..config import VIDEO_SCRIPT_SKILL_FILE, resolve_script_engine
from ..videoscript import ScriptBrief, generate_video_script
from . import AdapterContext, BaseAdapter

SCRIPT_PREFIX = "短视频脚本"
TELEPROMPTER_FILE = f"{SCRIPT_PREFIX}_提词器.txt"
TABLE_FILE = f"{SCRIPT_PREFIX}_剪辑版.md"
TARGET_SECONDS = 90


def build_article_brief(title: str, article_md: str) -> ScriptBrief:
    """文章母稿改录屏口播的任务说明。"""
    return ScriptBrief(
        title=title,
        source_label="文章母稿",
        source_text=article_md,
        shooting="阿星对着提词器念，画面以操作录屏为主，人像在角落；哪里切人像全屏、哪里上巨字或对比画面，你来定。",
        structure_hint="不套固定结构，按资料内容自己决定怎么讲最抓人。",
        target_seconds=TARGET_SECONDS,
    )


class ScriptAdapter(BaseAdapter):
    """录屏口播适配器：剪辑版 + 提词器版。"""

    name = "script"
    stage = "script"
    kind = "downstream"
    label = "90秒口播"
    order = 50

    def is_available(self) -> dict[str, Any]:
        return {
            "ok": True,
            "skill": str(VIDEO_SCRIPT_SKILL_FILE),
            "skill_exists": VIDEO_SCRIPT_SKILL_FILE.exists(),
        }

    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        draft_path = ctx.output_dir / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("缺少 文章母稿.md，无法派生口播脚本")
        title = str(ctx.run.get("title", ""))
        engine = resolve_script_engine(str(ctx.run.get("writer", "")))
        res = generate_video_script(
            build_article_brief(title, draft_path.read_text(encoding="utf-8")),
            engine=engine,
            out_dir=ctx.output_dir,
            prefix=SCRIPT_PREFIX,
        )
        return {
            "state": "done",
            "artifacts": {
                "script_file": res["teleprompter_file"],
                "script_table_file": res["table_file"],
                "script_engine": res["engine"],
                "script_chars": res["chars"],
                "script_seconds": res["seconds"],
                "script_missing": res["missing"],
            },
            "log": (
                f"口播两版完成：{res['table_file']} + {res['teleprompter_file']}"
                f"（{res['engine']} · {res['chars']} 字 · 约 {res['seconds']} 秒"
                f" · 缺素材 {len(res['missing'])} 项）"
            ),
        }
