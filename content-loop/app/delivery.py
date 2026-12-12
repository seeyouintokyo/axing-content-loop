"""文章项目交付清单生成（对齐 starwrite 文章项目目录规范：纯中文平铺、不泄露绝对路径与密钥）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .adapters import registry
from .config import ASSETS_SUBDIR


def _stage_cn(state: str) -> str:
    return {
        "done": "已完成",
        "approved": "已拍板通过",
        "dry_run": "未配置 Key（已走 --dry-run 出提示词）",
        "waiting": "挂起等待拍板",
        "running": "执行中",
        "error": "执行失败",
        "rejected": "已打回重写",
        "idle": "未执行",
    }.get(state, state)


def build_delivery_manifest(run: dict[str, Any]) -> Path:
    """在文章项目根目录写入唯一交付入口 交付清单.md。

    规范要求：
    - 只列中文文件名、类别、状态和说明，不依赖本地绝对路径，不写入任何 Key / Secret。
    - 未执行或未配置的模块也要列出并写清状态。
    - 主交付文件平铺在文章项目根目录，工具辅助资源统一放在 `_资源/`。
    """
    out_dir = Path(run["output_dir"])
    stages = run.get("stages") or {}
    art = run.get("artifacts") or {}
    errors = run.get("errors") or {}

    root_files = sorted(
        [p for p in out_dir.iterdir() if p.is_file() and not p.name.startswith(".")],
        key=lambda p: p.name,
    )
    assets_dir = out_dir / ASSETS_SUBDIR
    asset_files = (
        sorted(
            [p for p in assets_dir.iterdir() if p.is_file() and not p.name.startswith(".")],
            key=lambda p: p.name,
        )
        if assets_dir.exists()
        else []
    )

    cover_files = [f.name for f in root_files if f.name.startswith("封面_")]
    cover_col = "、".join(f"`{n}`" for n in cover_files) if cover_files else "（未生成）"

    rows = [
        (
            "任务与母稿",
            "`任务说明.md`、`文章母稿.md`",
            f"{_stage_cn(stages.get('draft', 'idle'))}；唯一内容母稿，其余分发产物均由此派生",
        ),
        (
            "人工拍板",
            "拍板记录（见事件日志）",
            _stage_cn(stages.get("review", "idle")),
        ),
        (
            "公众号排版",
            "`公众号排版.html`" + (f"（预览页在 `{ASSETS_SUBDIR}/`）" if art.get("layout_preview") else ""),
            f"{_stage_cn(stages.get('layout', 'idle'))}；axing-layout 默认（大气 + 阿星）",
        ),
        (
            "双端封面",
            cover_col,
            _stage_cn(stages.get("cover", "idle")),
        ),
        (
            "短视频口播",
            "、".join(
                f"`{n}`"
                for n in (art.get("script_table_file"), art.get("script_file") or "短视频脚本.md")
                if n
            ),
            f"{_stage_cn(stages.get('script', 'idle'))}；剪辑版（带画面标注）+ 提词器版（纯文字直接念）"
            + (f"（{art['script_engine']}）" if art.get("script_engine") else ""),
        ),
        (
            "小绿书文案",
            "`小绿书文案.md`",
            f"{_stage_cn(stages.get('xhs', 'idle'))}；饼干哥哥小绿书风格，可直接发微信图片笔记（绿书）"
            + (f"（{art['xhs_engine']}）" if art.get("xhs_engine") else ""),
        ),
    ]

    # 动态纳入后续通过新增适配器扩展出来的能力，无需修改本文件
    builtin = {"layout", "cover", "script", "xhs"}
    for ad in registry.list_by_kind("downstream"):
        if ad.stage in builtin:
            continue
        rows.append((ad.label or ad.name, f"{ad.name} 产物", _stage_cn(stages.get(ad.stage, "idle"))))

    cl = run.get("cover_lines") or {}
    lines = [
        f"# 交付清单：{run.get('title', '')}",
        "",
        f"- **任务编号**：`{run.get('id', '')}`",
        f"- **更新时间**：{run.get('updated_at', '')}",
        f"- **写作引擎**：`{run.get('writer', 'codex')}`（文风：`{run.get('style_mode', 'biscuit')}`）",
        "",
        "## 产物总览",
        "",
        "| 类别 | 产物 | 状态与说明 |",
        "|---|---|---|",
    ]
    for cat, prod, desc in rows:
        lines.append(f"| {cat} | {prod} | {desc} |")

    lines.extend(
        [
            "",
            "## 封面三行标题",
            "",
            f"- 第一行（深黑）：{cl.get('line1') or '（未设置）'}",
            f"- 第二行（亮红）：{cl.get('line2') or '（未设置）'}",
            f"- 第三行（小字）：{cl.get('line3') or '（未设置）'}",
            "",
            "## 文章项目根目录文件（中文平铺）",
            "",
            "| 文件名 | 大小 |",
            "|---|---|",
        ]
    )
    for f in root_files:
        if f.name == "交付清单.md":
            continue
        lines.append(f"| `{f.name}` | {f.stat().st_size / 1024:.1f} KB |")
    lines.append("| `交付清单.md` | 本文件 |")

    if asset_files:
        lines.extend(
            [
                "",
                f"## 辅助资源目录（`{ASSETS_SUBDIR}/`）",
                "",
                "| 文件名 | 大小 |",
                "|---|---|",
            ]
        )
        for f in asset_files:
            lines.append(f"| `{ASSETS_SUBDIR}/{f.name}` | {f.stat().st_size / 1024:.1f} KB |")

    if errors:
        lines.extend(["", "## 需要注意的异常", ""])
        for stage, err in errors.items():
            lines.append(f"- **{stage}**：{err}")

    manifest_path = out_dir / "交付清单.md"
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_path
