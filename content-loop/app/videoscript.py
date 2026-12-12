"""视频口播脚本（两版同出）：剪辑版表格 + 纯文字提词器版。

模型只出一份结构化 JSON（按段落、按字幕行），两版都由代码从同一份数据渲染：
- 剪辑版 `<前缀>_剪辑版.md`：秒数 / 口播 / 画面类型 / 素材与上屏字 / 证据来源，给剪辑用。
- 提词器版 `<前缀>_提词器.txt`：同一批字幕行按段连成自然段，直接贴进提词器念。
所以两版逐字一致，不靠模型自觉。规则读 axing-video-script/SKILL.md。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapters.cli_runner import call_llm
from .config import VIDEO_SCRIPT_SKILL_FILE, engine_label

CHARS_PER_SECOND = 6  # 与 axing-video-script 的估算口径一致：60 秒约 360 字
SHOT_TYPES = ("人-全屏", "人-半屏", "人-小头像", "列举", "巨字", "对比", "榜单卡")
SIGNATURE = "OK，今天就分享到这里，我是阿星，更多 AI 应用我们下期再见。"

FALLBACK_RULES = """### 口播基本规则（未找到 axing-video-script，使用兜底规则）

- 像跟朋友面对面说话：短句为主，读着顺嘴、不书面腔，不用“赋能、闭环、底层逻辑、综上所述”这类空话。
- 前 3 秒直接给结果、代价或反差，不用“大家好，今天我们来聊聊”开场。
- 中间每段只讲一件事；结尾顺序：一句话判断 → 限制 → 观众下一步 → 署名。
- 只写真做过的事，没做过的写成“我准备试”或“资料里说”。"""

JSON_SCHEMA_DOC = f"""只输出一个 json 对象，结构如下：
{{
  "type": "选用的结构名，如 工具教程 / 开发类作品 / 快讯观点 / 课程推荐",
  "one_line": "观众看完只记得的那一件事",
  "segments": [
    {{
      "name": "段落名，按内容自己起",
      "action": "念这一段时屏幕上要做的操作，写成能照着点的样子，如 点「海淀」名牌、切到顶部「人口密度」、停 3 秒；对镜头说的段落留空",
      "rows": [
        {{
          "line": "一行字幕，约 8–14 字，一口气念完",
          "shot": "画面类型，只能是：{' / '.join(SHOT_TYPES)}",
          "material": "这一行要用的素材或上屏字（录屏哪一步、哪张截图、巨字写什么），没有就留空",
          "source": "证据来源（母稿 / 课程事实表 / 链接），没有就留空"
        }}
      ]
    }}
  ],
  "missing": ["开录前还缺的素材，比如 某一步的录屏、某个结果截图"]
}}
最后一段 name 写“署名”，只放一行：{SIGNATURE}"""


@dataclass
class ScriptBrief:
    """一次写口播的任务说明。"""

    title: str
    source_label: str  # 如“文章母稿”“课程事实”
    source_text: str
    shooting: str  # 怎么拍
    structure_hint: str  # 用哪种结构
    target_seconds: int = 90
    extra_rules: str = ""


FORMAT_RULES_FILE = Path(__file__).resolve().parent.parent / "rules" / "口播格式.md"


def load_script_rules() -> str:
    """交给模型的口播规则：只有格式和平台红线（rules/口播格式.md），写法交给模型自己判断。"""
    if FORMAT_RULES_FILE.exists():
        return "### 口播格式规则（只管格式，怎么写你自己判断）\n\n" + FORMAT_RULES_FILE.read_text(encoding="utf-8")
    return FALLBACK_RULES


EXTRA_RULES_FILE = Path(__file__).resolve().parent.parent / "rules" / "口播补充规则.md"


def _extra_rules() -> str:
    """读 rules/口播补充规则.md 里的规则条目（只要以 - 开头的行）。"""
    if not EXTRA_RULES_FILE.exists():
        return "（没有补充规则）"
    lines = [ln for ln in EXTRA_RULES_FILE.read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]
    return "\n".join(lines) or "（没有补充规则）"


def build_script_prompt(brief: ScriptBrief) -> str:
    """拼出写口播的任务说明（要求结构化 json 输出）。"""
    low = brief.target_seconds * CHARS_PER_SECOND - 60
    high = brief.target_seconds * CHARS_PER_SECOND + 20
    extra = f"\n补充要求：\n{brief.extra_rules}\n" if brief.extra_rules else ""
    return f"""请根据下面的资料，写一条你觉得最能让观众停下来看完的口播脚本。结构、开头、顺序你自己定。

