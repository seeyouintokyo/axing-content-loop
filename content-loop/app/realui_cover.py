"""“真实界面版”封面：卡片里画出参考截图里的真实界面，不再是空白色块。

做法：把 viral-cover-skill 的 cover.py 当成只读的库加载（不改它的文件），沿用它的整套版式提示词，
只把“卡片内部不得出现任何文字，只用色块示意”那一句换成“照着参考截图画出这个界面”，
再用它自己的 generate / postprocess 出图。两种尺寸各出一张，绝不拼在一起。
生图失败时由调用方退回 SVG 版（svgcover，截图原样放进卡片或手机框里）。
"""

from __future__ import annotations

import importlib.util
import os
import re
from argparse import Namespace
from pathlib import Path
from typing import Any

from .config import COVER_SCRIPT

ABSTRACT_CARD = re.compile(r"卡片内部不得出现任何文字或字母，只用两三个浅灰色圆角色块、几条浅灰横线和一个亮红色圆角按钮示意界面结构。")
REAL_UI = (
    "卡片里画的是参考截图里的真实界面：照着我上传的截图画，保留它的布局、配色和主要画面"
    "（比如截图是深色背景上发光的圣诞树，卡片里就是这棵树；截图是手机页面，就画成一部手机）。"
    "大标题和按钮上的字照截图原样，小字可以虚化；可以有轻微透视、白色描边和柔和阴影，但内容必须和截图一致，不要换成别的界面。"
)
FORMATS = {"wechat": "公众号", "xhs": "小红书"}


def _load_cover_module() -> Any:
    spec = importlib.util.spec_from_file_location("viral_cover", COVER_SCRIPT)
    if not spec or not spec.loader:
        raise RuntimeError(f"加载不了封面脚本：{COVER_SCRIPT}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def real_ui_prompt(base_prompt: str) -> str:
    """把版式提示词里的“空白色块卡片”换成“照截图画真实界面”。"""
    prompt, n = ABSTRACT_CARD.subn(REAL_UI, base_prompt)
    return prompt if n else base_prompt + "\n" + REAL_UI


def make_real_ui_covers(
    out_dir: Path, lines: dict[str, str], portrait: Path | None, refs: list[Path]
) -> list[str]:
    """出公众号、小红书各一张“真实界面版”封面，返回文件名。没有截图就不做（交给普通流程）。"""
    if not refs:
        raise RuntimeError("没有界面截图，做不了真实界面版")
    mod = _load_cover_module()
    files = []
    for fmt, cn in FORMATS.items():
        a = Namespace(
            format=fmt,
            line1=lines["line1"],
            line2=lines["line2"],
            line3=lines["line3"],
            brand=lines.get("brand") or "阿星",
            ui_shape=lines.get("ui_shape") or "产品界面",
            portrait=str(portrait) if portrait else None,
            ref=[str(r) for r in refs],
            model=os.environ.get("COVER_IMAGE_MODEL", "").strip() or "gpt-image-2",
            mode="auto",
            api_base=os.environ.get("COVER_API_BASE", "").strip() or mod.DEFAULT_BASE,
            timeout=300,
            outdir=str(out_dir),
            dry_run=False,
            mock=False,
        )
        prompt = real_ui_prompt(mod.build_prompt(fmt, a))
        raw, _used = mod.generate(a, fmt, prompt)
        _src, out, _thumb = mod.postprocess(raw, fmt)
        name = f"封面_{cn}_真实界面版.png"
        out.save(out_dir / name, optimize=True)
        files.append(name)
    return files
