"""课程物料：课程软文、朋友圈、课程口播（剪辑版 + 提词器版）。

事实只认《课程事实总表》（只读）；写法规则在本仓库 rules/ 下，改规则不用改代码。
每次生成是一个“课程任务”，落在 outputs/课程/<时间>_<产品>/，状态写在 job.json。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .adapters.cli_runner import call_llm
from .mdutil import md_section
from .config import (
    PROJECT_ROOT,
    COURSE_FACTS_FILE,
    IP_PLAN_FILE,
    KNOWLEDGE_DIR,
    LAYOUT_CLI,
    OUTPUTS_DIR,
    RULES_DIR,
    WRITING_SKILL_FILE,
    engine_label,
)
from .adapters.media import sanitize_missing_images
from .stages import stage_block
from .store import slugify_zh
from .videoscript import ScriptBrief, extract_json_object, generate_video_script, render_spoken

COURSE_OUT_DIR = OUTPUTS_DIR / "课程"
KINDS = {
    "softpost": "课程软文",
    "moments": "朋友圈",
    "script": "课程口播",
}
PLATFORMS = ("视频号/抖音", "小红书", "公众号", "朋友圈")

_lock = threading.Lock()


# ---------- 读事实 ----------


def parse_course_facts(text: str) -> dict[str, Any]:
    """解析课程事实总表：产品线、全局口径、对外红线、待确认事项。"""
    updated = ""
    m = re.search(r"最后更新\*\*[:：]\s*([0-9-]+)", text)
    if m:
        updated = m.group(1)

    overview = md_section(text, r"1\.\s*产品线总览")
    products: list[dict[str, Any]] = []
    for line in overview.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("产品", "") or set(cells[0]) <= {"-"}:
            continue
        name = cells[0]
        detail = ""
        for sm in re.finditer(r"^###\s+2\.\d+\s+(.+)$", text, flags=re.M):
            if sm.group(1).strip().startswith(name):
                detail = md_section(text, re.escape(sm.group(0)[4:].strip()), level=3)
                break
        if "年卡" in name:
            detail += "\n\n" + md_section(text, r"3\.\s*AI 年卡四档")
        products.append(
            {
                "id": slugify_zh(name),
                "name": name,
                "price": cells[1],
                "original": cells[2] if cells[2] not in ("—", "-") else "",
                "status": cells[3],
                "detail": detail.strip(),
            }
        )
    return {
        "updated": updated,
        "global": md_section(text, r"0\.\s*全局口径"),
        "redlines": md_section(text, r"3\.6\s*规则红线", level=3),
        "links": md_section(text, r"5\.\s*链接清单"),
        "pending": md_section(text, r"6\.\s*待确认"),
        "products": products,
    }


COURSES_FILE = PROJECT_ROOT / "data" / "courses.json"
EDITABLE_FIELDS = ("price", "original", "period", "status", "enabled")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def load_courses() -> list[dict[str, Any]]:
    """读课程清单（价格、期次由阿星在总控台填，以它为准）。"""
    if not COURSES_FILE.exists():
        return []
    return json.loads(COURSES_FILE.read_text(encoding="utf-8")).get("courses", [])


def save_course(course_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    """改一门课的价格 / 原价 / 期次 / 状态 / 是否在卖；保存即视为阿星确认过。"""
    with _lock:
        doc = json.loads(COURSES_FILE.read_text(encoding="utf-8"))
        course = next((c for c in doc["courses"] if c["id"] == course_id), None)
        if not course:
            raise KeyError(f"课程清单里没有：{course_id}")
        for key in EDITABLE_FIELDS:
            if key in fields:
                val = fields[key]
                course[key] = bool(val) if key == "enabled" else str(val or "").strip()
        course["confirmed"] = True
        course["confirmed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        COURSES_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return course


def knowledge_path(rel: str) -> Path:
    """阿星AI知识付费/ 下的相对路径 → 绝对路径，拒绝越界。"""
    base = KNOWLEDGE_DIR.resolve()
    target = (base / rel).resolve()
    if base not in target.parents:
        raise ValueError(f"只能打开知识付费目录里的文件：{rel}")
    return target


def _html_text(raw: str) -> str:
    raw = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", raw, flags=re.I)
    raw = re.sub(r"<br\s*/?>|</(p|div|li|h\d|tr)>", "\n", raw, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _source_text(rel: str, limit: int = 7000) -> str:
    try:
        path = knowledge_path(rel)
    except ValueError:
        return ""
    if not path.is_file():
        return ""
    raw = path.read_text(encoding="utf-8", errors="ignore")
    return (_html_text(raw) if path.suffix.lower() in (".html", ".htm") else raw)[:limit]


def _fact_section(text: str, heading: str) -> str:
    if not heading:
        return ""
    for sm in re.finditer(r"^###\s+2\.\d+\s+(.+)$", text, flags=re.M):
        if sm.group(1).strip().startswith(heading):
            detail = md_section(text, re.escape(sm.group(0)[4:].strip()), level=3)
            if "年卡" in heading:
                detail += "\n\n" + md_section(text, r"3\.\s*AI 年卡四档")
            return detail.strip()
    return ""


def load_course_facts() -> dict[str, Any]:
    """课程清单（阿星填的价格期次）+ 课程事实总表（详述、口径、红线）+ 每门课的资料文件。"""
    if not COURSE_FACTS_FILE.exists():
        return {"ok": False, "error": f"未找到课程事实总表：{COURSE_FACTS_FILE}", "products": []}
    text = COURSE_FACTS_FILE.read_text(encoding="utf-8")
    facts = parse_course_facts(text)
    products = []
    for c in load_courses():
        images = []
        for rel in c.get("images", []):
            try:
                path = knowledge_path(rel)
            except ValueError:
                continue
            if path.exists():
                images.append({"rel": rel, "name": path.name, "is_page": path.suffix.lower() in (".html", ".htm")})
        products.append(
            {
                **c,
                "detail": _fact_section(text, c.get("fact_heading", "")),
                "images": images,
                "sources": [s for s in c.get("sources", []) if _source_text(s, 1)],
            }
        )
    facts.update({"ok": True, "path": str(COURSE_FACTS_FILE), "products": products})
    return facts


def _read(path: Path, limit: int = 8000) -> str:
    return path.read_text(encoding="utf-8")[:limit] if path.exists() else ""


def _about_me() -> str:
    readme = _read(KNOWLEDGE_DIR / "README.md", 30000)
    return md_section(readme, r"一、我是谁") or "（未找到“关于我”资料）"


def _ip_voice() -> str:
    """IP 说明书那一页：语气、用词、姿态。"""
    plan = _read(IP_PLAN_FILE, 200000)
    return md_section(plan, r"阿星 IP 说明书")[:5000]


def _sales_samples() -> str:
    sample_dir = KNOWLEDGE_DIR / "逼单内容"
    if not sample_dir.exists():
        return ""
    parts = [p.read_text(encoding="utf-8") for p in sorted(sample_dir.glob("*.md"))]
    return "\n\n---\n\n".join(parts)[:6000]


def _rules(name: str) -> str:
    return _read(RULES_DIR / name, 20000)


def _price_block(product: dict[str, Any]) -> str:
    rows = [
        f"- 现价：{product.get('price') or '（未填，不要写价格）'}",
        f"- 原价：{product.get('original') or '（无，不要写原价）'}",
        f"- 期次：{product.get('period') or '（未填，不要写第几期）'}",
        f"- 状态：{product.get('status') or '—'}",
    ]
    return "## 价格与期次（阿星在总控台填的，以这里为准；下面资料里的价格期次如有不同，一律以这里为准）\n" + "\n".join(rows)


def _fact_pack(facts: dict[str, Any], product: dict[str, Any]) -> str:
    """只给这一门课的事实；年卡的权益和红线只在卖年卡时给，免得被安到别的课上。"""
    is_card = "年卡" in product["name"]
    sources = "\n\n".join(
        f"### 资料：{rel}\n{_source_text(rel)}" for rel in product.get("sources", [])
    )
    return "\n\n".join(
        x
        for x in [
            f"# 本次要卖的产品：{product['name']}（下面的权益只属于这一门课）",
            _price_block(product),
            f"## 课程事实总表里的这门课\n\n{product.get('detail') or '（总表里没有这门课的小节，以下面的资料为准）'}",
            f"## 这门课的资料（话术、详情页、大纲；里面提到别的产品的权益不要安到这门课上）\n\n{sources}" if sources else "",
            facts.get("global", "").replace("涨价逻辑（对内，不讲给客户）", "对内口径（禁止写进任何对外文字）"),
            facts.get("redlines", "") if is_card else "",
            facts.get("links", ""),
            "## 关于阿星（背书只能从这里挑）\n\n" + _about_me(),
        ]
        if x
    )


# ---------- 模型调用（支持“当前 agent 自己写”） ----------


class PromptCaptured(Exception):
    """取写作包时抛出：带着完整的 system 和 prompt，不真正调模型。"""

    def __init__(self, prompt: str, system: str = "", json_mode: bool = False) -> None:
        super().__init__("prompt captured")
        self.prompt, self.system, self.json_mode = prompt, system, json_mode


def _llm(ctx: dict[str, Any], prompt: str, **kw: Any) -> str:
    """mode=capture：只拿写作包；mode=replay：用 agent 交回来的文字；否则调引擎。"""
    mode = ctx.get("mode")
    if mode == "capture":
        raise PromptCaptured(prompt, kw.get("system", ""), kw.get("json_mode", False))
    if mode == "replay":
        return ctx["replay_text"]
    kw.pop("engine", None)
    return call_llm(prompt, engine=ctx["engine"], **kw)


# ---------- 事实核对 ----------

# 对内口径和红线词：出现就标出来（不自动改，交给阿星决定）
BANNED = {
    "只增不减": "对内涨价口径，不能写给客户",
    "只升不降": "对内涨价口径，不能写给客户",
    "包会": "红线：不承诺包会",
    "包变现": "红线：不承诺变现",
    "包结果": "红线：不承诺结果",
    "躺赚": "红线词",
    "随叫随到": "红线：不承诺随叫随到",
    "秒回": "红线：不承诺秒回",
    "赋能": "空话",
}


def banned_hits(text: str) -> list[dict[str, str]]:
    """固定违禁词检查：词前面同一小句里紧挨着“不/没/别/无”的算否定用法（如“不包会”），跳过。"""
    hits = []
    for sentence in re.split(r"(?<=[。！？!?\n])", text):
        for word, why in BANNED.items():
            for m in re.finditer(re.escape(word), sentence):
                clause = re.split(r"[，,；;：:]", sentence[: m.start()])[-1]
                if re.search(r"[不没别无][^不没别无]{0,2}$", clause):
                    continue
                hits.append({"quote": sentence.strip()[:80], "problem": f"{why}（如果是在否定它，可以忽略）"})
                break
    return hits


def _fact_check(text: str, ctx: dict[str, Any]) -> list[dict[str, str]]:
    """让模型对照事实表找出没有依据的说法（编的案例、数字、别的课的权益）。"""
    prompt = f"""你是事实核对员。下面是一段要发出去的卖课文字，和这门课唯一可用的事实资料。
