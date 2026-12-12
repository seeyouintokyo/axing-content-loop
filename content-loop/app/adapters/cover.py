"""独立适配器：双端封面（调用 viral-cover-skill/scripts/cover.py，无 Key 时自动 --dry-run）。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..config import COVER_SCRIPT, has_cover_api_key
from . import AdapterContext, BaseAdapter
from ..config import engine_label
from .cli_runner import call_local_cli


def extract_cover_lines(article_md: str, title: str, writer: str = "codex") -> dict[str, str]:
    """从文章母稿提炼 viral-cover 所需的 3 行封面大字和卡片形态。"""
    prompt = f"""请根据下面这篇中文公众号文章，为爆款封面提炼三行海报大字（给 viral-cover-skill 用）。

文章标题：{title}

文章正文（节选）：
{article_md[:3200]}

严格只输出一个 JSON 对象，不要有任何多余解释：
{{
  "line1": "第一行深黑短句（4~9个字，抛场景或对象）",
  "line2": "第二行亮红冲击核心（4~8个字，放数字/反差/结果）",
  "line3": "第三行深黑补充小字（5~11个字，给承诺或行动感）",
  "ui_shape": "从 AI 聊天对话框 / 代码编辑器 / SaaS 后台 / 课程页 中选一个最贴合的",
  "brand": "阿星"
}}
"""
    raw = call_local_cli(prompt=prompt, writer=writer, timeout=120)
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if fence:
        text = fence.group(1)
    else:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e != -1 and e > s:
            text = text[s : e + 1]
    data = json.loads(text)
    return {
        "line1": str(data.get("line1") or title[:8]).strip(),
        "line2": str(data.get("line2") or "实测真能用").strip(),
        "line3": str(data.get("line3") or "看完直接抄作业").strip(),
        "ui_shape": str(data.get("ui_shape") or "AI 聊天对话框").strip(),
        "brand": str(data.get("brand") or "阿星").strip(),
    }


SIZE_NAMES = {"wechat": ("公众号", "2.35:1 超宽横版"), "xhs": ("小红书", "3:4 竖版"), "bili": ("B站", "4:3")}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def explain_cover_error(err: str) -> str:
    """把生图接口的报错翻译成人话，告诉阿星该去哪改。"""
    model = os.environ.get("COVER_IMAGE_MODEL", "").strip() or "gpt-image-2"
    group = re.search(r"under group ([^(|]+)", err)
    if "No available channel" in err:
        return (f"生图 Key 所在的分组{('「' + group.group(1).strip() + '」') if group else ''}没有 {model} 这个模型的通道。"
                "去生图服务商后台换一个带生图模型的分组，或在「设置」里把生图模型改成这个分组有的模型")
    if "Invalid token" in err or "401" in err:
        return "生图 Key 无效或过期，去「设置」里换一个"
    if "no access to model" in err:
        return f"这个 Key 没有 {model} 的权限"
    return "生图接口报错：" + err[-200:]


def cover_references(ctx: AdapterContext) -> tuple[Path | None, list[Path]]:
    """人像：.env 的 COVER_PORTRAIT；界面参考：这篇文章自带的截图（最多 2 张）+ .env 的 COVER_REFS（逗号分隔）。"""
    raw = os.environ.get("COVER_PORTRAIT", "").strip()
    portrait = Path(raw).expanduser() if raw else None
    if portrait and not portrait.is_file():
        portrait = None
    refs: list[Path] = []
    for att in (ctx.run.get("topic") or {}).get("attachments") or []:
        p = ctx.output_dir / att["rel_path"]
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
            refs.append(p)
    for item in os.environ.get("COVER_REFS", "").split(","):
        p = Path(item.strip()).expanduser()
        if item.strip() and p.is_file():
            refs.append(p)
    return portrait, refs[:2]


def write_split_prompts(out_dir: Path, stdout: str, portrait: Path | None, refs: list[Path]) -> list[Path]:
    """把 dry-run 的两段提示词拆成两个文件，每个只管一张图，避免生图模型把两种尺寸拼进一张。"""
    files = []
    parts = re.split(r"^===== (\w+) / (\S+) =====\s*$", stdout, flags=re.M)
    for i in range(1, len(parts) - 2, 3):
        fmt, size, body = parts[i], parts[i + 1], parts[i + 2].strip()
        name, ratio = SIZE_NAMES.get(fmt, (fmt, size))
        ref_lines = [f"- 人像（照着画这个人的脸和发型）：`{portrait}`" if portrait
                     else "- 人像：**还没配**。在 `.env` 写 `COVER_PORTRAIT=你的正面半身照路径`；手动出图时请上传你本人的照片，不然模型会自己编一张脸"]
        ref_lines += [f"- 界面截图（把卡片画成这个界面的样子，不要原样贴图）：`{r}`" for r in refs]
        head = (
            f"# {name}封面提示词（只生成这一张：{ratio}，接口尺寸 {size}）\n\n"
            f"**只出这一张图。不要把{('小红书' if fmt == 'wechat' else '公众号')}版放进来，不要做成拼图或对比图。**\n\n"
            "一起上传的参考图：\n" + "\n".join(ref_lines) + "\n\n---\n\n"
        )
        path = out_dir / f"封面_提示词_{name}.md"
        path.write_text(head + body + "\n", encoding="utf-8")
        files.append(path)
    return files


class CoverAdapter(BaseAdapter):
    """双端封面适配器：公众号 2.35:1 + 小红书 3:4。"""

    name = "cover"
    stage = "cover"
    kind = "downstream"
    label = "双端封面"
    order = 40

    def is_available(self) -> dict[str, Any]:
        return {
            "ok": COVER_SCRIPT.exists(),
            "path": str(COVER_SCRIPT),
            "live_key": has_cover_api_key(),
        }

    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        if not COVER_SCRIPT.exists():
            raise RuntimeError(f"未找到外部封面脚本：{COVER_SCRIPT}")

        draft_path = ctx.output_dir / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("缺少 文章母稿.md，无法提炼封面文案")
        draft_md = draft_path.read_text(encoding="utf-8")

        lines = dict(ctx.run.get("cover_lines") or {})
        override = ctx.options.get("cover_lines") or {}
        for k in ("line1", "line2", "line3", "brand", "ui_shape"):
            if override.get(k):
                lines[k] = str(override[k]).strip()

        lines_by = ctx.run.get("artifacts", {}).get("cover_lines_engine") or ("阿星手填" if override else "")
        if not (lines.get("line1") and lines.get("line2") and lines.get("line3")):
            lines_by = engine_label(ctx.run.get("writer", "codex"))
            extracted = extract_cover_lines(
                draft_md,
                ctx.run.get("title", ""),
                writer=ctx.run.get("writer", "codex"),
            )
            for k, v in extracted.items():
                if not lines.get(k):
                    lines[k] = v

        force_dry = bool(ctx.options.get("force_dry_run"))
        dry_run = force_dry or (not has_cover_api_key())
        cmd = [
            sys.executable,
            str(COVER_SCRIPT),
            "--format",
            "both",
            "--line1",
            lines["line1"],
            "--line2",
            lines["line2"],
            "--line3",
            lines["line3"],
            "--brand",
            lines.get("brand") or "阿星",
            "--ui-shape",
            lines.get("ui_shape") or "AI 聊天对话框",
            "--outdir",
            str(ctx.output_dir),
            "--model",
            os.environ.get("COVER_IMAGE_MODEL", "").strip() or "gpt-image-2",
        ]
        # 参考图：真人人像（.env 的 COVER_PORTRAIT）+ 这篇文章自带的真实截图，交给生图模型照着画，不靠文字硬猜
        portrait, refs = cover_references(ctx)
        if portrait:
            cmd += ["--portrait", str(portrait)]
        for ref in refs:
            cmd += ["--ref", str(ref)]
        if dry_run:
            cmd.append("--dry-run")

        # 有界面截图又能生图：先出“真实界面版”（卡片里画截图里的真实界面），不行再走普通版
        if not dry_run and refs:
            try:
                from ..realui_cover import make_real_ui_covers

                files = make_real_ui_covers(ctx.output_dir, lines, portrait, refs)
                return {
                    "state": "done",
                    "cover_lines": lines,
                    "cover_mode": "live",
                    "artifacts": {
                        "cover_lines_engine": lines_by,
                        "cover_mode": "live",
                        "cover_images": files,
                        "cover_prompt_file": "",
                        "cover_prompt_text": "",
                    },
                    "log": f"双端封面（真实界面版：人像 + {len(refs)} 张界面截图当参考）：{', '.join(files)}",
                }
            except Exception as e:  # noqa: BLE001
                print(f"真实界面版没出成，改走普通版：{e}", file=sys.stderr)

        res = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            timeout=360,
            env=os.environ.copy(),
        )
        live_error = ""
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[-400:]
            if dry_run:
                raise RuntimeError(f"cover.py 执行失败（exit {res.returncode}）：{err}")
            # 生图失败（Key 的分组没有生图模型、接口 503 等）：不卡死，退回提示词 + SVG 版，并把原因写清楚
            live_error = explain_cover_error(err)
            res = subprocess.run(
                cmd + ["--dry-run"], text=True, capture_output=True, timeout=120, env=os.environ.copy()
            )
            if res.returncode != 0:
                raise RuntimeError(f"生图失败：{live_error}；提示词也没出成：{(res.stderr or '')[-200:]}")
            dry_run = True

        if dry_run:
            per_size = write_split_prompts(ctx.output_dir, res.stdout, portrait, refs)
            prompt_file = ctx.output_dir / "封面_提示词.md"
            title = (
                f"# 双端封面提示词（生图失败，先出了提示词和 SVG 版）\n\n> 生图失败的原因：{live_error}\n\n"
                if live_error
                else "# 双端封面提示词（没配 COVER_API_KEY，只出提示词，没出图）\n\n"
            )
            header = title + (
                f"- 第一行（深黑）：`{lines['line1']}`\n"
                f"- 第二行（亮红）：`{lines['line2']}`\n"
                f"- 第三行（小字）：`{lines['line3']}`\n"
                f"- 卡片形态：`{lines.get('ui_shape', 'AI 聊天对话框')}`\n\n"
                "**这是两张图，要分两次生成，不要拼在一张图里。** 手动出图时用拆开的两个文件："
                + "、".join(f"`{p.name}`" for p in per_size)
                + "，每次只发一个，并把文件里列的参考图一起上传。\n\n"
                "在 `.env` 配好 `COVER_API_KEY` 后，点总控台「重出双封面」会在本机直接调生图接口，分别出两张 `封面_*.png`。\n\n"
                "---\n\n"
            )
            prompt_file.write_text(header + res.stdout.strip() + "\n", encoding="utf-8")
            # 没有生图 Key：本地用 SVG 画两张（真人抠图 + 真实界面截图），出不来再只留提示词
            svg_note, svg_files = "", []
            try:
                from ..svgcover import make_svg_covers

                svg = make_svg_covers(ctx.output_dir, lines, portrait, refs)
                svg_files = svg["files"]
                svg_note = f"；已本地出 SVG 版两张：{', '.join(svg_files)}"
            except Exception as e:  # noqa: BLE001
                svg_note = f"；SVG 版没出成（{e}），可手动用提示词出图"
            if svg_files:
                return {
                    "state": "done",
                    "cover_lines": lines,
                    "cover_mode": "svg",
                    "artifacts": {
                        "cover_lines_engine": lines_by,
                        "cover_mode": "svg",
                        "cover_images": svg_files,
                        "cover_prompt_file": prompt_file.name,
                        "cover_prompt_text": res.stdout.strip(),
                    },
                    "log": (f"生图失败（{live_error}），已退回" if live_error else "没配 COVER_API_KEY：")
                    + "封面用本地 SVG 排版版（真人抠图 + 真实截图），生图提示词也已拆成两份" + svg_note,
                }
            return {
                "state": "dry_run",
                "cover_lines": lines,
                "cover_mode": "dry_run",
                "artifacts": {
                    "cover_lines_engine": lines_by,
                    "cover_mode": "dry_run",
                    "cover_images": [],
                    "cover_prompt_file": prompt_file.name,
                    "cover_prompt_text": res.stdout.strip(),
                },
                "log": f"未配置 COVER_API_KEY，已通过 --dry-run 输出双版式提示词：{prompt_file.name}",
            }

        # 工具生成的 manifest.json 归入 _资源/，根目录只留 封面_*.png
        raw_manifest = ctx.output_dir / "manifest.json"
        if raw_manifest.exists():
            ctx.assets_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(raw_manifest), str(ctx.assets_dir / "cover_manifest.json"))

        pngs = sorted(p for p in ctx.output_dir.glob("封面_*.png") if "SVG版" not in p.name)
        return {
            "state": "done",
            "cover_lines": lines,
            "cover_mode": "live",
            "artifacts": {
                "cover_lines_engine": lines_by,
                "cover_mode": "live",
                "cover_images": [p.name for p in pngs],
                "cover_prompt_file": "",
                "cover_prompt_text": "",
            },
            "log": f"双端封面生成完成：{', '.join(p.name for p in pngs)}",
        }
