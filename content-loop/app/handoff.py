"""剪辑交接包：录完、素材收齐后，让 AI 最快上手剪辑。

不调模型，纯代码拼：读口播结构化脚本（.<前缀>.json）、原片和素材文件夹，生成 `剪辑交接.md`：
1. 一键剪辑提示词：整段粘进 Claude Code / Codex，按 axing-video-package 开剪。
2. 开录前提示词：按 recording-prep 准备录屏画面（还没录时用）。
3. 素材核对：原片在不在、素材文件夹里有什么、脚本要的素材还缺什么。
4. 切画面节点：脚本里不是“人-全屏”的行，按时间排好。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import CODE_ROOT, PACKAGE_SKILL_DIR, STARVIDEO_MAKE_DIR
from .videoscript import CHARS_PER_SECOND, count_spoken_chars, render_spoken

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
HANDOFF_FILE = "剪辑交接.md"


def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024  # type: ignore[assignment]
    return f"{n}B"


def list_materials(folder: Path, limit: int = 120) -> list[dict[str, Any]]:
    """列出素材文件夹里的文件（跳过隐藏文件），按相对路径排序。"""
    if not folder.exists() or not folder.is_dir():
        return []
    items = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(folder).parts):
            items.append({"rel": str(p.relative_to(folder)), "size": _human_size(p.stat().st_size)})
            if len(items) >= limit:
                break
    return items


def next_make_dir_name(short_name: str, make_dir: Path = STARVIDEO_MAKE_DIR) -> str:
    """建议的 starvideo/制作/ 工作目录名：现有最大编号 + 1。"""
    nums = [
        int(m.group(1))
        for p in (make_dir.iterdir() if make_dir.exists() else [])
        if (m := re.match(r"^(\d{2})", p.name))
    ]
    short = re.sub(r"[\\/:*?\"<>|\s]+", "", short_name)[:16] or "新视频"
    return f"{(max(nums) + 1 if nums else 1):02d}-{short}"


def _cut_points(data: dict[str, Any]) -> list[str]:
    rows, cum = [], 0
    for seg in data["segments"]:
        for row in seg["rows"]:
            start = round(cum / CHARS_PER_SECOND)
            cum += count_spoken_chars(row["line"])
            if row["shot"] != "人-全屏":
                material = f"：{row['material']}" if row["material"] else ""
                rows.append(f"- 约 {start} 秒 · {row['shot']}{material}（“{row['line']}”）")
    return rows


def build_handoff(
    script_dir: Path,
    prefix: str,
    title: str,
    raw_video: str = "",
    materials_dir: str = "",
    platform: str = "视频号/抖音",
    short_name: str = "",
) -> dict[str, Any]:
    """生成 剪辑交接.md，返回文件名和核对结果。"""
    json_path = script_dir / f".{prefix}.json"
    if not json_path.exists():
        raise RuntimeError("这条口播没有结构化脚本（旧版生成的），请先点「重跑口播」再生成交接包")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    table = script_dir / f"{prefix}_剪辑版.md"
    tele = script_dir / f"{prefix}_提词器.txt"
    total = count_spoken_chars(render_spoken(data))
    seconds = round(total / CHARS_PER_SECOND)

    raw = Path(raw_video).expanduser() if raw_video.strip() else None
    mats = Path(materials_dir).expanduser() if materials_dir.strip() else None
    raw_ok = bool(raw and raw.is_file())
    material_items = list_materials(mats) if mats else []
    videos_in_mats = [m for m in material_items if Path(m["rel"]).suffix.lower() in VIDEO_EXTS]
    work_dir = next_make_dir_name(short_name or title)
    try:
        work_rel = STARVIDEO_MAKE_DIR.relative_to(CODE_ROOT)
    except ValueError:
        work_rel = STARVIDEO_MAKE_DIR

    warnings = []
    if not raw:
        warnings.append("还没填原片路径")
    elif not raw_ok:
        warnings.append(f"原片不存在：{raw}")
    if mats and not mats.is_dir():
        warnings.append(f"素材文件夹不存在：{mats}")
    elif mats and not material_items:
        warnings.append("素材文件夹是空的")

    missing = data.get("missing") or []
    missing_line = "；".join(missing) if missing else "无"
    edit_prompt = f"""请用 axing-video-package 这个 skill 包装一条口播（skill 在 {PACKAGE_SKILL_DIR}，先读 SKILL.md）。

- 原片：{raw if raw else "【待填：原片路径】"}
- 素材文件夹：{mats if mats else "【待填：素材文件夹】"}
- 剪辑版脚本：{table}（每行标了画面类型和素材，按它定切画面的节点）
- 提词器原稿：{tele}（〔〕里是录屏操作；判断重说、口误以正文为准；字幕按我实际说的校）
- 平台：{platform}；稿子约 {total} 字，按每秒 6 字约 {seconds} 秒，加速后以实际为准
- 工作目录：{work_rel}/{work_dir}/

按 SKILL.md 的流程从转写开始。转写完先把“口播说到了、素材里没有画面”的段落加粗列给我，写清在第几秒、建议补录什么，再往下做。
脚本里标了要用、我还没确认有的素材：{missing_line}。
每个标“确认”的步骤先给我看。最后按 SKILL.md 的完整交付：成片、3–4 个标题（标推荐）、小红书正文、封面标题和封面提示词。"""

    prep_prompt = f"""请用 recording-prep 这个 skill 帮我准备录屏（在 starvideo/skills/recording-prep）。
口播已经写好，不要改写：{tele}
剪辑版脚本（画面类型和素材列）：{table}
按口播顺序做 P1、P2… 的 HTML 画面和带 P 标记的新提词器，另交一份剪辑清单，标清实拍素材和 HTML 画面、已具备和待录制。"""

    lines = [
        f"# 剪辑交接：{title}",
        "",
        f"- **生成时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- **口播**：{total} 字，约 {seconds} 秒（{platform}）",
        f"- **原片**：{raw or '未填'}{'（✓ 找到）' if raw_ok else ''}",
        f"- **素材文件夹**：{mats or '未填'}（{len(material_items)}{'+（只列前 120 个）' if len(material_items) >= 120 else ''} 个文件，其中视频 {len(videos_in_mats)} 个）",
        "",
    ]
    if warnings:
        lines += ["> ⚠️ " + "；".join(warnings), ""]
    lines += [
        "## 1. 一键剪辑提示词（录完、素材收齐后，整段粘进 Claude Code / Codex）",
        "",
        "```text",
        edit_prompt,
        "```",
        "",
        "## 2. 开录前提示词（还没录时用：先把录屏画面和带 P 标记的提词器备好）",
        "",
        "```text",
        prep_prompt,
        "```",
        "",
        "## 3. 脚本要的素材还缺什么",
        "",
        *([f"- [ ] {m}" for m in missing] or ["- 脚本没有列缺失素材"]),
        "",
        "## 4. 切画面节点（不是人-全屏的行）",
        "",
        *(_cut_points(data) or ["- 全程人-全屏"]),
        "",
        "## 5. 素材文件夹里现有的文件",
        "",
        *([f"- `{m['rel']}`（{m['size']}）" for m in material_items] or ["- （未填或为空）"]),
        "",
    ]
    out = script_dir / HANDOFF_FILE
    out.write_text("\n".join(lines), encoding="utf-8")
    return {
        "handoff_file": out.name,
        "edit_prompt": edit_prompt,
        "prep_prompt": prep_prompt,
        "warnings": warnings,
        "materials": len(material_items),
        "work_dir": f"{work_rel}/{work_dir}",
    }