找出文字里所有【事实资料里没有依据】的具体说法：编出来的学员故事或某次直播里发生的事、资料里没有的数字、把别的产品的权益说成这门课的、夸大的背书、承诺结果的话。
语气、观点、比喻不算问题。资料里有的不要报。

只输出一个 json 对象：{{"issues": [{{"quote": "原文里有问题的那句（原样摘出）", "problem": "为什么没依据"}}]}}，没有问题就给空数组。

### 事实资料
{_fact_pack(ctx['facts'], ctx['product'])}

### 阿星本次自己给的角度和素材（也算有依据）
{ctx.get('notes') or '无'}

### 要核对的文字
{text[:12000]}
"""
    try:
        raw = call_llm(prompt, engine=ctx.get("check_engine") or ctx["engine"], timeout=240, json_mode=True, effort="high")
        issues = extract_json_object(raw).get("issues") or []
    except Exception as e:  # noqa: BLE001
        return [{"quote": "", "problem": f"自动核对没跑成：{e}"}]
    return [
        {"quote": str(i.get("quote") or "").strip(), "problem": str(i.get("problem") or "").strip()}
        for i in issues
        if isinstance(i, dict) and (i.get("quote") or i.get("problem"))
    ]


def check_output(text: str, ctx: dict[str, Any]) -> list[dict[str, str]]:
    """违禁词 + 模型核对，合并去重。"""
    seen, out = set(), []
    for issue in banned_hits(text) + _fact_check(text, ctx):
        key = issue["quote"]
        if key and key in seen:
            continue
        seen.add(key)
        out.append(issue)
    return out


# ---------- 任务存取 ----------


def _job_file(job_dir: Path) -> Path:
    return job_dir / "job.json"


def _save_job(job_dir: Path, job: dict[str, Any]) -> None:
    job["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tmp = job_dir / "job.json.tmp"
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_job_file(job_dir))


def _update_job(job_dir: Path, **changes: Any) -> dict[str, Any]:
    with _lock:
        job = json.loads(_job_file(job_dir).read_text(encoding="utf-8"))
        for key, val in changes.items():
            if isinstance(val, dict) and isinstance(job.get(key), dict):
                job[key].update(val)
            else:
                job[key] = val
        _save_job(job_dir, job)
        return job


def list_jobs(limit: int = 50) -> list[dict[str, Any]]:
    """列出课程任务（新的在前）。"""
    if not COURSE_OUT_DIR.exists():
        return []
    jobs = []
    for d in sorted(COURSE_OUT_DIR.iterdir(), reverse=True):
        f = _job_file(d)
        if d.is_dir() and f.exists():
            try:
                jobs.append(json.loads(f.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
        if len(jobs) >= limit:
            break
    return jobs


def get_job_dir(job_id: str) -> Path:
    """按任务编号拿目录，拒绝越界路径。"""
    d = (COURSE_OUT_DIR / job_id).resolve()
    if COURSE_OUT_DIR.resolve() not in d.parents or not _job_file(d).exists():
        raise KeyError(f"课程任务不存在：{job_id}")
    return d


# ---------- 三种物料 ----------


def _copy_images(job_dir: Path, product: dict[str, Any]) -> list[str]:
    """把这门课的真实配图拷进任务的 _资源/，返回可嵌入的相对路径（排版时图片能正常显示）。"""
    assets = job_dir / "_资源"
    out = []
    for img in product.get("images", []):
        src = knowledge_path(img["rel"])
        if src.suffix.lower() not in IMAGE_EXTS:
            continue
        assets.mkdir(exist_ok=True)
        dest = assets / src.name
        if not dest.exists():
            shutil.copy2(src, dest)
        out.append(f"_资源/{src.name}")
    return out


def _image_menu(product: dict[str, Any]) -> str:
    return "\n".join(f"- {img['rel']}" for img in product.get("images", [])) or "（这门课没有现成配图）"


def _write_softpost(job_dir: Path, ctx: dict[str, Any]) -> dict[str, Any]:
    product = ctx["product"]
    skill = _read(WRITING_SKILL_FILE, 20000)
    images = _copy_images(job_dir, product)
    image_block = (
        "这门课现成的真实配图（选 2–4 张放在合适段落，路径原样用 `![图说](路径)`；不要编别的图片路径）：\n"
        + "\n".join(f"- `{rel}`" for rel in images)
        if images
        else "这门课没有现成配图，需要图的地方写 `[[待补配图：拍什么]]`。"
    )
    prompt = f"""请写一篇课程软文（公众号推文），卖下面这一门课。

