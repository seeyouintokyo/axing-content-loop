"""没有生图 Key 时的封面：本地用 SVG 画两张（公众号 2.35:1、小红书 3:4），再用本机 Chrome 转成 PNG。

版式照 viral-cover-skill 的规范：淡奶油黄底、三行粗黑标题（第二行亮红 + 黄色马克笔刷线）、
左上白色胶囊标签、真实界面截图做成的白色卡片、右下真人人像（优先用带透明背景的抠图）。
这是“排版版”，质感比生图差一档，但人像和界面都是真的。
"""

from __future__ import annotations

import base64
import html
import mimetypes
from pathlib import Path
from typing import Any

from PIL import Image

from .config import PROJECT_ROOT

PORTRAIT_DIR = PROJECT_ROOT / "data" / "portraits"
SIZES = {"公众号": (1880, 800), "小红书": (1242, 1656)}
BG, INK, RED, BRUSH = "#FFF6BB", "#111111", "#FF0808", "#FFD400"
FONT = "'PingFang SC','Hiragino Sans GB','Source Han Sans SC','Noto Sans CJK SC',sans-serif"


def _data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    if path.suffix.lower() == ".webp":
        mime = "image/webp"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def pick_portrait(preferred: Path | None) -> tuple[Path | None, bool]:
    """优先用 data/portraits 里带透明背景的抠图（贴纸效果）；没有就用设置里的人像照。返回 (路径, 是否抠图)。"""
    if PORTRAIT_DIR.exists():
        for p in sorted(PORTRAIT_DIR.iterdir()):
            try:
                with Image.open(p) as im:
                    if "A" in im.mode:
                        return p, True
            except OSError:
                continue
    if preferred and preferred.is_file():
        return preferred, False
    return None, False


def _title_size(text: str, max_width: int, base: int) -> int:
    return max(36, min(base, int(max_width / max(len(text), 1) * 0.98)))


def _sparkles(x: int, y: int, s: float) -> str:
    return (
        f'<path d="M{x} {y - 26 * s} L{x + 7 * s} {y - 7 * s} L{x + 26 * s} {y} L{x + 7 * s} {y + 7 * s} '
        f'L{x} {y + 26 * s} L{x - 7 * s} {y + 7 * s} L{x - 26 * s} {y} L{x - 7 * s} {y - 7 * s} Z" fill="none" stroke="{RED}" stroke-width="{4 * s}" stroke-linejoin="round"/>'
    )


