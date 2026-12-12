"""模型调用器：本机 claude / codex CLI（非交互无状态执行），以及 DeepSeek HTTP 接口。"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..config import (
    DEEPSEEK_DEFAULT_BASE_URL,
    GEMINI_DEFAULT_BASE_URL,
    GPT_DEFAULT_BASE_URL,
    deepseek_model,
    gemini_model,
    gpt_model,
)


def detect_cli_tools() -> dict[str, dict[str, Any]]:
    """检查本机 claude / codex / node / python3 是否可用。"""
    out: dict[str, dict[str, Any]] = {}
    for name in ("claude", "codex", "node", "python3"):
        path = shutil.which(name)
        out[name] = {"available": bool(path), "path": path or ""}
    return out


def call_local_cli(prompt: str, writer: str = "codex", timeout: int = 360) -> str:
    """调用写作引擎，返回纯文本结果：deepseek 走接口，claude / codex 走本机 CLI 非交互模式。"""
    writer = (writer or "codex").strip().lower()
    if writer == "deepseek":
        return call_deepseek(prompt, timeout=timeout)
    if writer == "gemini":
        return call_gemini(prompt, timeout=timeout)
    if writer == "gpt":
        return call_gpt(prompt, timeout=timeout)
    if writer not in ("claude", "codex"):
        raise ValueError(f"不支持的写作引擎：{writer}（支持 deepseek / codex / claude）")

    exe = shutil.which(writer)
    if not exe:
        raise RuntimeError(f"本机未找到 {writer} CLI，请先安装或切换另一个引擎")

    env = os.environ.copy()
    env.pop("CLAUDECODE", None)

    if writer == "claude":
        cmd = [exe, "-p", "--output-format", "text", "--tools", ""]
        res = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[-400:]
            raise RuntimeError(f"claude CLI 执行失败（exit {res.returncode}）：{err}")
        output = res.stdout.strip()
        if not output:
            raise RuntimeError("claude CLI 返回为空")
        return output

    with tempfile.NamedTemporaryFile(prefix="codex-out-", suffix=".txt", delete=False) as tf:
        out_path = Path(tf.name)
    try:
        cmd = [
            exe,
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "-s",
            "read-only",
            *(["-m", os.environ["CODEX_MODEL"]] if os.environ.get("CODEX_MODEL") else []),
            "-o",
            str(out_path),
            "-",
        ]
        res = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[-400:]
            if "model_not_in_accessible_catalog" in err or "is not supported when using Codex" in err:
                raise RuntimeError(
                    "codex CLI 用的模型你的账号用不了（来自 ~/.codex/config.toml 的 model）。"
                    "可以先切到 deepseek，或在 .env 里设 CODEX_MODEL=账号能用的模型名。原始报错：" + err[-160:]
                )
            raise RuntimeError(f"codex CLI 执行失败（exit {res.returncode}）：{err}")
        output = out_path.read_text(encoding="utf-8").strip() if out_path.exists() else ""
        if not output:
            output = res.stdout.strip()
        if not output:
            raise RuntimeError("codex CLI 返回为空")
        return output
    finally:
        if out_path.exists():
            out_path.unlink(missing_ok=True)


def call_deepseek(
    prompt: str, system: str = "", timeout: int = 300, json_mode: bool = False, effort: str = ""
) -> str:
    """调用 DeepSeek 对话接口（OpenAI 兼容），只返回正文，丢掉推理过程。

    json_mode=True 时要求模型只输出 JSON 对象（prompt 里需出现 json 字样）。
    """
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY，请写进项目根目录 .env")
    base = (os.environ.get("DEEPSEEK_BASE_URL", "").strip() or DEEPSEEK_DEFAULT_BASE_URL).rstrip("/")
    effort = effort or os.environ.get("DEEPSEEK_EFFORT", "").strip()
    return _chat_stream("DeepSeek", base, key, deepseek_model(), prompt, system, timeout, json_mode, effort)


def call_gemini(prompt: str, system: str = "", timeout: int = 300, json_mode: bool = False, effort: str = "") -> str:
    """调用 Gemini（次元神 OpenAI 兼容接口）。不传 reasoning_effort / response_format，JSON 靠提示词约束。"""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("未配置 GEMINI_API_KEY：在总控台「设置」里填")
    base = (os.environ.get("GEMINI_API_BASE", "").strip() or GEMINI_DEFAULT_BASE_URL).rstrip("/")
    return _chat_stream("Gemini", base, key, gemini_model(), prompt, system, timeout, False, "")


def call_gpt(prompt: str, system: str = "", timeout: int = 300, json_mode: bool = False, effort: str = "") -> str:
    """调用 GPT（次元神 OpenAI 兼容接口，默认 gpt-6.2-sol）。"""
    key = os.environ.get("GPT_API_KEY", "").strip()
    if not key:
        raise RuntimeError("未配置 GPT_API_KEY：在总控台「设置」里填（要次元神 GPT 分组的 Key）")
    base = (os.environ.get("GPT_API_BASE", "").strip() or GPT_DEFAULT_BASE_URL).rstrip("/")
    return _chat_stream("GPT", base, key, gpt_model(), prompt, system, timeout, json_mode, effort)


def _chat_stream(
    name: str, base: str, key: str, model: str, prompt: str, system: str, timeout: int, json_mode: bool, effort: str
) -> str:
    """OpenAI 兼容的流式对话：只取正文，断线自动重试。"""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    # max_tokens 要留出推理过程的额度，否则 pro 模型可能想完了却没写正文
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": 16384,
        # 流式：模型思考时也持续有数据回来，长任务不会因为连接空闲被中途掐断
        "stream": True,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if effort in ("low", "high", "max"):
        payload["reasoning_effort"] = effort
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    last_err: Exception | None = None
    for attempt in range(3):  # 网络中断自动重试 2 次
        req = urllib.request.Request(f"{base}/chat/completions", data=body, headers=headers, method="POST")
        try:
            return _read_deepseek_stream(req, timeout)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (429, 500, 502, 503) and attempt < 2:
                last_err = RuntimeError(f"HTTP {e.code}：{detail}")
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(f"{name} 接口报错（HTTP {e.code}）：{detail}") from e
        except (http.client.IncompleteRead, ConnectionError, TimeoutError, urllib.error.URLError) as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{name} 连接中途断了，重试 3 次仍失败：{last_err!r}")


def _read_deepseek_stream(req: urllib.request.Request, timeout: int) -> str:
    """读流式返回（SSE）：拼正文，丢推理过程；timeout 是两段数据之间最长等待秒数。"""
    parts: list[str] = []
    finish = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                choice = chunk["choices"][0]
            except (ValueError, KeyError, IndexError, TypeError):
                continue
            delta = choice.get("delta") or {}
            if delta.get("content"):
                parts.append(delta["content"])
            finish = choice.get("finish_reason") or finish
    content = "".join(parts).strip()
    if finish == "length":
        raise RuntimeError("DeepSeek 输出被截断（finish_reason=length），请重跑")
    if not content:
        raise RuntimeError(f"DeepSeek 返回为空（finish_reason={finish}）")
    return content


def call_llm(
    prompt: str,
    engine: str,
    system: str = "",
    timeout: int = 360,
    json_mode: bool = False,
    effort: str = "",
) -> str:
    """按引擎名调用模型：deepseek 走接口；codex / claude 走本机 CLI（system 拼在 prompt 前面）。

    json_mode 只对 deepseek 生效；CLI 引擎靠 prompt 约束，调用方自行抽取 JSON。
    """
    engine = (engine or "").strip().lower()
    if engine == "deepseek":
        return call_deepseek(prompt, system=system, timeout=timeout, json_mode=json_mode, effort=effort)
    if engine == "gemini":
        return call_gemini(prompt, system=system, timeout=timeout, json_mode=json_mode, effort=effort)
    if engine == "gpt":
        return call_gpt(prompt, system=system, timeout=timeout, json_mode=json_mode, effort=effort)
    full_prompt = f"{system}\n\n---\n\n{prompt}" if system else prompt
    return call_local_cli(prompt=full_prompt, writer=engine or "codex", timeout=timeout)
