"""独立适配器：文章母稿 → 小绿书（微信图片笔记）文案，饼干哥哥小绿书风格。

- 产物：`小绿书文案.md`（纯文字，800–1200 字，可直接发微信「图片/笔记」即绿书）。
- 风格：饼干哥哥小绿书模板（结论先行 + 判断句 + 具体数字 + 编号 + 说到底收尾，无 emoji / 感叹号，「我」≤2）。
- 引擎：跟随全局写作引擎（SCRIPT_WRITER → DEFAULT_WRITER / Gemini / DeepSeek → codex）。
"""

from __future__ import annotations

import re
from typing import Any

from ..config import WRITING_BISCUIT_REF, engine_label, resolve_script_engine
from . import AdapterContext, BaseAdapter
from .cli_runner import call_llm

XHS_FILE = "小绿书文案.md"

# 小绿书规范（从 饼干哥哥写法参考.md 第三节 + 专属规则提炼，自包含、可离线跑）
_XHS_RULES = """小绿书（微信图片笔记，也叫「绿书」）写作规范——饼干哥哥小绿书风格

结构模板（800–1200 字，纯文字）：
1. 标题：分量 + 数字 + 收益（例：「带电脑动手 4 小时，做出你的第一个 AI 应用」）
2. 第 1 段·来源：一句话交代信息从哪来（讲了多少场 / 办了几期 / 被问最多的是什么）
3. 第 2 段·症状/现状：编号列举具体痛点，例如：1. 名词：现象 2. 名词：现象
4. 第 3 段·否定：单靠 ____ 解决不了这些问题。
5. 第 4 段·引出：真正能 ____ 的，是下面这几条：
6. 正文 N 条：每条 = 小标签（祈使句，单读也是完整建议）+ 具体做法 + 原因或数字；条与条之间空行；编号手敲 1、2、3、（顿号后不空格）
7. 收尾：一句「说到底，____」或「说白了，____」把全文拔到一个判断上

硬规则（每条都查）：
- 结论先行，开头三段内亮出判断或结论
- 小标签写人话判断句，不生造抽象伪术语
- 能写数字、价格、时长就写，不写形容词；数字和价格原样保留，不模糊化
- 对照句式：不要……要…… / ……远不如…… / 切忌……最稳的是……
- 逐句对照原文，别丢真信息（数字、价格、因果）
- 「我」全篇不超过 2 次；不用 emoji；不用感叹号
- 招募/招生类：末尾用一行写清时间、地点、价格、报名方式（数字原样保留）

只输出小绿书正文，不要额外解释、不要代码块围栏。"""


class XhsAdapter(BaseAdapter):
    """小绿书文案适配器：文章母稿 → 小绿书文案.md。"""

    name = "xhs"
    stage = "xhs"
    kind = "downstream"
    label = "小绿书文案"
    order = 40

    def is_available(self) -> dict[str, Any]:
        return {"ok": True, "ref": str(WRITING_BISCUIT_REF), "ref_exists": WRITING_BISCUIT_REF.exists()}

    def run(self, ctx: AdapterContext) -> dict[str, Any]:
        draft_path = ctx.output_dir / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("缺少 文章母稿.md，无法派生小绿书文案")

        title = str(ctx.run.get("title", ""))
        engine = resolve_script_engine(str(ctx.run.get("writer", "")))
        label = engine_label(engine)

        ref_block = ""
        if WRITING_BISCUIT_REF.exists():
            ref_block = "\n\n### 饼干哥哥小绿书原文参考（只借用其风格与结构，不照抄案例）\n\n" + WRITING_BISCUIT_REF.read_text(encoding="utf-8")[:8000]

        article_md = draft_path.read_text(encoding="utf-8")

        prompt = f"""请把下面这篇公众号文章母稿，改写成一条「小绿书」文案。

{_XHS_RULES}
{ref_block}

---

### 文章标题
{title}

### 文章母稿（唯一事实来源，不得编造文中没有的数字、价格、经历）
{article_md}

### 输出要求
1. 直接输出小绿书正文 Markdown，第一行是标题（`# ` 开头），不要任何寒暄或解释。
2. 正文编号一律手敲 `1、2、3、` 独立自然段，不用 `1. ` 有序列表。
3. 文中所有数字、价格、时间、地点、报名方式，严格照抄母稿，不得改写或模糊化。
4. 遵守硬规则：「我」≤2 次，无 emoji，无感叹号，结尾一句「说到底/说白了」。
"""

        try:
            md = call_llm(prompt=prompt, engine=engine, timeout=360)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"用 {label} 写小绿书失败：{e}") from e

        m = re.match(r"^```(?:markdown|md)?\s*\n([\s\S]*?)\n```\s*$", md.strip())
        if m:
            md = m.group(1).strip()
        md = md.strip()

        out_path = ctx.output_dir / XHS_FILE
        out_path.write_text(md + "\n", encoding="utf-8")

        return {
            "state": "done",
            "artifacts": {"xhs_file": out_path.name, "xhs_engine": label, "xhs_chars": len(md)},
            "log": f"小绿书文案完成：{out_path.name}（{label} · {len(md)} 字）",
        }