def _arrow(x: int, y: int, s: float) -> str:
    return (
        f'<path d="M{x} {y} q{60 * s} {-50 * s} {130 * s} {-10 * s}" fill="none" stroke="{RED}" stroke-width="{6 * s}" stroke-linecap="round"/>'
        f'<path d="M{x + 105 * s} {y - 30 * s} l{28 * s} {20 * s} l{-30 * s} {14 * s}" fill="none" stroke="{RED}" stroke-width="{6 * s}" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def build_svg(fmt: str, lines: dict[str, str], portrait: Path | None, cutout: bool, screenshot: Path | None) -> str:
    """画一张封面的 SVG（所有图片内嵌，独立可用）。"""
    w, h = SIZES[fmt]
    wide = fmt == "公众号"
    tall_shot = False  # 手机竖屏截图：放进手机框，不塞进横卡片里被裁掉
    if screenshot:
        with Image.open(screenshot) as im:
            tall_shot = im.height / max(im.width, 1) > 1.3
    l1, l2, l3 = (html.escape(lines.get(k, "")) for k in ("line1", "line2", "line3"))
    brand = html.escape(lines.get("brand") or "阿星")
    if wide:
        tx, text_w = 80, int(w * (0.5 if tall_shot else 0.56))
        y_cap, cap_size = 70, 36
        s1, s2, s3 = (_title_size(l1, text_w, 120), _title_size(l2, text_w, 140), _title_size(l3, text_w, 70))
        y1, y2, y3 = 250, 420, 540
        card = (70, 590, 760, 190, -2)
        p_h = 760
        p_box = (w - 640, h - p_h, 640, p_h)
        deco = _sparkles(1080, 470, 1.0) if tall_shot else _arrow(1000, 180, 1.0) + _sparkles(1080, 470, 1.0)
        phone = (1050, 120, 230, 470, 4)
    else:
        tx, text_w = 70, w - 140
        y_cap, cap_size = 90, 40
        s1, s2, s3 = (_title_size(l1, text_w, 140), _title_size(l2, text_w, 160), _title_size(l3, text_w, 86))
        y1, y2, y3 = 330, 520, 650
        card = (60, 760, 700, 520, -3)
        p_h = 740  # 人像顶端要落在第三行标题下面，不能压字
        blank = int(h * 0.12)  # 底部 12% 留空
        p_box = (w - 640, h - blank - p_h, 640, p_h)
        deco = _arrow(820, 760, 1.2) + _sparkles(1120, 230, 1.2)
        phone = (90, 720, 350, 700, -4)

    cap_w = int(len(brand) * cap_size * 0.78) + 60
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<defs><filter id="sh" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="10" stdDeviation="14" flood-color="#000" flood-opacity="0.16"/></filter>'
        '<filter id="st" x="-10%" y="-10%" width="120%" height="120%"><feMorphology in="SourceAlpha" operator="dilate" radius="9" result="d"/>'
        '<feFlood flood-color="#fff"/><feComposite in2="d" operator="in" result="o"/><feDropShadow in="o" dx="0" dy="8" stdDeviation="10" flood-opacity="0.18" result="os"/>'
        '<feMerge><feMergeNode in="os"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        f'<clipPath id="cardclip"><rect x="0" y="0" width="{card[2]}" height="{card[3]}" rx="26"/></clipPath></defs>',
        f'<rect width="{w}" height="{h}" fill="{BG}"/>',
        # 胶囊标签
        f'<g filter="url(#sh)"><rect x="{tx}" y="{y_cap}" width="{cap_w}" height="{cap_size + 34}" rx="{(cap_size + 34) // 2}" fill="#fff"/></g>',
        f'<text x="{tx + 30}" y="{y_cap + cap_size + 8}" font-family="{FONT}" font-size="{cap_size}" font-weight="700" fill="#333">{brand}</text>',
        # 标题三行
        f'<text x="{tx}" y="{y1}" font-family="{FONT}" font-size="{s1}" font-weight="900" fill="{INK}" stroke="#fff" stroke-width="6" paint-order="stroke">{l1}</text>',
        f'<rect x="{tx - 10}" y="{y2 - s2 * 0.32}" width="{min(text_w, int(len(l2) * s2 * 1.0)) + 20}" height="{s2 * 0.34}" rx="{s2 * 0.17}" fill="{BRUSH}" transform="rotate(-1.5 {tx} {y2})"/>',
        f'<text x="{tx}" y="{y2}" font-family="{FONT}" font-size="{s2}" font-weight="900" fill="{RED}" stroke="#fff" stroke-width="7" paint-order="stroke">{l2}</text>',
        f'<text x="{tx}" y="{y3}" font-family="{FONT}" font-size="{s3}" font-weight="800" fill="{INK}">{l3}</text>',
        deco,
    ]
    if tall_shot:
        # 手机框：黑色机身 + 屏幕里放真实截图
        fx, fy, fw, fh, frot = phone
        inset = max(10, int(fw * 0.045))
        parts.append(
            f'<clipPath id="screen"><rect x="{inset}" y="{inset}" width="{fw - 2 * inset}" height="{fh - 2 * inset}" rx="{fw * 0.1}"/></clipPath>'
            f'<g transform="translate({fx} {fy}) rotate({frot})" filter="url(#sh)">'
            f'<rect width="{fw}" height="{fh}" rx="{fw * 0.14}" fill="#111"/>'
            f'<image href="{_data_uri(screenshot)}" x="{inset}" y="{inset}" width="{fw - 2 * inset}" height="{fh - 2 * inset}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#screen)"/>'
            f'<rect x="{fw * 0.36}" y="{inset + 6}" width="{fw * 0.28}" height="{fw * 0.07}" rx="{fw * 0.035}" fill="#111"/></g>'
        )
        card = None
    # 界面卡片：真实截图做成的白色圆角卡片（窗口三色点 + 截图）
    cx, cy, cw, ch, rot = card or (0, 0, 0, 0, 0)
    shot = (
        f'<image href="{_data_uri(screenshot)}" x="0" y="34" width="{cw}" height="{ch - 34}" preserveAspectRatio="xMidYMin slice"/>'
        if screenshot
        else (
            f'<rect x="30" y="{34 + (ch - 34) * 0.18}" width="{cw * 0.35}" height="{(ch - 34) * 0.64}" rx="14" fill="#EEE"/>'
            f'<rect x="{cw * 0.45}" y="{34 + (ch - 34) * 0.2}" width="{cw * 0.45}" height="16" rx="8" fill="#E3E3E3"/>'
            f'<rect x="{cw * 0.45}" y="{34 + (ch - 34) * 0.38}" width="{cw * 0.32}" height="16" rx="8" fill="#E3E3E3"/>'
            f'<rect x="{cw * 0.62}" y="{34 + (ch - 34) * 0.6}" width="{cw * 0.28}" height="36" rx="18" fill="{RED}"/>'
        )
    )
    if card:
      parts.append(
        f'<g transform="translate({cx} {cy}) rotate({rot})" filter="url(#sh)"><g clip-path="url(#cardclip)">'
        f'<rect width="{cw}" height="{ch}" fill="#fff"/><rect width="{cw}" height="34" fill="#F4F4F4"/>'
        f'<circle cx="24" cy="17" r="7" fill="#FF5F57"/><circle cx="46" cy="17" r="7" fill="#FEBC2E"/><circle cx="68" cy="17" r="7" fill="#28C840"/>'
        f'{shot}</g><rect width="{cw}" height="{ch}" rx="26" fill="none" stroke="#E5E5E5" stroke-width="2"/></g>'
    )
    # 人像：抠图加白描边贴纸效果；普通照片做成圆角卡片
    if portrait:
        px, py, pw, ph = p_box
        if cutout:
            parts.append(f'<image href="{_data_uri(portrait)}" x="{px}" y="{py}" width="{pw}" height="{ph}" preserveAspectRatio="xMidYMax meet" filter="url(#st)"/>')
        else:
            parts.append(
                f'<clipPath id="pc"><rect x="{px + 40}" y="{py + 40}" width="{pw - 60}" height="{ph - 40}" rx="40"/></clipPath>'
                f'<g filter="url(#sh)"><rect x="{px + 32}" y="{py + 32}" width="{pw - 44}" height="{ph - 24}" rx="46" fill="#fff"/></g>'
                f'<image href="{_data_uri(portrait)}" x="{px + 40}" y="{py + 40}" width="{pw - 60}" height="{ph - 40}" preserveAspectRatio="xMidYMin slice" clip-path="url(#pc)"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def render_png(svg_text: str, out_png: Path, size: tuple[int, int]) -> None:
    """用本机 Chrome（Playwright）把 SVG 截成 PNG。"""
    from playwright.sync_api import sync_playwright

    w, h = size
    page_html = f'<html><body style="margin:0;background:{BG}">{svg_text}</body></html>'
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        page.set_content(page_html, wait_until="load")
        page.wait_for_timeout(300)
        page.screenshot(path=str(out_png), clip={"x": 0, "y": 0, "width": w, "height": h})
        browser.close()


def make_svg_covers(
    out_dir: Path, lines: dict[str, str], portrait_pref: Path | None, screenshots: list[Path]
) -> dict[str, Any]:
    """出两张 SVG 版封面（各自独立的 .svg 和 .png）。"""
    portrait, cutout = pick_portrait(portrait_pref)
    shot = screenshots[0] if screenshots else None
    files = []
    for fmt, size in SIZES.items():
        svg = build_svg(fmt, lines, portrait, cutout, shot)
        svg_path = out_dir / f"封面_{fmt}_SVG版.svg"
        svg_path.write_text(svg, encoding="utf-8")
        png_path = out_dir / f"封面_{fmt}_SVG版.png"
        render_png(svg, png_path, size)
        files += [png_path.name]
    return {"files": files, "portrait": str(portrait) if portrait else "", "cutout": cutout, "screenshot": str(shot) if shot else ""}
