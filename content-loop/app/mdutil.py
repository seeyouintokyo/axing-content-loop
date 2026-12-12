"""Markdown 小工具：按标题取段落。"""

from __future__ import annotations

import re


def md_section(text: str, heading_re: str, level: int = 2) -> str:
    """取出某个标题下的整段（到同级或更高级标题为止），找不到返回空串。"""
    hashes = "#" * level
    m = re.search(rf"^{hashes}\s+{heading_re}.*$", text, flags=re.M)
    if not m:
        return ""
    rest = text[m.end() :]
    stop = re.search(rf"^#{{1,{level}}}\s", rest, flags=re.M)
    return (m.group(0) + rest[: stop.start() if stop else len(rest)]).strip()