{_rules("课程软文规则.md")}

### 阿星的写作规范（语言和开头结尾按它来；结构以上面的软文规则为准）
{skill}

### 阿星的 IP 说明书（语气、用词、姿态）
{_ip_voice()}

### 以前写过的卖课内容（只学结构和口吻，事实以事实表为准）
{_sales_samples()}

### 事实（唯一来源）
{_fact_pack(ctx['facts'], product)}

### 本次要求
- 发布平台：{ctx['platform']}
- 阿星补充的角度或素材：{ctx['notes'] or '无'}

{stage_block(ctx.get('stage', ''))}
- 1200~2000 字，第一行 `# 标题`，再给 3 个备选标题放在文末“备选标题”小节。
- 正文编号手敲 `1、2、3、`，单独成段的金句用 `==…==`。
- {image_block}
- 直接输出 Markdown，不要解释。
"""
    md = _llm(ctx, prompt, timeout=360, effort=ctx.get("effort", "")).strip()
    m = re.match(r"^```(?:markdown|md)?\s*\n([\s\S]*?)\n```\s*$", md)
    if m:
        md = m.group(1).strip()
    md, _ = sanitize_missing_images(md + "\n", job_dir)
    path = job_dir / "课程软文.md"
    path.write_text(md, encoding="utf-8")
    files = {"softpost_file": path.name, "softpost_images": [r for r in images if r in md]}
    if LAYOUT_CLI.exists() and shutil.which("node"):
        html = job_dir / "课程软文_排版.html"
        subprocess.run(
            ["node", str(LAYOUT_CLI), str(path), "-o", str(html)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if html.exists():
            files["softpost_html"] = html.name
    files["_check_text"] = md
    return files


def _write_moments(job_dir: Path, ctx: dict[str, Any]) -> dict[str, Any]:
    product = ctx["product"]
    count = ctx.get("count") or 5
    prompt = f"""请为下面这门课写 {count} 条朋友圈文案，每条换一个角度。

