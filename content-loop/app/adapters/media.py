"""独立适配器：新闻配图抓取（从选题来源链接抓取真实新闻头图/项目截图，落盘到 _资源/）。"""

from __future__ import annotations

import html
import io
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image

from ..config import ASSETS_SUBDIR
from . import AdapterContext, BaseAdapter

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# 过滤明显的装饰图、徽章、头像与追踪像素
_SKIP_URL_PATTERNS = re.compile(
    r"(shields\.io|badgen\.net|badge\.svg|favicon|apple-touch-icon|"
    r"avatars\.githubusercontent\.com|gravatar\.com|emoji|twemoji|"
    r"sprite|icon[-_]?|logo[-_]?small|pixel|tracker|analytics|\.svg(\?|$))",
    re.I,
)


def _fetch_bytes(url: str, timeout: int = 15, referer: str = "") -> tuple[bytes, str]:
    """抓取字节流，携带可选 Referer 防盗链；urllib 遇 SSL/传输错误时回退到本机 curl。"""
    headers = {"User-Agent": UA, "Accept": "*/*"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            return resp.read(12 * 1024 * 1024), ctype
    except urllib.error.HTTPError:
        raise
    except Exception:
        cmd = [
            "curl",
            "-fsSL",
            "--max-time",
            str(timeout),
            "-A",
            UA,
            "--max-filesize",
            str(12 * 1024 * 1024),
        ]
        if referer:
            cmd.extend(["-e", referer])
        cmd.append(url)
        res = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.decode("utf-8", "ignore").strip()[:160] or f"curl exit {res.returncode}")
        return res.stdout, ""


def _decode_html(raw: bytes, ctype: str = "") -> str:
    """稳健解码中英文新闻页 HTML（兼容 UTF-8 与 GB18030/GBK）。"""
    m = re.search(r"charset=([^\s;\"']+)", ctype, re.I)
    if not m:
        m = re.search(rb"charset=[\"']?([a-zA-Z0-9_-]+)", raw[:2048], re.I)
    enc = (m.group(1).decode("ascii", "ignore") if m and isinstance(m.group(1), bytes) else (m.group(1) if m else "")).lower()
    if enc in ("gb2312", "gbk", "gb18030"):
        return raw.decode("gb18030", "ignore")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gb18030", "ignore")


def _source_label(page_url: str) -> str:
    """从网址提取干净的来源名称（用于图注「图源：xxx」）。"""
    host = urllib.parse.urlparse(page_url).netloc.lower()
    host = re.sub(r"^www\.", "", host)
    known = {
        "github.com": "GitHub",
        "x.com": "X",
        "twitter.com": "X",
        "news.ycombinator.com": "Hacker News",
        "openai.com": "OpenAI",
        "anthropic.com": "Anthropic",
        "techcrunch.com": "TechCrunch",
        "theverge.com": "The Verge",
    }
    return known.get(host, host or "原文")


def extract_image_candidates(page_html: str, page_url: str) -> list[dict[str, str]]:
    """从新闻/项目网页 HTML 提取高价值配图候选（og:image / twitter:image / 正文 img）。"""
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()

    title_m = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.I | re.S)
    page_title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip()[:48] if title_m else ""
    src_name = _source_label(page_url)

    def add(raw_url: str, alt: str, priority: int) -> None:
        raw_url = html.unescape((raw_url or "").strip())
        if not raw_url or raw_url.startswith("data:"):
            return
        full_url = urllib.parse.urljoin(page_url, raw_url)
        if not full_url.startswith(("http://", "https://")):
            return
        if _SKIP_URL_PATTERNS.search(full_url):
            return
        if full_url in seen:
            return
        seen.add(full_url)
        candidates.append(
            {
                "url": full_url,
                "alt": (alt or page_title or "原文配图").strip()[:48],
                "source": src_name,
                "priority": str(priority),
            }
        )

    # 1. OpenGraph / Twitter 社交卡片头图（新闻站与 GitHub 仓库最稳定）
    meta_tags = re.findall(r"<meta\s+[^>]+>", page_html, re.I)
    for tag in meta_tags:
        prop_m = re.search(r'(?:property|name)=["\']([^"\']+)["\']', tag, re.I)
        cont_m = re.search(r'content=["\']([^"\']+)["\']', tag, re.I)
        if not (prop_m and cont_m):
            continue
        key = prop_m.group(1).lower()
        if key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
            add(cont_m.group(1), page_title, 1)

    # 2. 正文里的真实 <img>（优先 article/main 区域；若无图再回退全页，兼容中文新闻站）
    body_m = re.search(r"<article\b[^>]*>([\s\S]*?)</article>", page_html, re.I)
    if not body_m:
        body_m = re.search(r"<main\b[^>]*>([\s\S]*?)</main>", page_html, re.I)
    scopes = [body_m.group(1), page_html] if body_m else [page_html]
    for scope in scopes:
        before = len(candidates)
        for img_tag in re.findall(r"<img\s+[^>]+>", scope, re.I)[:50]:
            src_m = re.search(r'(?:data-src|data-original|data-actualsrc|src)=["\']([^"\']+)["\']', img_tag, re.I)
            if not src_m:
                continue
            alt_m = re.search(r'alt=["\']([^"\']*)["\']', img_tag, re.I)
            alt = html.unescape(alt_m.group(1)).strip() if alt_m else ""
            add(src_m.group(1), alt, 2)
        if len(candidates) > before:
            break

    candidates.sort(key=lambda c: int(c["priority"]))
    return candidates


