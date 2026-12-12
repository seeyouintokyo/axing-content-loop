"""独立适配器：公众号排版（调用 axing-layout.mjs，正文放根目录，预览页归入 _资源/）。"""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from ..config import ASSETS_SUBDIR, LAYOUT_CLI
from . import AdapterContext, BaseAdapter
from .media import sanitize_missing_images


class LayoutAdapter(BaseAdapter):
    """公众号排版适配器：默认「大气 + 阿星」。"""

    name = "layout"
    stage = "layout"
    kind = "downstream"
    label = "公众号排版"
    order = 30

    def is_available(self) -> dict[str, Any]:
        return {"ok": LAYOUT_CLI.exists(), "path": str(LAYOUT_CLI)}

    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        if not LAYOUT_CLI.exists():
            raise RuntimeError(f"未找到外部排版脚本：{LAYOUT_CLI}")

        draft_path = ctx.output_dir / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("缺少 文章母稿.md，无法执行排版")

        # 排版前最后一道防裂图保险：清理指向不存在本地文件的假图路径
        raw_md = draft_path.read_text(encoding="utf-8")
        cleaned_md, broken_refs = sanitize_missing_images(raw_md, ctx.output_dir)
        if broken_refs:
            draft_path.write_text(cleaned_md, encoding="utf-8")

        out_html = ctx.output_dir / "公众号排版.html"
        raw_preview = ctx.output_dir / "公众号排版_换风格_预览.html"
        cmd = [
            "node",
            str(LAYOUT_CLI),
            str(draft_path),
            "-o",
            str(out_html),
            "--preview",
        ]
        res = subprocess.run(cmd, text=True, capture_output=True, timeout=120)
        log_text = (res.stdout + "\n" + res.stderr).strip()

        if not out_html.exists():
            raise RuntimeError(f"axing-layout 未产出 HTML（exit {res.returncode}）：{log_text[-400:]}")

        # 按文章项目目录规范，把辅助预览页移入 _资源/，根目录保持干净中文主交付物
        preview_rel = ""
        if raw_preview.exists():
            ctx.assets_dir.mkdir(parents=True, exist_ok=True)
            dest_preview = ctx.assets_dir / raw_preview.name
            shutil.move(str(raw_preview), str(dest_preview))
            preview_rel = f"{ASSETS_SUBDIR}/{dest_preview.name}"

        return {
            "state": "done",
            "artifacts": {
                "layout_html": out_html.name,
                "layout_preview": preview_rel,
                "layout_log": log_text,
            },
            "log": f"排版完成：{out_html.name}（预览页：{preview_rel or '无'}）",
        }
