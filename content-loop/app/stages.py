"""用户阶段卡：读 rules/用户阶段.md，写作时只把选中的那一张卡交给模型。"""

from __future__ import annotations

import re
from typing import Any

from .config import RULES_DIR

STAGES_FILE = RULES_DIR / "用户阶段.md"


def list_stages() -> list[dict[str, Any]]:
    """所有阶段：id（S1…）、名字、意图分、内容任务、整张卡的原文。"""
    if not STAGES_FILE.exists():
        return []
    text = STAGES_FILE.read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"^## (S\d+)\s+(.+?)\n([\s\S]*?)(?=^## |\Z)", text, flags=re.M):
        body = m.group(3).strip()
        fields = dict(re.findall(r"^- ([^：\n]+)：(.+)$", body, flags=re.M))
        out.append(
            {
                "id": m.group(1),
                "name": m.group(2).strip(),
                "intent": fields.get("意图分", ""),
                "task": fields.get("内容任务", ""),
                "card": f"## {m.group(1)} {m.group(2).strip()}\n{body}",
            }
        )
    return out


def stage_block(stage_id: str) -> str:
    """给 prompt 用的阶段说明；没选阶段返回空串。"""
    if not stage_id:
        return ""
    stage = next((s for s in list_stages() if s["id"] == stage_id), None)
    if not stage:
        raise KeyError(f"没有这个用户阶段：{stage_id}（见 rules/用户阶段.md）")
    return (
        "### 这次写给处在这个阶段的人（按《用户状态驱动的内容获客系统》）\n"
        "先在心里确认：他现在发生了什么 → 脑子里的原话问题 → 怕什么 → 卡在哪 → 这条内容承担什么任务 → 用什么证据 → 看完最合理的下一步。"
        "只回答这个阶段的人此刻的问题，不要把别的阶段的话塞进来；标了 B / C 的是推断或待验证，不能写成事实。\n\n"
        + stage["card"]
    )
