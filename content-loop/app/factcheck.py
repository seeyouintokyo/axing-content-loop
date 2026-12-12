"""通用事实核对：对照“作者给的素材”找出文章里没有依据的具体说法。

用在公众号初稿上（课程物料有自己的、对照课程事实表的核对）。只标出来，不自动改，交给阿星决定。
"""

from __future__ import annotations

import json
from typing import Any

from .adapters.cli_runner import call_llm
from .config import resolve_script_engine
from .videoscript import extract_json_object

CHECK_PROMPT = """你是事实核对员。下面是一篇要发出去的公众号文章，和作者这次给的全部素材。
文章由 AI 根据素材写成。找出文章里所有【素材里没有依据】的具体说法：
- 编出来的经历、轶事、对话（“有一次我……”“有个朋友……”）
- 素材里没有的数字、时间、人名、公司、产品功能
- 把素材里“可以 / 计划”说成“已经 / 每次”，或把推断写成事实
- 图注和图片说明对不上
观点、判断、比喻、常识性的背景不算问题；素材里有的不要报。

只输出一个 json 对象：{{"issues": [{{"quote": "文章里有问题的那句（原样摘出，30 字以内）", "problem": "为什么没依据，素材里实际是怎么说的"}}]}}，没有问题给空数组。

### 作者给的素材
{source}

### 文章
{article}
"""


def check_article(article_md: str, topic: dict[str, Any], engine: str = "") -> list[dict[str, str]]:
    """核对公众号初稿；素材 = 选题卡 / 自填的背景材料（JSON）。模型调用失败时返回一条说明，不抛错。"""
    source = json.dumps(topic or {}, ensure_ascii=False, indent=2)
    engine = engine or resolve_script_engine("")
    try:
        raw = call_llm(
            CHECK_PROMPT.format(source=source[:16000], article=article_md[:16000]),
            engine=engine,
            timeout=300,
            json_mode=True,
            effort="high",
        )
        issues = extract_json_object(raw).get("issues") or []
    except Exception as e:  # noqa: BLE001
        return [{"quote": "", "problem": f"自动核对没跑成：{e}"}]
    return [
        {"quote": str(i.get("quote") or "").strip(), "problem": str(i.get("problem") or "").strip()}
        for i in issues
        if isinstance(i, dict) and (i.get("quote") or i.get("problem"))
    ]


def render_issues_md(title: str, issues: list[dict[str, str]], checked_by: str) -> str:
    lines = [f"# 事实核对：{title}", "", f"- 核对：{checked_by}", f"- 标出 {len(issues)} 处", ""]
    lines += [f"- [ ] “{i['quote']}”：{i['problem']}" if i["quote"] else f"- [ ] {i['problem']}" for i in issues] or ["- 没发现素材以外的说法"]
    return "\n".join(lines) + "\n"
