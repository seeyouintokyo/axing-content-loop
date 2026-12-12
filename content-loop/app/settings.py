"""总控台里的“配置 Key”：只认白名单里的设置项，写进项目根目录 .env，保存后立即生效。

Key 一律只回显后 4 位；空着提交表示“不改”。.env 已被 git 忽略，不会进仓库。
"""

from __future__ import annotations

import os
import re
import threading
from typing import Any

from .config import PROJECT_ROOT

ENV_FILE = PROJECT_ROOT / ".env"
_lock = threading.Lock()

SETTINGS: list[dict[str, Any]] = [
    {"env": "DEFAULT_WRITER", "label": "写作用谁（全局）", "group": "写作主力", "default": "gemini",
     "choices": ["gemini", "gpt", "deepseek", "codex", "claude"],
     "note": "文章、口播、课程物料、事实核对都用它。总控台顶部也能随时切。"},
    {"env": "GEMINI_API_KEY", "label": "Gemini Key（次元神「Gemini稳定」分组）", "group": "写作主力", "secret": True,
     "site": "https://api.ciyuanshen.top", "site_label": "次元神",
     "note": "和封面生图是同一家（次元神），但是不同的 Key / 分组。"},
    {"env": "GEMINI_API_BASE", "label": "Gemini 接口地址", "group": "写作主力", "default": "https://api.ciyuanshen.top/v1"},
    {"env": "GEMINI_MODEL", "label": "Gemini 模型", "group": "写作主力", "default": "gemini-4-carbon",
     "note": "现在的 Key 在「Gemini稳定」分组，限制只能用 gemini-4-carbon（2026-12-03 实测 3 秒出字）。换分组或换模型限制后改这里。"},
    {"env": "GPT_API_KEY", "label": "GPT Key（次元神 GPT 分组）", "group": "写作主力", "secret": True,
     "site": "https://api.ciyuanshen.top", "site_label": "次元神",
     "note": "想用 GPT 写就在次元神建一个 GPT 分组的 Key 填这里（现在的生图 Key 是图片分组，不能写字）。"},
    {"env": "GPT_MODEL", "label": "GPT 模型", "group": "写作主力", "default": "gpt-6.2-sol"},
    {"env": "DEEPSEEK_API_KEY", "label": "DeepSeek Key", "group": "备用写作：DeepSeek 官方", "secret": True,
     "site": "https://platform.deepseek.com/api_keys", "site_label": "DeepSeek 开放平台 · API Keys",
     "note": "写文章、口播、课程物料、事实核对都用它。现在这个 Key 就是 DeepSeek 官方的（api.deepseek.com），不是中转。"},
    {"env": "DEEPSEEK_MODEL", "label": "DeepSeek 模型", "group": "备用写作：DeepSeek 官方", "default": "deepseek-v4-pro",
     "note": "可填 deepseek-v4-pro（质量好）或 deepseek-flash（快、便宜）。"},
    {"env": "COVER_API_KEY", "label": "生图 Key", "group": "封面生图", "secret": True,
     "site": "https://api.ciyuanshen.top", "site_label": "次元神",
     "note": "现在用的是次元神的生图分组（gpt-image-2-1k/2k/4k、nano-banana 等）。配好后封面在本机直接调接口出两张 PNG；失败或没配就出 SVG 版。"},
    {"env": "COVER_API_BASE", "label": "生图接口地址", "group": "封面生图", "default": "https://api.ciyuanshen.top/v1"},
    {"env": "COVER_IMAGE_MODEL", "label": "生图模型", "group": "封面生图", "default": "gpt-image-2",
     "note": "封面脚本原来默认 gpt-image-1，总控台现在默认用 gpt-image-2；你的分组不支持就改回去。"},
    {"env": "COVER_PORTRAIT", "label": "人像照片路径", "group": "封面生图",
     "note": "你本人的照片，作为人像参考图。照片放在 data/portraits/（不进仓库）。"},
    {"env": "UNIFUNCS_API_KEY", "label": "UniFuncs Key", "group": "选题雷达（可选）", "secret": True,
     "note": "选题雷达里勾 UniFuncs 才用。vibe-random/.env 里已经有一个，总控台会自动读那边的。"},
    {"env": "CODEX_MODEL", "label": "Codex 命令行模型", "group": "本机命令行（可选）",
     "note": "~/.codex/config.toml 里的模型账号用不了时填这里，比如 UniKeyX 模板里的 gpt-5.5。"},
    {"env": "FEISHU_APP_ID", "label": "飞书 App ID", "group": "手机拍板（可选）",
     "site": "https://open.feishu.cn/app", "site_label": "飞书开放平台 · 我的应用"},
    {"env": "FEISHU_APP_SECRET", "label": "飞书 App Secret", "group": "手机拍板（可选）", "secret": True},
    {"env": "MAITIAN_URL", "label": "麦田大屏地址", "group": "麦田大屏",
     "note": "麦田大屏（各平台流量/粉丝/转化）的完整地址，含口令，形如 http://127.0.0.1:8788/?key=xxx。配好后顶部会出现「麦田大屏」按钮，点一下直达。"},
    {"env": "XHS_FEISHU_URL", "label": "小红书采集表格", "group": "麦田大屏",
     "note": "拾贝（小红书采集）写入的飞书多维表格地址，形如 https://xxx.feishu.cn/base/…?table=…。配好后顶部会出现「小红书采集」按钮，点一下直达表格看采集结果。"},
]
_BY_ENV = {s["env"]: s for s in SETTINGS}


def _mask(value: str) -> str:
    return f"已配置 · …{value[-4:]}" if value else ""


def get_settings() -> list[dict[str, Any]]:
    """给界面看的设置：Key 只显示是否配置和后 4 位。"""
    out = []
    for s in SETTINGS:
        value = os.environ.get(s["env"], "")
        item = {k: v for k, v in s.items()}
        item["configured"] = bool(value)
        item["value"] = _mask(value) if s.get("secret") else value
        out.append(item)
    return out


def _write_env(updates: dict[str, str]) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*#?\s*([A-Z0-9_]+)\s*=", line)
        if m and m.group(1) in updates and m.group(1) not in done:
            key = m.group(1)
            lines[i] = f"{key}={updates[key]}" if updates[key] else f"# {key}="
            done.add(key)
    for key, val in updates.items():
        if key not in done and val:
            lines.append(f"{key}={val}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_settings(values: dict[str, Any]) -> list[str]:
    """保存设置：只认白名单；Key 留空表示不改；非 Key 项留空表示恢复默认。返回改了哪些项。"""
    updates: dict[str, str] = {}
    for env, raw in values.items():
        spec = _BY_ENV.get(env)
        if not spec:
            raise ValueError(f"不认识的设置项：{env}")
        val = str(raw or "").strip()
        if "\n" in val or "\r" in val:
            raise ValueError(f"{spec['label']} 不能包含换行")
        if spec.get("secret") and not val:
            continue
        if spec.get("choices") and val and val not in spec["choices"]:
            raise ValueError(f"{spec['label']} 只能是 {' / '.join(spec['choices'])}")
        if val == os.environ.get(env, ""):
            continue
        updates[env] = val
    if not updates:
        return []
    with _lock:
        _write_env(updates)
        for env, val in updates.items():
            if val:
                os.environ[env] = val
            else:
                os.environ.pop(env, None)
    return [_BY_ENV[e]["label"] for e in updates]
