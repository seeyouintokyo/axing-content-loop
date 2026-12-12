#!/usr/bin/env python3
"""
viral-cover —— 中文知识类爆款封面生成

一次只出一张，两种版式分别调用：
  wechat : 原生超宽 2.35:1，输出 1504x640 + 900x383
  xhs    : 2:3 画布底部留安全带，裁成 3:4，输出 1080x1440

用法：
  python3 cover.py --format xhs --line1 A --line2 B --portrait me.jpg --dry-run
  COVER_API_KEY=... python3 cover.py --format both --line1 A --line2 B --portrait me.jpg

Key 只从环境变量读，不接受命令行明文，避免留在 shell history 和仓库里。
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from PIL import Image

DEFAULT_BASE = os.environ.get("COVER_API_BASE", "https://www.unikeyx.com/v1")
DEFAULT_MODEL = os.environ.get("COVER_IMAGE_MODEL", "gpt-image-1")

# 版式定义：请求尺寸 / 裁切比例 / 裁切锚点 / 成片尺寸 / 附加缩略尺寸
LAYOUTS = {
    "wechat": {
        "req_size": "1536x640",
        "ratio": 2.35,
        "anchor": "center",
        "out": (1504, 640),
        "thumb": (900, 383),
        "label": "公众号2.35x1",
    },
    "xhs": {
        "req_size": "1024x1536",
        "ratio": 3 / 4,
        "anchor": "top",
        "out": (1080, 1440),
        "thumb": None,
        "label": "小红书3x4",
    },
    # B 站 / 动态配图，用得少，按需加 --format bili 或 --format all
    "bili": {
        "req_size": "1024x768",
        "fallback_size": "1024x1024",  # 接口不认 4:3 时改出方图，后处理裁到 4:3
        "ratio": 4 / 3,
        "anchor": "center",
        "out": (1200, 900),
        "thumb": (800, 600),
        "label": "B站4x3",
    },
}


# ---------------------------------------------------------------- prompt

PORTRAIT_WITH_REF = (
    "参考输入图是本人的真实照片：严格保留脸型、五官、发型与服装，不要改脸、不要换人。"
    "真实摄影质感、柔和光线，干净高级。动作夸张有表现力，手抬到胸前高度，笑容自然有情绪。"
    "人物边缘加白色描边和轻微阴影，形成贴纸式抠图效果。"
)
PORTRAIT_NO_REF = (
    "一位年轻东亚女性知识博主：黑色长直发带刘海、自然淡妆、气质知性，"
    "穿米白色纹理西装外套内搭浅色上衣。真实摄影质感、柔和光线。半身构图，"
    "边缘加白色描边和轻微阴影，形成贴纸式抠图。"
)

COLOR_BLOCK = (
    "【固定色彩】背景 #FFF6BB；主标题 #111111；强调红 #FF0808；辅助灰 #333333；"
    "马克笔刷线 #FFD400；UI 用白与浅灰，可极少量紫/蓝/绿点缀。全图无杂色。"
)


def build_prompt(fmt: str, a) -> str:
    portrait = PORTRAIT_WITH_REF if a.portrait else PORTRAIT_NO_REF
    ui = a.ui_shape

    if fmt == "wechat":
        return f"""单张生成一张超宽横版 2.35:1 公众号头条封面海报，画面本身就是超宽扁横幅，不需要后期裁切。
风格：真实人物摄影 + 商业平面设计 + 轻 3D 产品界面 + 手绘马克笔强调。干净、有留白、强层级，不像 PPT 截图，不像电商促销海报。所有元素由你直接绘制，不要拼贴任何现成图片。

【背景】纯净明亮淡奶油黄 #FFF6BB，带极轻纸张纹理、微弱颗粒、柔和渐变光感，可有一点透视避免全在一个平面；不要复杂背景、不要实景杂物、不要蓝紫科技大场景、不要脏灰。
{COLOR_BLOCK}