主题：{brief.title}
怎么拍：{brief.shooting}
结构：{brief.structure_hint}
时长：约 {brief.target_seconds} 秒，按每秒 {CHARS_PER_SECOND} 字估算，口播总字数 {low}~{high} 字。
{extra}
硬规则：
1. 严格忠于下面的{brief.source_label}：里面没有的亲测、数字、经历、价格一律不编。标了 [[待补：……]] 或“待补”“待确认”的内容不要当成已经有了。
2. 每行 line 只写要念出来的话，不写括号动作、剪辑提示、加粗或表情；画面、素材、来源分别写进 shot / material / source。
3. 每个 shot 都从给定的画面类型里选（剪辑要靠它定切点）；录屏操作的行用“人-小头像”，并在 material 里写清录哪一步。
4. 口播补充规则（阿星可改，见 rules/口播补充规则.md）：
{_extra_rules()}
5. 输出格式：{JSON_SCHEMA_DOC}

{brief.source_label}：
<<<
{brief.source_text[:14000]}
>>>
"""


def _clean_line(line: str) -> str:
    line = re.sub(r"[*_=`#>]+", "", str(line or "")).strip()
    line = re.sub(r"^[-•]\s*", "", line)
    return re.sub(r"\s+", " ", line)


def extract_json_object(raw: str) -> dict[str, Any]:
    """从模型输出里取出 JSON 对象（兼容代码块包裹和前后多余文字）。"""
    text = raw.strip()
    text = re.sub(r"<think>[\s\S]*?</think>", "", text).strip()
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", text)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("模型输出里没有 JSON 对象")
        text = text[start : end + 1]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("模型输出的 JSON 不是对象")
    return data


def normalize_script(data: dict[str, Any]) -> dict[str, Any]:
    """校验并清洗结构化脚本；没有可念的行时报错。"""
    segments: list[dict[str, Any]] = []
    for seg in data.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        rows = []
        for row in seg.get("rows") or []:
            if isinstance(row, str):
                row = {"line": row}
            if not isinstance(row, dict):
                continue
            line = _clean_line(row.get("line", ""))
            if not line:
                continue
            shot = str(row.get("shot") or "").strip()
            rows.append(
                {
                    "line": line,
                    "shot": shot if shot in SHOT_TYPES else (shot or "人-全屏"),
                    "material": str(row.get("material") or "").strip(),
                    "source": str(row.get("source") or "").strip(),
                }
            )
        if rows:
            segments.append(
                {
                    "name": str(seg.get("name") or "").strip() or "段落",
                    "action": _clean_line(seg.get("action", "")).strip("〔〕[]()（）"),
                    "rows": rows,
                }
            )
    if not segments:
        raise ValueError("脚本里没有可念的字幕行")
    missing = [str(m).strip() for m in (data.get("missing") or []) if str(m).strip()]
    return {
        "type": str(data.get("type") or "").strip(),
        "one_line": str(data.get("one_line") or "").strip(),
        "segments": segments,
        "missing": missing,
    }


_END_PUNCT = "。！？!?…」”"
_SOFT_PUNCT = "，,、；;：:"


def _paragraphs(data: dict[str, Any]) -> list[str]:
    paras = []
    for seg in data["segments"]:
        parts = []
        lines = [r["line"] for r in seg["rows"]]
        for i, line in enumerate(lines):
            last = i == len(lines) - 1
            if line[-1] in _END_PUNCT:
                parts.append(line)
            elif line[-1] in _SOFT_PUNCT:
                parts.append(line[:-1] + ("。" if last else line[-1]))
            else:
                parts.append(line + ("。" if last else "，"))
        paras.append("".join(parts).replace("👸号", "公众号"))
    return paras


def render_spoken(data: dict[str, Any]) -> str:
    """只有要念的话：每段的字幕行用逗号连成自然段，段与段空一行；“👸号”写回“公众号”。"""
    return "\n\n".join(_paragraphs(data)) + "\n"


def _segment_cue(seg: dict[str, Any]) -> str:
    """这一段的录屏操作：优先用模型写的 action；没有就用录屏行的素材说明。"""
    if seg.get("action"):
        return seg["action"]
    screen = [r["material"] for r in seg["rows"] if r["shot"] == "人-小头像" and r["material"]]
    return "；".join(dict.fromkeys(screen))


def render_teleprompter(data: dict[str, Any], title: str = "", engine: str = "") -> str:
    """提词器版（阿星常用格式）：〔录屏操作〕一行，下面是要念的自然段；〔〕里的不用念。"""
    paras = _paragraphs(data)
    spoken = "\n\n".join(paras)
    chars = count_spoken_chars(spoken)
    out = []
    if title:
        by = f"（{engine} 写）" if engine else ""
        out.append(
            f"{title} · 录屏提词器{by}\n〔〕里是录屏操作，不用念。正文约 {chars} 字，"
            f"按每秒 {CHARS_PER_SECOND} 字约 {round(chars / CHARS_PER_SECOND)} 秒，加上停顿会更长。"
        )
    for seg, para in zip(data["segments"], paras):
        cue = _segment_cue(seg)
        out.append(f"〔{cue}〕\n{para}" if cue else para)
    return "\n\n".join(out) + "\n"


def count_spoken_chars(text: str) -> int:
    """念出来的字数：去掉空白和标点。"""
    return len(re.sub(r"[\s\W_]", "", text))


def _cell(text: str) -> str:
    return str(text or "").replace("|", "／").replace("\n", " ").strip()


def render_edit_table(data: dict[str, Any], title: str, engine: str = "") -> str:
    """剪辑版：按字幕行的表格，秒数按每秒 6 字累计估算。"""
    total = count_spoken_chars(render_spoken(data))
    lines = [
        f"# {title}｜口播剪辑版",
        "",
        f"- **结构**：{data.get('type') or '—'}",
        f"- **一句话**：{data.get('one_line') or '—'}",
        f"- **总字数**：{total} 字，预估 {round(total / CHARS_PER_SECOND)} 秒（按每秒 {CHARS_PER_SECOND} 字；以实际念一遍为准）",
    ]
    if engine:
        lines.append(f"- **执笔**：{engine}")
    lines += [
        "- **提词器版**：同目录 `_提词器.txt`，〔〕里是录屏操作，正文与下表口播列逐字一致",
        "",
        "| 秒数 | 段落 | 口播（按字幕行） | 画面类型 | 素材 / 上屏字 | 证据来源 |",
        "|---|---|---|---|---|---|",
    ]
    cum = 0
    for seg in data["segments"]:
        for i, row in enumerate(seg["rows"]):
            start = round(cum / CHARS_PER_SECOND)
            cum += count_spoken_chars(row["line"])
            end = max(start + 1, round(cum / CHARS_PER_SECOND))
            lines.append(
                f"| {start}–{end} | {_cell(seg['name']) if i == 0 else ''} | {_cell(row['line'])} "
                f"| {_cell(row['shot'])} | {_cell(row['material'])} | {_cell(row['source'])} |"
            )
    lines += ["", "## 开录前还缺的素材", ""]
    lines += [f"- [ ] {m}" for m in data["missing"]] or ["- 无"]
    return "\n".join(lines) + "\n"


def write_script_files(
    out_dir: Path, data: dict[str, Any], title: str, prefix: str, engine: str = ""
) -> dict[str, Any]:
    """把同一份结构化脚本写成剪辑版和提词器版两个文件，另存一份 JSON 给剪辑交接用。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    teleprompter = render_teleprompter(data, title, engine)
    tele_path = out_dir / f"{prefix}_提词器.txt"
    table_path = out_dir / f"{prefix}_剪辑版.md"
    tele_path.write_text(teleprompter, encoding="utf-8")
    table_path.write_text(render_edit_table(data, title, engine), encoding="utf-8")
    json_path = out_dir / f".{prefix}.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    chars = count_spoken_chars(render_spoken(data))
    return {
        "teleprompter_file": tele_path.name,
        "table_file": table_path.name,
        "json_file": json_path.name,
        "chars": chars,
        "seconds": round(chars / CHARS_PER_SECOND),
        "missing": data["missing"],
    }


def generate_video_script(
    brief: ScriptBrief,
    engine: str,
    out_dir: Path,
    prefix: str = "短视频脚本",
    effort: str = "",
    llm: Any = None,
    label: str = "",
) -> dict[str, Any]:
    """调模型写结构化口播，落盘两版；JSON 不合法时带着错误重试一次。"""
    system = load_script_rules()
    prompt = build_script_prompt(brief)
    last_err: Exception | None = None
    for attempt in range(2):
        raw = (llm or call_llm)(
            prompt=prompt, engine=engine, system=system, timeout=300, json_mode=True, effort=effort
        )
        try:
            data = normalize_script(extract_json_object(raw))
            break
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
            prompt = f"{build_script_prompt(brief)}\n\n上一次输出无法解析（{e}），请只输出合法的 json 对象。"
    else:
        raise RuntimeError(f"口播脚本解析失败：{last_err}")
    label = label or engine_label(engine, effort)
    res = write_script_files(out_dir, data, brief.title, prefix, engine=label)
    res["engine"] = label
    res["attempts"] = attempt + 1
    return res
