"""脚本库：把散在各仓库的口播 / 提词器 / 剪辑脚本收到一处，按作品分组，一键打开开录。

只读扫描 projects.json 里登记的项目目录；不在扫描结果里的路径一律不给读，防越界。
还没有〔〕提词器版的脚本（比如表格版），可以一键生成一份放到本仓库 outputs/脚本/，不改原仓库。
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import CODE_ROOT, OUTPUTS_DIR
from .workspace import load_projects, project_path

NAME_HINTS = ("提词器", "口播", "脚本", "teleprompter")
SKIP_DIRS = {"skills", "node_modules", ".git", "workbuddy课程", "素材", "_资源", "references", "__pycache__", ".state",
             "03_原始文章", "06_他人文章分析", "_写作包", "rules"}
SUFFIXES = {".txt", ".md"}
CONVERT_DIR = OUTPUTS_DIR / "脚本"


def _walk(root: Path, max_depth: int = 6) -> list[Path]:
    out: list[Path] = []

    def visit(d: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = list(d.iterdir())
        except OSError:
            return
        for e in entries:
            if e.name.startswith(".") or e.name in SKIP_DIRS:
                continue
            if e.is_dir():
                visit(e, depth + 1)
            elif e.suffix.lower() in SUFFIXES and any(h in e.name.lower() for h in NAME_HINTS) and "要求" not in e.name:
                out.append(e)

    visit(root, 0)
    return out


def _work_titles(vibe_root: Path) -> dict[str, str]:
    readme = vibe_root / "works" / "README.md"
    if not readme.exists():
        return {}
    return {slug: title for title, slug in re.findall(r"\[([^\]]+)\]\(([\w-]+)/\)", readme.read_text(encoding="utf-8"))}


def _topic(path: Path, proj: dict[str, Any], works: dict[str, str]) -> str:
    """这份脚本属于哪个作品 / 主题。"""
    parts = path.relative_to(project_path(proj)).parts
    if "works" in parts and len(parts) > parts.index("works") + 1:
        slug = parts[parts.index("works") + 1]
        return works.get(slug, slug)
    if "outputs" in parts and len(parts) > parts.index("outputs") + 1:
        folder = parts[-2]
        return re.sub(r"^\d{8}-\d{6}_", "", folder)
    for v in proj.get("videos", []):
        if v["script"] == str(path.relative_to(project_path(proj))):
            return proj["name"]
    return path.parent.name if path.parent != project_path(proj) else proj["name"]


def _kind(name: str) -> str:
    if "提词器" in name or "teleprompter" in name.lower():
        return "提词器（自由版）" if "自由" in name else "提词器"
    if "剪辑" in name:
        return "剪辑脚本"
    return "脚本"


_cache: dict[str, Any] = {"at": 0.0, "items": []}


def list_scripts(fresh: bool = False) -> list[dict[str, Any]]:
    """所有登记项目里的脚本，最近改过的在前（扫描结果缓存 15 秒）。"""
    import time

    if not fresh and time.time() - _cache["at"] < 15:
        return _cache["items"]
    items = []
    for proj in load_projects():
        root = project_path(proj)
        if not root.exists():
            continue
        works = _work_titles(root) if proj.get("works") else {}
        for f in _walk(root):
            st = f.stat()
            rel = str(f.relative_to(CODE_ROOT)) if CODE_ROOT in f.parents else str(f)
            items.append(
                {
                    "id": hashlib.sha1(rel.encode()).hexdigest()[:10],
                    "path": rel,
                    "name": f.name,
                    "project": proj["name"],
                    "topic": _topic(f, proj, works),
                    "kind": _kind(f.name),
                    "has_cues": "〔" in f.read_text(encoding="utf-8", errors="ignore")[:4000],
                    "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                }
            )
    _cache.update(at=time.time(), items=sorted(items, key=lambda i: i["mtime"], reverse=True))
    return _cache["items"]


def resolve_script(rel: str) -> Path:
    """只认脚本库扫描到的路径。"""
    if rel not in {i["path"] for i in list_scripts()} and rel not in {i["path"] for i in list_scripts(fresh=True)}:
        raise ValueError("脚本库里没有这个文件")
    return CODE_ROOT / rel


def scripts_for(paths_or_dirs: list[Path]) -> list[str]:
    """给待办用：某个作品的视频目录 / 脚本文件 → 脚本库里的相对路径（提词器优先）。"""
    rels = []
    for p in paths_or_dirs:
        files = sorted(p.iterdir()) if p.is_dir() else [p]
        for f in files:
            if f.is_file() and f.suffix.lower() in SUFFIXES and CODE_ROOT in f.parents:
                rels.append(str(f.relative_to(CODE_ROOT)))
    return sorted(rels, key=lambda r: (_kind(Path(r).name) != "提词器", "自由" in r, not r.endswith(".txt"), r))


def convert_dir_for(title: str) -> Path:
    """某个视频的〔〕提词器版放在哪：outputs/脚本/<视频名>/（括号后的说明不算进名字）。"""
    name = re.split(r"[（(]", title.strip())[0]
    return CONVERT_DIR / (re.sub(r"[\\/:*?\"<>|\s]+", "", name)[:40] or "未命名")


def gather_background(src: Path, limit: int = 30000) -> list[tuple[str, str]]:
    """这条视频的全部背景资料：作品说明、公众号文章、开发记录、产品文档……越全模型写得越好。

    - vibecoding 作品（works/<作品>/…）：README、article/*.md、devlog、topic / spec
    - 其他项目：所在仓库的 README 和 docs/PRD.md
    """
    parts = src.parts
    files: list[Path] = []
    if "works" in parts and len(parts) > parts.index("works") + 1:
        work = Path(*parts[: parts.index("works") + 2])
        files += [work / "README.md", *sorted((work / "article").glob("*.md")), work / "devlog.md",
                  work / "topic.json", work / "spec.json"]
    else:
        for proj in load_projects():
            root = project_path(proj)
            if root in src.parents:
                files += [root / "README.md", root / "docs" / "PRD.md"]
                break
    out, total = [], 0
    for f in files:
        if not f.is_file() or f == src:
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")[: max(0, limit - total)]
        if not text:
            break
        out.append((str(f.relative_to(CODE_ROOT)) if CODE_ROOT in f.parents else f.name, text))
        total += len(text)
    return out


def convert_to_teleprompter(
    rel: str, engine: str, seconds: int = 60, notes: str = "", title: str = "", focus: str = ""
) -> dict[str, Any]:
    """按作品的完整背景资料重新写口播（〔〕提词器版 + 剪辑版），放在本仓库 outputs/脚本/<视频名>/，不动原文件。

    旧脚本只当参考：告诉模型录屏时页面上能点哪些地方，说法和结构不沿用。
    """
    from .adapters.script import build_article_brief
    from .videoscript import generate_video_script

    src = resolve_script(rel)
    old = src.read_text(encoding="utf-8")
    item = next(i for i in list_scripts() if i["path"] == rel)
    title = re.split(r"[（(]", (title or item["topic"]).strip())[0].strip() or item["topic"]
    background = gather_background(src)
    pack = "\n\n".join(f"## {name}\n{text}" for name, text in background)
    pack += (
        "\n\n## 旧版口播（只用来知道录屏时页面上能操作哪些地方；说法、结构、开头都不要沿用）\n"
        + (f"（原文件里有多个版本，只看「{focus}」那一版）\n" if focus else "")
        + old[:8000]
    )
    brief = build_article_brief(title, pack)
    brief.source_label = "作品资料"
    brief.target_seconds = seconds
    brief.extra_rules = (
        "请根据上面的作品资料重新构思、重新写这条口播，不要照着旧版改。"
        "先想清楚观众为什么要停下来看、这个作品对他有什么意思，再决定开头和顺序。"
        "录屏操作只能写作品里真实存在的功能。\n" + notes
    )
    res_extra = {"background": [name for name, _ in background]}
    out_dir = convert_dir_for(title)
    res = generate_video_script(brief, engine=engine, out_dir=out_dir, prefix=f"{out_dir.name}_录屏")
    _cache["at"] = 0.0
    res["dir"] = str(out_dir.relative_to(CODE_ROOT))
    res["teleprompter_path"] = f"{res['dir']}/{res['teleprompter_file']}"
    res.update(res_extra)
    return res


# ---------- 删除旧版本（移到废纸篓，不是彻底删） ----------

TRASH = Path("~/.Trash").expanduser()
PROTECTED = {"xmas-2026/docs/短视频脚本.md"}  # 里面还有标题备选、话题标签，不只是旧脚本


def trash_script(rel: str) -> str:
    """把一份脚本移到 macOS 废纸篓（能从废纸篓放回去）；带同名的结构化 JSON 一起移。"""
    if rel in PROTECTED:
        raise ValueError(f"{rel} 里还有标题和话题标签，不删")
    src = resolve_script(rel)
    TRASH.mkdir(exist_ok=True)
    moved = []
    for f in [src, *_sidecars(src)]:
        if f.exists():
            dest = TRASH / f.name
            if dest.exists():
                dest = TRASH / f"{f.stem}_{datetime.now():%H%M%S}{f.suffix}"
            f.rename(dest)
            moved.append(f.name)
    _cache["at"] = 0.0
    return "、".join(moved)


def _sidecars(f: Path) -> list[Path]:
    """总控台生成的“<前缀>_提词器.txt / _剪辑版.md”旁边的结构化 JSON（.<前缀>.json）。"""
    for tag in ("_提词器", "_剪辑版"):
        if f.stem.endswith(tag):
            return [f.parent / f".{f.stem[: -len(tag)]}.json"]
    return []


def latest_keep(items: list[dict[str, Any]]) -> set[str]:
    """一个作品里要保留的：最新的那份提词器（不选自由版）+ 跟它同一批生成的剪辑版。"""
    tele = [i for i in items if i["kind"] == "提词器"] or items
    newest = max(tele, key=lambda i: i["mtime"])
    keep = {newest["path"]}
    if newest["name"].endswith("_提词器.txt"):
        keep.add(newest["path"][: -len("_提词器.txt")] + "_剪辑版.md")
    return keep


def cleanup_topic(topic: str, dry_run: bool = True) -> dict[str, Any]:
    """一个作品只留最新版本，其余移到废纸篓。dry_run=True 只列出来不动。"""
    items = [i for i in list_scripts(fresh=True) if i["topic"] == topic]
    if not items:
        raise KeyError(f"脚本库里没有这个作品：{topic}")
    keep = latest_keep(items)
    drop = [i["path"] for i in items if i["path"] not in keep and i["path"] not in PROTECTED]
    if not dry_run:
        for rel in drop:
            trash_script(rel)
    return {"topic": topic, "keep": sorted(keep & {i["path"] for i in items}), "drop": drop, "done": not dry_run}