{_rules("朋友圈规则.md")}

### 阿星的 IP 说明书（语气、用词、姿态）
{_ip_voice()}

### 事实（唯一来源）
{_fact_pack(ctx['facts'], product)}

阿星补充的角度或素材：{ctx['notes'] or '无'}

{stage_block(ctx.get('stage', ''))}

### 现成的配图（相对路径）
{_image_menu(product)}

配图：优先从上面的现成配图里选一个最贴这条的，把路径原样填进 image_file；都不合适就把 image_file 留空，在 image 里写要拍什么（真实截图、现场照片）。
只输出一个 json 对象：{{"posts": [{{"angle": "角度", "text": "正文", "image_file": "现成配图路径或空", "image": "配图说明"}}]}}
"""
    raw = _llm(ctx, prompt, timeout=300, json_mode=True, effort=ctx.get("effort", ""))
    posts = [
        {
            "angle": str(p.get("angle") or "").strip(),
            "text": str(p.get("text") or "").strip(),
            "image": str(p.get("image") or "").strip(),
            "image_file": str(p.get("image_file") or "").strip(),
        }
        for p in (extract_json_object(raw).get("posts") or [])
        if isinstance(p, dict) and str(p.get("text") or "").strip()
    ]
    if not posts:
        raise RuntimeError("朋友圈文案为空")
    valid = {img["rel"] for img in product.get("images", [])}
    for post in posts:
        if post["image_file"] not in valid:
            post["image_file"] = ""  # 模型编的路径不认
    lines = [f"# 朋友圈文案：{product['name']}", ""]
    for i, p in enumerate(posts, 1):
        lines += [f"## {i}. {p['angle'] or '—'}", "", p["text"], "", f"配图：{p['image_file'] or p['image'] or '—'}", ""]
    path = job_dir / "朋友圈.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    (job_dir / ".朋友圈.json").write_text(
        json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "moments_file": path.name,
        "moments": posts,
        "_check_text": "\n\n".join(f"{i}. {p['text']}" for i, p in enumerate(posts, 1)),
    }


def _write_script(job_dir: Path, ctx: dict[str, Any]) -> dict[str, Any]:
    product = ctx["product"]
    platform = ctx["platform"]
    money_rule = (
        "小红书版：不说价格、不谈钱，行动指令说“评论区 / 私信”。"
        if platform == "小红书"
        else "可以说现价和原价各一次，放在结尾行动指令前。"
    )
    brief = ScriptBrief(
        title=f"{product['name']}：课程短视频口播",
        source_label="课程事实",
        source_text=_fact_pack(ctx["facts"], product)
        + "\n\n## 阿星的 IP 说明书\n\n"
        + _ip_voice()
        + "\n\n## 以前写过的卖课口播（只学结构和口吻）\n\n"
        + _sales_samples(),
        shooting="阿星对镜头说（人-全屏 / 人-半屏为主），讲到课程内容时可以切课程页面、直播回放或学员作品的录屏（人-小头像），价格和关键数字用巨字。",
        structure_hint="不套固定结构，按这门课的资料和选定的用户阶段，自己决定怎么讲最能打动这个人；要讲清谁适合、谁不适合。",
        target_seconds=int(ctx.get("seconds") or 60),
        extra_rules=f"发布平台：{platform}。{money_rule}\n阿星补充的角度或素材：{ctx['notes'] or '无'}\n"
        + stage_block(ctx.get("stage", "")) + "\n"
        + _rules("课程软文规则.md"),
    )
    res = generate_video_script(
        brief,
        engine=ctx["engine"],
        out_dir=job_dir,
        prefix="课程口播",
        effort=ctx.get("effort", ""),
        llm=lambda prompt, **kw: _llm(ctx, prompt, **kw),
        label=ctx.get("written_label", ""),
    )
    return {
        "script_file": res["teleprompter_file"],
        "script_table_file": res["table_file"],
        "script_chars": res["chars"],
        "script_seconds": res["seconds"],
        "script_missing": res["missing"],
        "_check_text": render_spoken(json.loads((job_dir / res["json_file"]).read_text(encoding="utf-8"))),
    }


WRITERS = {"softpost": _write_softpost, "moments": _write_moments, "script": _write_script}


def _run_kind(job_dir: Path, kind: str, ctx: dict[str, Any]) -> None:
    t0 = time.monotonic()
    _update_job(job_dir, status={kind: "running"})
    try:
        files = WRITERS[kind](job_dir, ctx)
        check_text = files.pop("_check_text", "")
        _update_job(
            job_dir,
            status={kind: "checking"},
            files=files,
            written_by={kind: ctx.get("written_label") or engine_label(ctx["engine"], ctx.get("effort", ""))},
            checked_by={kind: engine_label(ctx.get("check_engine") or ctx["engine"]) + " 全力核对" if check_text else ""},
            write_seconds={kind: round(time.monotonic() - t0, 1)},
        )
        issues = check_output(check_text, ctx) if check_text and not ctx.get("skip_check") else []
        _update_job(
            job_dir,
            status={kind: "done"},
            checks={kind: issues},
            durations={kind: round(time.monotonic() - t0, 1)},
        )
    except Exception as e:  # noqa: BLE001
        _update_job(job_dir, status={kind: "error"}, errors={kind: str(e)})


def start_job(
    product_id: str,
    kinds: list[str],
    engine: str,
    platform: str = "视频号/抖音",
    notes: str = "",
    seconds: int = 60,
    background: bool = True,
    effort: str = "",
    stage: str = "",
) -> dict[str, Any]:
    """建一个课程任务，后台并发生成所选物料。"""
    facts = load_course_facts()
    if not facts.get("ok"):
        raise RuntimeError(facts.get("error") or "课程事实总表不可用")
    product = next((p for p in facts["products"] if p["id"] == product_id), None)
    if not product:
        raise KeyError(f"总表里没有这个产品：{product_id}")
    kinds = [k for k in kinds if k in KINDS] or list(KINDS)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    job_id = f"{stamp}_{product['id']}"
    job_dir = COURSE_OUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    job = {
        "id": job_id,
        "product": {k: product.get(k, "") for k in ("id", "name", "price", "original", "period", "status", "confirmed")},
        "sources_used": product.get("sources", []),
        "facts_updated": facts.get("updated", ""),
        "kinds": kinds,
        "engine": engine_label(engine, effort),
        "engine_key": engine,
        "effort": effort,
        "seconds": seconds,
        "stage": stage,
        "platform": platform,
        "notes": notes,
        "status": {k: "pending" for k in kinds},
        "files": {},
        "errors": {},
        "checks": {},
        "written_by": {},
        "checked_by": {},
        "write_seconds": {},
        "durations": {},
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _lock:
        _save_job(job_dir, job)

    ctx = {
        "facts": facts,
        "product": product,
        "engine": engine,
        "platform": platform,
        "notes": notes.strip(),
        "seconds": seconds,
        "effort": effort,
        "stage": stage,
    }
    stage_block(stage)  # 阶段写错了先报错，不建任务
    threads = [threading.Thread(target=_run_kind, args=(job_dir, k, ctx), daemon=True) for k in kinds]
    for t in threads:
        t.start()
    if not background:
        for t in threads:
            t.join()
    return json.loads(_job_file(job_dir).read_text(encoding="utf-8"))


def retry_kind(job_id: str, kind: str, background: bool = True) -> dict[str, Any]:
    """用原参数重跑某一种物料（事实表按最新的读）。"""
    if kind not in KINDS:
        raise ValueError(f"未知物料：{kind}")
    job_dir = get_job_dir(job_id)
    job = json.loads(_job_file(job_dir).read_text(encoding="utf-8"))
    facts = load_course_facts()
    product = next((p for p in facts.get("products", []) if p["id"] == job["product"]["id"]), None)
    if not product:
        raise KeyError(f"总表里已经没有这个产品：{job['product']['name']}")
    if kind not in job["kinds"]:
        _update_job(job_dir, kinds=[*job["kinds"], kind])
    _update_job(job_dir, errors={kind: ""})
    ctx = {
        "facts": facts,
        "product": product,
        "engine": job.get("engine_key") or "deepseek",
        "platform": job.get("platform") or PLATFORMS[0],
        "notes": job.get("notes") or "",
        "seconds": job.get("seconds") or 60,
        "effort": job.get("effort", ""),
        "stage": job.get("stage", ""),
    }
    t = threading.Thread(target=_run_kind, args=(job_dir, kind, ctx), daemon=True)
    t.start()
    if not background:
        t.join()
    return json.loads(_job_file(job_dir).read_text(encoding="utf-8"))


# ---------- 当前 agent 自己写：取写作包 → agent 写 → 交回来 ----------


def _agent_ctx(product_id: str, platform: str, notes: str, seconds: int, stage: str = "") -> dict[str, Any]:
    facts = load_course_facts()
    if not facts.get("ok"):
        raise RuntimeError(facts.get("error") or "课程事实总表不可用")
    product = next((p for p in facts["products"] if p["id"] == product_id), None)
    if not product:
        raise KeyError(f"课程清单里没有：{product_id}")
    return {"facts": facts, "product": product, "engine": "deepseek", "platform": platform,
            "notes": notes.strip(), "seconds": seconds, "effort": "", "stage": stage}


OUTPUT_FORMAT_HINT = {
    "softpost": "交回一个 Markdown 文件（第一行 `# 标题`）。",
    "moments": "交回一个 JSON 文件，格式见写作包末尾（posts 数组）。",
    "script": "交回一个 JSON 文件，格式见写作包末尾（segments / missing）；系统会据此生成剪辑版和提词器版。",
}


def build_brief(
    product_id: str, kind: str, platform: str = PLATFORMS[0], notes: str = "", seconds: int = 60, stage: str = ""
) -> str:
    """生成给 agent 自己写的写作包：和后台调模型时一模一样的规则、事实、素材。"""
    if kind not in KINDS:
        raise ValueError(f"未知物料：{kind}（softpost / moments / script）")
    ctx = _agent_ctx(product_id, platform, notes, seconds, stage)
    ctx["mode"] = "capture"
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        try:
            WRITERS[kind](Path(tmp), ctx)
        except PromptCaptured as cap:
            head = f"# 写作包：{ctx['product']['name']} · {KINDS[kind]}（{platform}）\n\n"
            head += f"> 写完后：{OUTPUT_FORMAT_HINT[kind]}再运行 `./axing course import {product_id} --kind {kind} --file <你写的文件> --by <你是谁>`。\n\n"
            system = f"## 系统规则\n\n{cap.system}\n\n" if cap.system else ""
            return head + system + "## 任务\n\n" + cap.prompt
    raise RuntimeError("没取到写作包")


def import_output(
    product_id: str,
    kind: str,
    text: str,
    by: str,
    platform: str = PLATFORMS[0],
    notes: str = "",
    seconds: int = 60,
    check: bool = True,
    stage: str = "",
) -> dict[str, Any]:
    """收下 agent 自己写的物料：按同样的规则落盘（排版、两版口播），记“用什么写的”，再做事实核对。"""
    if kind not in KINDS:
        raise ValueError(f"未知物料：{kind}")
    ctx = _agent_ctx(product_id, platform, notes, seconds, stage)
    ctx.update({"mode": "replay", "replay_text": text, "written_label": engine_label(f"agent:{by}")})
    if not check:
        ctx["skip_check"] = True
    product = ctx["product"]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    job_dir = COURSE_OUT_DIR / f"{stamp}_{product['id']}"
    job_dir.mkdir(parents=True, exist_ok=False)
    job = {
        "id": job_dir.name,
        "product": {k: product.get(k, "") for k in ("id", "name", "price", "original", "period", "status", "confirmed")},
        "sources_used": product.get("sources", []),
        "kinds": [kind], "engine": ctx["written_label"], "engine_key": f"agent:{by}", "effort": "",
        "seconds": seconds, "platform": platform, "notes": notes, "stage": stage,
        "status": {kind: "pending"}, "files": {}, "errors": {}, "checks": {},
        "written_by": {}, "checked_by": {}, "write_seconds": {}, "durations": {},
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _lock:
        _save_job(job_dir, job)
    _run_kind(job_dir, kind, ctx)
    return json.loads(_job_file(job_dir).read_text(encoding="utf-8"))
