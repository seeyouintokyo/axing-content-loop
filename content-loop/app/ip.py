"""IP 成长看板。

- 只读《阿星IP总方案.md》：说明书、IP 待办、没定的问题、数据缺口、近期安排、最近的变更记录。
- 手填的数据存在总控台自己的 .state/ip.json，不改原文件：
  每月 1 号看的四个数（按月一行）、随手的复盘笔记。
- “帮我想想”：把说明书、没定的问题、最近几个月的数和笔记交给模型，只提问题不给答案。
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .adapters.cli_runner import call_llm
from .config import IP_PLAN_FILE, STATE_DIR, engine_label
from .mdutil import md_section
from .workspace import parse_checklist

IP_STATE_FILE = STATE_DIR / "ip.json"
METRICS = [
    {"key": "income", "label": "第二曲线月收入", "unit": "元"},
    {"key": "mentions", "label": "我不在场时被带名字提起", "unit": "次"},
    {"key": "tickets", "label": "为我本人买票的座位", "unit": "个"},
    {"key": "outside_stages", "label": "不在我圈子里的台", "unit": "次"},
]
_lock = threading.Lock()


def _numbered_items(section: str) -> list[dict[str, Any]]:
    """把“1. **标题。** 正文”这样的编号列表拆成条目；~~划掉~~ 或写了“已答”的算已解决。"""
    body = section.split("\n", 1)[1] if "\n" in section else ""
    items = []
    for m in re.finditer(r"^(\d+)\.\s+([\s\S]*?)(?=^\d+\.\s|\Z)", body, flags=re.M):
        text = m.group(2).strip()
        first = text.splitlines()[0]
        bold = re.match(r"\*\*(.+?)\*\*", first)
        closed = first.startswith("~~") or "已答" in first
        title = bold.group(1) if bold else re.sub(r"~~|\*\*", "", first)
        items.append(
            {
                "no": int(m.group(1)),
                "title": title.strip().rstrip("。"),
                "text": re.sub(r"~~", "", text),
                "closed": closed,
            }
        )
    return items


def parse_ip_plan(text: str) -> dict[str, Any]:
    """解析 IP 总方案里看板要用的几块。"""
    manual = md_section(text, r"阿星 IP 说明书")
    changelog = md_section(text, r"变更记录")
    entries = re.split(r"^- \*\*", changelog, flags=re.M)[1:]

    def _order(entry: str) -> tuple[str, int]:
        m = re.match(r"(\d{4}-\d{2}-\d{2})(?:（(.+?)）)?", entry)
        cn = "一二三四五六七八九十"
        sub = m.group(2) if m and m.group(2) else ""
        num = (cn.index(sub[-1]) + 1 + (10 if len(sub) == 2 else 0)) if sub and sub[-1] in cn else 0
        return (m.group(1) if m else "", num)

    entries = sorted(entries, key=_order, reverse=True)[:3]
    return {
        "manual": manual,
        "todos": parse_checklist(manual, limit=50),
        "open_questions": _numbered_items(md_section(text, r"六、没定的问题")),
        "data_gaps": _numbered_items(md_section(text, r"七、数据缺口")),
        "schedule": md_section(text, r"八、近期安排"),
        "recent_changes": ["- **" + e.strip() for e in entries],
    }


def _load_state() -> dict[str, Any]:
    if IP_STATE_FILE.exists():
        try:
            return json.loads(IP_STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"months": {}, "journal": []}


def _save_state(state: dict[str, Any]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = IP_STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(IP_STATE_FILE)


def get_ip_board(plan_file: Path | None = None) -> dict[str, Any]:
    """看板要的全部数据。"""
    plan_file = plan_file or IP_PLAN_FILE
    plan: dict[str, Any] = {"ok": False, "path": str(plan_file)}
    if plan_file.exists():
        plan.update(parse_ip_plan(plan_file.read_text(encoding="utf-8")), ok=True)
    state = _load_state()
    months = [{"month": k, **v} for k, v in sorted(state["months"].items(), reverse=True)]
    return {
        "plan": plan,
        "metrics": METRICS,
        "months": months,
        "journal": list(reversed(state["journal"]))[:50],
    }


def save_month(month: str, values: dict[str, Any], note: str = "") -> dict[str, Any]:
    """记一个月的四个数（同月覆盖）。"""
    if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
        raise ValueError("月份格式应为 YYYY-MM")
    row: dict[str, Any] = {"note": note.strip(), "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    for m in METRICS:
        raw = values.get(m["key"])
        if raw in (None, ""):
            row[m["key"]] = None
            continue
        try:
            row[m["key"]] = float(raw) if "." in str(raw) else int(raw)
        except ValueError as e:
            raise ValueError(f"{m['label']} 要填数字") from e
    with _lock:
        state = _load_state()
        state["months"][month] = row
        _save_state(state)
    return row


def add_journal(text: str, kind: str = "me") -> dict[str, Any]:
    """记一条复盘或想法。"""
    text = text.strip()
    if not text:
        raise ValueError("内容不能为空")
    entry = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M"), "kind": kind, "text": text}
    with _lock:
        state = _load_state()
        state["journal"].append(entry)
        _save_state(state)
    return entry


def reflect(engine: str) -> dict[str, Any]:
    """让模型根据说明书、没定的问题、最近的数和笔记，提 3 个值得想的问题（不给答案）。"""
    board = get_ip_board()
    plan = board["plan"]
    if not plan.get("ok"):
        raise RuntimeError(f"未找到 IP 总方案：{plan['path']}")
    labels = {m["key"]: m["label"] for m in METRICS}
    month_lines = [
        f"{r['month']}：" + "，".join(f"{labels[k]} {r.get(k) if r.get(k) is not None else '未填'}" for k in labels)
        + (f"；备注：{r['note']}" if r.get("note") else "")
        for r in board["months"][:6]
    ]
    open_q = [f"{q['no']}. {q['title']}" for q in plan["open_questions"] if not q["closed"]]
    notes = [f"{j['ts']} {j['text']}" for j in board["journal"] if j["kind"] == "me"][:10]
    prompt = f"""你是阿星的思考伙伴，不是顾问。下面是阿星的 IP 说明书、还没定的问题、最近几个月他自己记的四个数和复盘笔记。

请只提 3 个问题，帮他想清楚下一步。要求：
1. 每个问题都扣住下面某个具体的数、某条笔记或某个没定的问题，写明扣的是哪一条。
2. 问题要具体到他这周能回答或能去验证，不问空泛的“你的定位是什么”。
3. 不给答案、不给建议、不给框架，不夸他。
4. 输出 3 行，每行一个问题，后面用括号写依据。

### 说明书
{plan['manual'][:5000]}

### 还没定的问题
{chr(10).join(open_q) or '无'}

### 最近几个月的四个数
{chr(10).join(month_lines) or '还没有记录'}

### 最近的复盘笔记
{chr(10).join(notes) or '还没有记录'}
"""
    text = call_llm(prompt, engine=engine, timeout=240).strip()
    entry = add_journal(text, kind="ai")
    entry["engine"] = engine_label(engine)
    return entry
