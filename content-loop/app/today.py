"""今天该干什么：从各仓库已有的计划、清单和代码变动里自动挑待办（不调模型，可解释）。

来源（都在 projects.json 里登记，每条待办都写明出处）：
- schedule：带日期的计划表（如 vibe-random 的 4 周日程、IP 总方案的近期安排），按今天落在哪一行挑。
- checklist：项目清单里没勾的项（如 xmas 收尾清单）。
- 还没拍：vibecoding 作品有视频脚本，但 starvideo/制作/ 里没有对应目录。
- 今天的代码变动：今天的提交和今天改过还没提交的文件。
勾掉的待办记在 .state/today.json，只影响看板，不改原文件。
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, STARVIDEO_MAKE_DIR, STATE_DIR
from .mdutil import md_section
from .scripts import convert_dir_for, scripts_for
from .workspace import load_projects, parse_checklist, project_path

TODAY_STATE = STATE_DIR / "today.json"
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})")


def _item_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]


def _to_date(month: int, day: int, today: date) -> date:
    year = today.year
    if month - today.month > 6:
        year -= 1
    elif today.month - month > 6:
        year += 1
    return date(year, month, day)


def parse_date_cell(cell: str, today: date) -> tuple[date, date] | None:
    """“11/28”“12/1 这周”“11/30–12/1”“**12/15**”→ (开始, 结束)；“每天”→ 今天；认不出返回 None。"""
    text = re.sub(r"\*|`", "", cell)
    if "每天" in text:
        return today, today
    found = _DATE.findall(text)
    if not found:
        return None
    try:
        start = _to_date(int(found[0][0]), int(found[0][1]), today)
        end = _to_date(int(found[-1][0]), int(found[-1][1]), today) if len(found) > 1 else start
        short = re.search(r"\d{1,2}/\d{1,2}\s*[–—~-]\s*(\d{1,2})(?!\s*/)", text)  # 12/1–5
        if len(found) == 1 and short:
            end = date(start.year, start.month, int(short.group(1)))
    except ValueError:
        return None
    if "这周" in text or "本周" in text:
        end = start + timedelta(days=6)
    return start, max(start, end)


def schedule_rows(text: str, today: date) -> list[dict[str, Any]]:
    """找出所有第一列是日期的 Markdown 表格行。"""
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.strip().startswith("|"):
            continue
        span = parse_date_cell(cells[0], today)
        if not span:
            continue
        what = "；".join(c for c in cells[1:] if c and c not in ("—", "-"))
        if what:
            rows.append({"when": re.sub(r"\*", "", cells[0]), "start": span[0], "end": span[1], "text": re.sub(r"\*\*", "", what)})
    return rows


def _git(path: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=8)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def todays_changes(path: Path, today: date) -> dict[str, Any]:
    """今天的提交（所有分支）和今天改过、还没提交的文件。"""
    since = datetime.combine(today, datetime.min.time()).strftime("%Y-%m-%d %H:%M")
    commits = [ln for ln in _git(path, "log", "--all", f"--since={since}", "--format=%h %s").splitlines() if ln]
    touched = []
    start_ts = datetime.combine(today, datetime.min.time()).timestamp()
    for ln in _git(path, "status", "--porcelain").splitlines():
        rel = ln[3:].strip().strip('"')
        f = path / rel
        try:
            if f.exists() and f.stat().st_mtime >= start_ts:
                touched.append(rel)
        except OSError:
            continue
    return {"commits": commits[:8], "touched": touched[:8]}


def unfilmed_works(vibe_dir: Path, make_dir: Path = STARVIDEO_MAKE_DIR) -> list[dict[str, str]]:
    """有视频脚本、但 starvideo/制作/ 里没有对应目录的 vibecoding 作品。"""
    readme = vibe_dir / "works" / "README.md"
    if not readme.exists():
        return []
    made = " ".join(p.name.lower() for p in make_dir.iterdir()) if make_dir.exists() else ""
    out = []
    for title, slug in re.findall(r"\[([^\]]+)\]\(([\w-]+)/\)", readme.read_text(encoding="utf-8")):
        has_script = (vibe_dir / "works" / slug / "video").is_dir()
        if title.lower() in made or slug.lower() in made:
            continue
        out.append({"title": title, "slug": slug, "has_script": has_script})
    return out


def _latest_first(updated: Path, original: Path) -> list[str]:
    """按新规则更新过的脚本（outputs/脚本/<作品>/）排前面，原仓库里的旧版排后面。"""
    first = scripts_for([updated]) if updated.exists() else []
    rest = scripts_for([original]) if original.exists() else []
    return first + [r for r in rest if r not in first]


def _load_done() -> dict[str, Any]:
    if TODAY_STATE.exists():
        try:
            return json.loads(TODAY_STATE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"done": {}}


def mark_done(item_id: str, done: bool = True) -> None:
    """勾掉 / 取消勾掉一条待办（只记在看板）。"""
    state = _load_done()
    state.setdefault("done", {})
    if done:
        state["done"][item_id] = datetime.now().strftime("%Y-%m-%d %H:%M")
    else:
        state["done"].pop(item_id, None)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TODAY_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def add_manual(text: str, scripts: list[str] | None = None, source: str = "", when: str = "") -> dict[str, Any]:
    """手动加一条待办（比如 agent 做完一篇文章后，把“拍板 / 录口播”加进来）。"""
    text = text.strip()
    if not text:
        raise ValueError("待办内容不能为空")
    state = _load_done()
    item = {"text": text, "scripts": scripts or [], "source": source or "手动添加",
            "when": when or date.today().isoformat(), "added_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    state.setdefault("manual", []).append(item)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TODAY_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return item


def build_today(today: date | None = None) -> dict[str, Any]:
    """汇总今天的待办，并按优先级挑出建议先做的几件。"""
    today = today or date.today()
    done = _load_done().get("done", {})
    items: list[dict[str, Any]] = []
    changes = []

    def add(kind: str, text: str, source: str, score: int, when: str = "", project: str = "",
            scripts: list[str] | None = None) -> None:
        iid = _item_id(kind, source, text)
        items.append(
            {"id": iid, "kind": kind, "text": text, "source": source, "when": when,
             "project": project, "score": score, "done": iid in done, "scripts": scripts or []}
        )

    for m in _load_done().get("manual", []):
        add("我加的", m["text"], m.get("source") or "手动添加", 95, m.get("when", ""), "", m.get("scripts"))

    for proj in load_projects():
        path = project_path(proj)
        if not path.exists():
            continue
        name = proj["name"]
        for sched in proj.get("schedules", []):
            f = path / sched["file"]
            if not f.exists():
                continue
            text = f.read_text(encoding="utf-8")
            if sched.get("section"):
                text = md_section(text, sched["section"])
            for row in schedule_rows(text, today):
                src = f"{proj['path']}/{sched['file']}"
                if row["start"] <= today <= row["end"]:
                    score = 100 if row["start"] == row["end"] else 90
                    add("计划", row["text"], src, score, row["when"], name)
                elif today < row["start"] <= today + timedelta(days=3):
                    add("马上到", row["text"], src, 70, row["when"], name)
                elif row["end"] < today <= row["end"] + timedelta(days=3):
                    add("刚过期", row["text"], src, 60, row["when"], name)
        if proj.get("checklist"):
            f = path / proj["checklist"]
            if f.exists():
                for t in parse_checklist(f.read_text(encoding="utf-8"), limit=6)["items"]:
                    add("清单", t, f"{proj['path']}/{proj['checklist']}", 40, "", name)
        if proj.get("works"):
            for w in unfilmed_works(path):
                where = f"脚本在 works/{w['slug']}/video/" if w["has_script"] else "还没有视频脚本"
                add("还没拍", f"{w['title']}：{where}，starvideo/制作/ 里还没有它", f"{proj['path']}/works/README.md", 55, "", name,
                    _latest_first(convert_dir_for(w["title"]), path / "works" / w["slug"] / "video"))
        made = " ".join(p.name.lower() for p in STARVIDEO_MAKE_DIR.iterdir()) if STARVIDEO_MAKE_DIR.exists() else ""
        for v in proj.get("videos", []):
            if (path / v["script"]).exists() and not any(m.lower() in made for m in v.get("match", [])):
                # 指定了“现在要拍的那一版”（projects.json 的 updated）就优先它，否则用按新规则自动更新的那版
                converted = (PROJECT_ROOT / v["updated"]) if v.get("updated") else convert_dir_for(v["title"])
                add("还没拍", f"{v['title']}：脚本在 {v['script']}，starvideo/制作/ 里还没有它",
                    f"{proj['path']}/{v['script']}", 58, "", name,
                    _latest_first(converted, path / v["script"]))
                if not converted.exists():  # 还没有〔〕提词器版：给一键生成
                    items[-1]["convert"] = {"path": f"{proj['path']}/{v['script']}", "title": v["title"],
                                            "focus": v.get("focus", ""), "seconds": v.get("seconds", 60)}
        if (path / ".git").exists():
            ch = todays_changes(path, today)
            if ch["commits"] or ch["touched"]:
                changes.append({"project": name, "path": proj["path"], **ch})

    # 计划、清单里提到某个作品名的，也挂上它的脚本（名字去空格比较，3 个字以上才算）
    try:
        from .scripts import list_scripts

        library = list_scripts()
    except Exception:  # noqa: BLE001
        library = []
    norm = lambda x: re.sub(r"\s+", "", x)  # noqa: E731
    for it in items:
        if it["scripts"]:
            continue
        hits = [s for s in library if len(norm(s["topic"])) >= 3 and norm(s["topic"]) in norm(it["text"])]
        hits.sort(key=lambda s: (s["kind"] != "提词器", not s["path"].endswith(".txt"), s["path"]))
        it["scripts"] = [s["path"] for s in hits[:3]]

    open_items = sorted((i for i in items if not i["done"]), key=lambda i: -i["score"])
    picks, seen_kinds = [], {}
    for it in open_items:  # 每类最多 2 条，保证今天的建议不被同一个来源占满
        if seen_kinds.get(it["kind"], 0) >= (3 if it["kind"] == "计划" else 2):
            continue
        seen_kinds[it["kind"]] = seen_kinds.get(it["kind"], 0) + 1
        picks.append(it)
        if len(picks) >= 6:
            break
    return {
        "date": today.isoformat(),
        "weekday": "一二三四五六日"[today.weekday()],
        "picks": picks,
        "items": sorted(items, key=lambda i: (i["done"], -i["score"])),
        "changes": changes,
    }
