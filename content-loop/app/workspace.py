"""项目总览：把散在各仓库的项目状态收到一个看板上（只读）。

项目清单在仓库根目录 projects.json，加项目只改那个文件。每个项目看：
git 分支、最后一次提交、未提交改动、未推送提交、清单文件里没勾的项、子目录（如 starvideo/制作）。
"""

from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .config import CODE_ROOT, PROJECT_ROOT

PROJECTS_FILE = PROJECT_ROOT / "projects.json"


def load_projects() -> list[dict[str, Any]]:
    """读项目清单。"""
    if not PROJECTS_FILE.exists():
        return []
    return json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))


def project_path(proj: dict[str, Any]) -> Path:
    return (CODE_ROOT / proj["path"]).expanduser()


def _git(path: Path, *args: str) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True, timeout=8
        )
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def parse_checklist(text: str, limit: int = 10) -> dict[str, Any]:
    """统计 Markdown 清单：- [ ] 未完成 / - [x] 已完成，返回前几条未完成项。"""
    open_items = re.findall(r"^\s*[-*]\s+\[ \]\s+(.+)$", text, flags=re.M)
    done = re.findall(r"^\s*[-*]\s+\[[xX]\]\s+", text, flags=re.M)
    return {
        "open": len(open_items),
        "done": len(done),
        "items": [re.sub(r"\*\*|`", "", s).strip() for s in open_items[:limit]],
    }


def project_status(proj: dict[str, Any]) -> dict[str, Any]:
    """单个项目的状态。"""
    path = project_path(proj)
    out: dict[str, Any] = {**proj, "abs_path": str(path), "exists": path.exists()}
    if not path.exists():
        return out
    if (path / ".git").exists():
        porcelain = _git(path, "status", "--porcelain")
        dirty = [ln[3:] for ln in porcelain.splitlines() if ln.strip()]
        log = _git(path, "log", "-1", "--format=%cs\t%s")
        date, _, msg = log.partition("\t")
        ahead = _git(path, "rev-list", "--count", "@{u}..HEAD")
        out["git"] = {
            "branch": _git(path, "branch", "--show-current"),
            "last_date": date,
            "last_msg": msg,
            "dirty": len(dirty),
            "dirty_files": dirty[:8],
            "ahead": int(ahead) if ahead.isdigit() else None,
        }
    if proj.get("checklist"):
        f = path / proj["checklist"]
        if f.exists():
            out["checklist_status"] = parse_checklist(f.read_text(encoding="utf-8"))
    if proj.get("subdirs"):
        sub = path / proj["subdirs"]
        if sub.is_dir():
            dirs = sorted(
                (d for d in sub.iterdir() if d.is_dir() and not d.name.startswith(".")),
                key=lambda d: d.stat().st_mtime,
                reverse=True,
            )
            out["children"] = [
                {"name": d.name, "has_delivery": (d / "交付.md").exists()} for d in dirs[:12]
            ]
    out["docs_exist"] = [d for d in proj.get("docs", []) if (path / d).exists()]
    return out


def all_status() -> list[dict[str, Any]]:
    """所有项目的状态（并发读 git）。"""
    projects = load_projects()
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(project_status, projects))


def resolve_doc(project_id: str, doc: str) -> Path:
    """只允许打开 projects.json 里登记过的项目目录和文档。"""
    proj = next((p for p in load_projects() if p["id"] == project_id), None)
    if not proj:
        raise KeyError(f"未登记的项目：{project_id}")
    base = project_path(proj)
    if not doc:
        return base
    if doc not in proj.get("docs", []):
        raise ValueError("只能打开 projects.json 里登记的文档")
    return base / doc