def download_news_images(
    urls: list[str],
    assets_dir: Path,
    max_images: int = 3,
    min_width: int = 320,
    min_height: int = 160,
) -> list[dict[str, Any]]:
    """从一组来源链接抓取出真实有效的高清新闻图，校验后存入 _资源/。"""
    assets_dir.mkdir(parents=True, exist_ok=True)
    saved: list[dict[str, Any]] = []
    seen_img_urls: set[str] = set()

    for raw_url in urls:
        if len(saved) >= max_images:
            break
        page_url = (raw_url or "").strip()
        if not page_url.startswith(("http://", "https://")):
            continue
        try:
            raw_bytes, ctype = _fetch_bytes(page_url, timeout=12)
            page_html = _decode_html(raw_bytes, ctype)
        except Exception:
            continue

        candidates = extract_image_candidates(page_html, page_url)
        for cand in candidates:
            if len(saved) >= max_images:
                break
            img_url = cand["url"]
            if img_url in seen_img_urls:
                continue
            seen_img_urls.add(img_url)
            try:
                img_bytes, _ = _fetch_bytes(img_url, timeout=15, referer=page_url)
                im = Image.open(io.BytesIO(img_bytes))
                im.verify()
                im = Image.open(io.BytesIO(img_bytes))
                w, h = im.size
                if w < min_width or h < min_height:
                    continue
                fmt = (im.format or "PNG").upper()
                ext = {"JPEG": ".jpg", "JPG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}.get(
                    fmt, ".png"
                )
                idx = len(saved) + 1
                filename = f"新闻配图-{idx:02d}{ext}"
                dest = assets_dir / filename
                dest.write_bytes(img_bytes)
                saved.append(
                    {
                        "name": filename,
                        "rel_path": f"{ASSETS_SUBDIR}/{filename}",
                        "source": cand["source"],
                        "alt": cand["alt"],
                        "origin_url": img_url,
                        "width": w,
                        "height": h,
                    }
                )
            except Exception:
                continue

    return saved


def ensure_images_embedded_in_markdown(md: str, images: list[dict[str, Any]]) -> str:
    """若母稿遗漏了已抓取的新闻配图，自动将首张主图嵌入导语下方，其余穿插在二级标题后。"""
    if not images:
        return md
    missing = [img for img in images if img["rel_path"] not in md]
    if not missing:
        return md

    lines = md.splitlines()
    # 找出 H2 标题位置，优先在导语后 / H2 后插入
    insert_points: list[int] = []
    first_h1 = next((i for i, ln in enumerate(lines) if ln.strip().startswith("# ")), -1)
    # 导语后第一段空行处
    if first_h1 != -1:
        for i in range(first_h1 + 1, min(len(lines), first_h1 + 15)):
            if lines[i].strip() and (i + 1 >= len(lines) or not lines[i + 1].strip()):
                insert_points.append(i + 1)
                break
    for i, ln in enumerate(lines):
        if ln.strip().startswith("## "):
            insert_points.append(i + 1)

    if not insert_points:
        insert_points = [len(lines)]

    # 从后往前插，避免行号偏移
    chosen = list(zip(insert_points[: len(missing)], missing))
    for pos, img in reversed(chosen):
        caption = f"{img['alt']}｜图源：{img['source']}"
        block = ["", f"![{caption}]({img['rel_path']})", ""]
        lines[pos:pos] = block

    return "\n".join(lines).strip() + "\n"


def sanitize_missing_images(md: str, output_dir: Path) -> tuple[str, list[str]]:
    """拦截并清理 Markdown 中指向不存在本地文件的假图片路径，转为 [[待补配图：...]] 防裂图。"""
    removed: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        alt = (match.group(1) or "").strip()
        raw_src = (match.group(2) or "").strip()
        if not raw_src or re.match(r"^(https?:|data:)", raw_src, re.I):
            return match.group(0)
        decoded = urllib.parse.unquote(raw_src)
        candidate = (output_dir / decoded).resolve()
        try:
            candidate.relative_to(output_dir.resolve())
        except ValueError:
            removed.append(raw_src)
            return f"[[待补配图：{alt or raw_src}]]"
        if candidate.exists() and candidate.is_file():
            return match.group(0)
        removed.append(raw_src)
        return f"[[待补配图：{alt or raw_src}]]"

    cleaned = re.sub(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?\s*\)", _replace, md)
    return cleaned, removed


class NewsImageAdapter(BaseAdapter):
    """独立新闻配图适配器：抓取来源真实新闻图/项目截图落盘到 _资源/。"""

    name = "media"
    stage = "media"
    kind = "media"
    label = "新闻配图"
    order = 15

    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        topic = ctx.run.get("topic") or {}
        urls: list[str] = []
        for u in topic.get("evidence") or []:
            if isinstance(u, str) and u.strip():
                urls.append(u.strip())
        if isinstance(topic.get("url"), str) and topic["url"].strip():
            urls.append(topic["url"].strip())
        for u in ctx.options.get("extra_urls") or []:
            if isinstance(u, str) and u.strip():
                urls.append(u.strip())

        # 去重保序
        uniq_urls = list(dict.fromkeys(urls))
        if not uniq_urls:
            return {
                "state": "done",
                "images": [],
                "artifacts": {"news_images": []},
                "log": "该选题无外部来源链接，跳过新闻配图抓取。",
            }

        images = download_news_images(
            uniq_urls,
            assets_dir=ctx.assets_dir,
            max_images=int(ctx.options.get("max_images", 3)),
        )
        return {
            "state": "done",
            "images": images,
            "artifacts": {"news_images": images},
            "log": (
                f"已抓取 {len(images)} 张真实新闻配图存入 {ASSETS_SUBDIR}/："
                + "、".join(i["name"] for i in images)
                if images
                else "来源页面未提取到符合尺寸的公开配图。"
            ),
        }