【构图】画面极扁，元素紧凑横向排布，上下不浪费空间。左侧 55% 放标题：左上角一枚白色圆角胶囊标签（轻微阴影、贴纸感）写深灰小字「{a.brand}」，其下两行极粗厚重中文海报黑体，左对齐、行距紧凑，关键大字加白色描边形成贴纸感：
第一行「{a.line1}」深黑 #111111；
第二行「{a.line2}」亮红 #FF0808，其中数字与关键结果特别放大，整行下方压一条明亮黄色马克笔刷线 #FFD400。
标题下方一条短亮红粗下划线。

左下角一个扁而宽的白色圆角{ui}界面卡片，轻微透视倾斜、白底、圆角、浅灰边框、柔和阴影。卡片内部不得出现任何文字或字母，只用两三个浅灰色圆角色块、几条浅灰横线和一个亮红色圆角按钮示意界面结构。

右侧人物胸像：{portrait}头顶不裁切，下巴到胸口，不遮挡标题。

【辅助元素】2–4 个红色手绘箭头、小勾、闪光星，围绕标题与界面展开，不喧宾夺主。

【严格禁止】复杂背景、花哨渐变字体、过多小字、人物居中挡标题、低质拼贴感、错误中文/乱码/重复字、偏脏偏灰、水印、任何其他文字。两行标题必须逐字准确，不得增删改。"""

    # xhs 竖版：底部预留安全带，裁切时整带去掉，水印随之消失
    return f"""单张生成一张竖版 3:4 中文社交媒体知识类爆款封面海报。
风格：真实人物摄影 + 商业平面设计 + 轻 3D 产品界面 + 手绘马克笔强调。高点击感、强信息冲击、清晰易读、商业广告级排版；干净有留白，不杂乱。所有元素由你直接绘制，不要拼贴。

【画布】2:3 竖版画布，最终裁成 3:4。画面最下方约 12% 必须是纯净浅黄空白带，不放任何文字、人像、卡片或装饰；所有内容排在空白带上方。

【背景】纯净明亮淡奶油黄 #FFF6BB，极轻纸张纹理、微弱颗粒、柔和渐变光感，可有一点透视；不要复杂背景、不要实景杂物、不要蓝紫科技大场景、不要脏灰。
{COLOR_BLOCK}

【标题】画面上半 45%–55%，极粗厚重中文海报黑体，左对齐、字号极大、行距紧凑、略微错落但清晰：
第一行「{a.line1}」深黑 #111111；
第二行「{a.line2}」亮红 #FF0808，数字与关键结果特别放大，整行下方压明亮黄马克笔刷线 #FFD400。
关键大字加白色描边形成贴纸感，可局部加红色手绘下划线。

【品牌标签】左上角白色圆角胶囊标签，轻微阴影、贴纸感，内写深灰小字「{a.brand}」。

【产品展示区】中下 / 左下大型白色圆角{ui}卡片，轻微透视倾斜、白底、圆角、浅灰边框、柔和阴影。卡片内部不得出现任何文字或字母，只用两三个浅灰色圆角色块、几条浅灰横线和一个亮红色圆角按钮示意界面结构。

【人物】右下角，{portrait}半身到大半身，占画面高度 40%–50%，不遮挡标题。

【辅助元素】2–4 个红色手绘箭头、小勾、闪光星、纯红圆环印章（印章内不写字）。

【严格禁止】复杂背景、蓝紫科技大场景、花哨渐变字体、过多小字、人物居中挡标题、廉价电商促销风、低质拼贴感、错误中文/乱码/重复字、偏脏偏灰、水印、任何其他文字。两行标题必须逐字准确，不得增删改。"""

    if fmt == "bili":
        return f"""单张生成一张 4:3 横版中文知识类内容封面海报（B 站 / 动态配图用），画面本身就是 4:3，不需要后期裁切。
风格：真实人物摄影 + 商业平面设计 + 轻 3D 产品界面 + 手绘马克笔强调。高点击感、强信息冲击、清晰易读、商业级排版；干净有留白，不杂乱。所有元素由你直接绘制，不要拼贴。

【背景】纯净明亮淡奶油黄 #FFF6BB，极轻纸张纹理、微弱颗粒、柔和渐变光感，可有一点透视；不要复杂背景、不要实景杂物、不要蓝紫科技大场景、不要脏灰。
{COLOR_BLOCK}

【标题】画面上半 50%–58%，极粗厚重中文海报黑体，左对齐、字号极大、行距紧凑、略微错落但清晰：
第一行「{a.line1}」深黑 #111111；
第二行「{a.line2}」亮红 #FF0808，数字与关键结果特别放大，整行下方压明亮黄马克笔刷线 #FFD400。
关键大字加白色描边形成贴纸感，可局部加红色手绘下划线。

【品牌标签】左上角白色圆角胶囊标签，轻微阴影、贴纸感，内写深灰小字「{a.brand}」。

【产品展示区】左下角大型白色圆角{ui}卡片，轻微透视倾斜、白底、圆角、浅灰边框、柔和阴影。卡片内部不得出现任何文字或字母，只用两三个浅灰色圆角色块、几条浅灰横线和一个亮红色圆角按钮示意界面结构。

【人物】右下角，{portrait}半身构图，占画面高度 45%–55%，不遮挡标题，头顶不裁切。

【辅助元素】2–4 个红色手绘箭头、小勾、闪光星、纯红圆环印章（印章内不写字），围绕标题与界面展开，不喧宾夺主。

【严格禁止】复杂背景、蓝紫科技大场景、花哨渐变字体、过多小字、人物居中挡标题、廉价电商促销风、低质拼贴感、错误中文/乱码/重复字、偏脏偏灰、水印、任何其他文字。两行标题必须逐字准确，不得增删改。"""


# ---------------------------------------------------------------- API

class ApiError(RuntimeError):
    pass


def _auth(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


def _brief(resp: requests.Response) -> str:
    try:
        j = resp.json()
        err = j.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else None
        return msg or json.dumps(j, ensure_ascii=False)[:300]
    except Exception:
        return resp.text[:300]


def _image_from_json(obj) -> bytes | None:
    """从各种返回格式里挖出图片字节：data[0].b64_json / data[0].url / 内联 data:image。"""
    blob = json.dumps(obj, ensure_ascii=False)

    m = re.search(r"data:image/(?:png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)", blob)
    if m:
        return base64.b64decode(re.sub(r"\s+", "", m.group(1)))

    if isinstance(obj, dict):
        for item in obj.get("data") or []:
            if not isinstance(item, dict):
                continue
            if item.get("b64_json"):
                return base64.b64decode(item["b64_json"])
            url = item.get("url") or item.get("image_url")
            if url:
                return requests.get(url, timeout=180).content

    m = re.search(r"https?://[^\s\"'\)\]]+?\.(?:png|jpg|jpeg|webp)", blob)
    if m:
        return requests.get(m.group(0), timeout=180).content

    return None


def call_generations(base, key, model, prompt, size, timeout):
    payload = {"model": model, "prompt": prompt, "n": 1, "size": size}
    for extra in ({}, {"response_format": "b64_json"}):
        body = {**payload, **extra}
        resp = requests.post(f"{base}/images/generations", headers=_auth(key), json=body, timeout=timeout)
        if resp.status_code == 200:
            img = _image_from_json(resp.json())
            if img:
                return img
            raise ApiError("接口返回 200 但没有图片内容")
        # 只在不支持 response_format 时退一步重试
        if extra and resp.status_code >= 400:
            continue
        raise ApiError(f"HTTP {resp.status_code} {_brief(resp)}")
    raise ApiError("图像生成失败")


def call_edits(base, key, model, prompt, size, refs, timeout):
    field = os.environ.get("COVER_IMAGE_FIELD", "image" if len(refs) == 1 else "image[]")
    handles = []
    try:
        files = []
        for p in refs:
            fh = open(p, "rb")
            handles.append(fh)
            files.append((field, (Path(p).name, fh, "image/png")))
        data = {"model": model, "prompt": prompt, "n": "1", "size": size}
        resp = requests.post(f"{base}/images/edits", headers=_auth(key), data=data, files=files, timeout=timeout)
        if resp.status_code != 200:
            raise ApiError(f"HTTP {resp.status_code} {_brief(resp)}")
        img = _image_from_json(resp.json())
        if not img:
            raise ApiError("edits 返回 200 但没有图片内容")
        return img
    finally:
        for fh in handles:
            fh.close()


def call_chat(base, key, model, prompt, size, refs, timeout):
    """有些中转把图像模型挂在 chat/completions 上，返回 markdown 图片或内联 base64。"""
    content = [{"type": "text", "text": f"{prompt}\n\n输出尺寸：{size}"}]
    for p in refs:
        b64 = base64.b64encode(Path(p).read_bytes()).decode()
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
    body = {"model": model, "messages": [{"role": "user", "content": content}], "modalities": ["image", "text"]}
    resp = requests.post(f"{base}/chat/completions", headers=_auth(key), json=body, timeout=timeout)
    if resp.status_code != 200:
        raise ApiError(f"HTTP {resp.status_code} {_brief(resp)}")
    img = _image_from_json(resp.json())
    if not img:
        raise ApiError("chat 返回里没有图片，该模型可能不支持出图")
    return img


def _mock_png(fmt: str) -> bytes:
    """本地合成一张假图，只为验证裁切/缩放链路，不联网、不花钱。"""
    from PIL import ImageDraw

    w, h = (int(x) for x in LAYOUTS[fmt]["req_size"].split("x"))
    img = Image.new("RGB", (w, h), "#FFF6BB")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, int(w * 0.55), h], fill="#FFF6BB")
    d.rectangle([int(w * 0.03), int(h * 0.12), int(w * 0.42), int(h * 0.30)], fill="#111111")
    d.rectangle([int(w * 0.03), int(h * 0.36), int(w * 0.48), int(h * 0.52)], fill="#FF0808")
    d.rectangle([int(w * 0.03), int(h * 0.60), int(w * 0.50), int(h * 0.86)], fill="#FFFFFF")
    d.rectangle([int(w * 0.66), int(h * 0.10), w, int(h * 0.92)], fill="#E8DFC2")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def generate(a, fmt, prompt):
    if a.mock:
        return _mock_png(fmt), "mock"

    key = os.environ.get("COVER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("缺少 Key：请设置环境变量 COVER_API_KEY")
    base = a.api_base.rstrip("/")
    refs = [p for p in ([a.portrait] if a.portrait else []) + list(a.ref or []) if p]
    sizes = [LAYOUTS[fmt]["req_size"]]
    if LAYOUTS[fmt].get("fallback_size"):
        sizes.append(LAYOUTS[fmt]["fallback_size"])

    order = {
        "auto": ["edits", "generations", "chat"] if refs else ["generations", "chat"],
        "edits": ["edits"],
        "generations": ["generations"],
        "chat": ["chat"],
    }[a.mode]

    errors = []
    for size in sizes:
        for attempt_mode in order:
            try:
                if attempt_mode == "edits":
                    if not refs:
                        continue
                    raw = call_edits(base, key, a.model, prompt, size, refs, a.timeout)
                elif attempt_mode == "generations":
                    raw = call_generations(base, key, a.model, prompt, size, a.timeout)
                else:
                    raw = call_chat(base, key, a.model, prompt, size, refs, a.timeout)
                return raw, attempt_mode
            except ApiError as e:
                msg = str(e)
                errors.append(f"{size} {attempt_mode}: {msg}")
                # 权限/模型问题换模式也没用，直接停
                if "no access to model" in msg or "Invalid token" in msg:
                    raise ApiError(msg)
                # 尺寸不被接受就换下一个尺寸
                if "size" in msg.lower() and size != sizes[-1]:
                    break
    raise ApiError("全部尝试失败 -> " + " | ".join(errors))


# ---------------------------------------------------------------- post

def fit_ratio(img: Image.Image, ratio: float, anchor: str) -> Image.Image:
    w, h = img.size
    cur = w / h
    if abs(cur - ratio) < 0.004:
        return img
    if cur > ratio:  # 太宽，裁左右
        nw = round(h * ratio)
        x0 = (w - nw) // 2
        return img.crop((x0, 0, x0 + nw, h))
    nh = round(w / ratio)  # 太高，裁上下
    y0 = 0 if anchor == "top" else (h - nh) // 2
    return img.crop((0, y0, w, y0 + nh))


def postprocess(raw: bytes, fmt: str):
    spec = LAYOUTS[fmt]
    src = Image.open(io.BytesIO(raw)).convert("RGB")
    shaped = fit_ratio(src, spec["ratio"], spec["anchor"])
    out = shaped.resize(spec["out"], Image.LANCZOS)
    thumb = out.resize(spec["thumb"], Image.LANCZOS) if spec["thumb"] else None
    return src.size, out, thumb


def slugify(a) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fa5]+", "", a.line1 + a.line2)[:16]
    return s or "cover"


def main():
    ap = argparse.ArgumentParser(description="viral-cover：公众号 2.35:1 + 小红书 3:4 封面生成")
    ap.add_argument("--format", choices=["wechat", "xhs", "bili", "both", "all"], default="both",
                    help="both=公众号+小红书（默认）；all=再加 B 站 4:3")
    ap.add_argument("--line1", required=True, help="第一行标题（深黑）")
    ap.add_argument("--line2", required=True, help="第二行标题（亮红 + 黄色刷线）")
    ap.add_argument("--line3", default="", help="第三行标题（已弃用：默认只出两行，不做副标）")
    ap.add_argument("--brand", default="阿星", help="左上角胶囊文字（按内容类型定：实操→阿星·AI实操，认知→阿星·AI认知或阿星；默认中性「阿星」）")
    ap.add_argument("--ui-shape", default="AI 聊天对话框", help="卡片形态：AI 聊天对话框 / 代码编辑器 / SaaS 后台 / 课程页")
    ap.add_argument("--portrait", help="人像参考图，作为 edits 输入")
    ap.add_argument("--ref", action="append", help="附加参考图（logo、界面截图），可重复")
    ap.add_argument("--outdir", default="./covers")
    ap.add_argument("--api-base", default=DEFAULT_BASE)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--mode", choices=["auto", "edits", "generations", "chat"], default="auto")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true", help="只打印 prompt，不调用接口")
    ap.add_argument("--mock", action="store_true", help="用本地合成图跑通裁切链路，不联网（自检用）")
    a = ap.parse_args()

    outdir = Path(a.outdir).expanduser()
    if not a.dry_run:
        outdir.mkdir(parents=True, exist_ok=True)
    formats = {"both": ["wechat", "xhs"], "all": ["wechat", "xhs", "bili"]}.get(a.format, [a.format])

    manifest = []
    for fmt in formats:
        prompt = build_prompt(fmt, a)
        if a.dry_run:
            print(f"\n===== {fmt} / {LAYOUTS[fmt]['req_size']} =====\n{prompt}\n")
            continue

        print(f"[{fmt}] 生成中 … model={a.model} size={LAYOUTS[fmt]['req_size']}", file=sys.stderr)
        t0 = time.time()
        raw, used = generate(a, fmt, prompt)
        src_size, out, thumb = postprocess(raw, fmt)

        base_name = f"封面_{LAYOUTS[fmt]['label']}_{slugify(a)}"
        out_path = outdir / f"{base_name}.png"
        out.save(out_path, optimize=True)
        saved = [str(out_path)]
        if thumb:
            t_path = outdir / f"{base_name}_{thumb.width}x{thumb.height}.png"
            thumb.save(t_path, optimize=True)
            saved.append(str(t_path))

        entry = {
            "format": fmt,
            "mode": used,
            "model": a.model,
            "req_size": LAYOUTS[fmt]["req_size"],
            "src_size": list(src_size),
            "out_size": list(out.size),
            "files": saved,
            "seconds": round(time.time() - t0, 1),
            "prompt": prompt,
        }
        manifest.append(entry)
        print(f"[{fmt}] 完成 {src_size} -> {out.size} ({used}, {entry['seconds']}s) -> {out_path}", file=sys.stderr)

    if a.dry_run:
        return

    (outdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(f for e in manifest for f in e["files"]))


if __name__ == "__main__":
    try:
        main()
    except ApiError as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        sys.exit(2)
