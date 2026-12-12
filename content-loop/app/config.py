"""全局配置与外部主力仓路径定义（只读调用，不修改外部仓）。"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
STATE_DIR = PROJECT_ROOT / ".state"
CODE_ROOT = Path(os.environ.get("AXING_CODE_ROOT", "~/Downloads/code")).expanduser()


def load_dotenv() -> None:
    """加载项目根目录 .env（不覆盖已有环境变量）。"""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


load_dotenv()

# 外部主力仓路径（只读调用，不改源码）
WRITING_SKILL_DIR = Path(
    os.environ.get("AXING_WRITING_SKILL_DIR", str(CODE_ROOT / "axing-writing-dna"))
).expanduser()
WRITING_SKILL_FILE = WRITING_SKILL_DIR / "SKILL.md"
WRITING_BISCUIT_REF = WRITING_SKILL_DIR / "references" / "饼干哥哥写法参考.md"

LAYOUT_CLI = Path(
    os.environ.get(
        "AXING_LAYOUT_CLI",
        str(CODE_ROOT / "axing-layout" / "bin" / "axing-layout.mjs"),
    )
).expanduser()

COVER_SCRIPT = Path(
    os.environ.get(
        "AXING_COVER_SCRIPT",
        str(CODE_ROOT / "viral-cover-skill" / "scripts" / "cover.py"),
    )
).expanduser()

VIBE_RANDOM_DIR = Path(
    os.environ.get("AXING_VIBE_RANDOM_DIR", str(CODE_ROOT / "vibe-random"))
).expanduser()


def _first_existing(env_key: str, candidates: list[Path]) -> Path:
    """环境变量优先；否则取第一个存在的候选路径（都不存在时返回第一个，便于报错提示）。"""
    if os.environ.get(env_key):
        return Path(os.environ[env_key]).expanduser()
    return next((p for p in candidates if p.exists()), candidates[0])


# 口播脚本规范：axing-video-script skill（只读）
VIDEO_SCRIPT_SKILL_FILE = _first_existing(
    "AXING_VIDEO_SCRIPT_SKILL",
    [
        CODE_ROOT / "starvideo" / "skills" / "axing-video-script" / "SKILL.md",
        Path("~/.claude/skills/axing-video-script/SKILL.md").expanduser(),
    ],
)

# 课程物料：课程事实总表是唯一事实源（只读）
COURSE_FACTS_FILE = Path(
    os.environ.get(
        "AXING_COURSE_FACTS",
        str(CODE_ROOT / "gzh-articles-backup" / "阿星AI知识付费" / "课程事实总表.md"),
    )
).expanduser()
KNOWLEDGE_DIR = COURSE_FACTS_FILE.parent
RULES_DIR = PROJECT_ROOT / "rules"
PACKAGE_SKILL_DIR = Path(
    os.environ.get(
        "AXING_VIDEO_PACKAGE_SKILL_DIR",
        str(CODE_ROOT / "starvideo" / "skills" / "axing-video-package"),
    )
).expanduser()
STARVIDEO_MAKE_DIR = Path(
    os.environ.get("AXING_STARVIDEO_MAKE_DIR", str(CODE_ROOT / "starvideo" / "制作"))
).expanduser()

# IP 成长：只读 IP 总方案；手填的数和复盘存在总控台自己的 .state/ip.json
IP_PLAN_FILE = Path(
    os.environ.get("AXING_IP_PLAN", str(CODE_ROOT / "aboutaxing" / "阿星IP总方案.md"))
).expanduser()

# DeepSeek（OpenAI 兼容接口）。Key 只放 .env，不进仓库
DEEPSEEK_DEFAULT_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_DEFAULT_MODEL = "deepseek-v4-pro"

# Gemini（次元神「Gemini Ultra」分组，OpenAI 兼容接口）。Key 只放 .env
GEMINI_DEFAULT_BASE_URL = "https://api.ciyuanshen.top/v1"
GEMINI_DEFAULT_MODEL = "gemini-4-carbon"
# GPT（次元神 GPT 分组，OpenAI 兼容接口）
GPT_DEFAULT_BASE_URL = "https://api.ciyuanshen.top/v1"
GPT_DEFAULT_MODEL = "gpt-6.2-sol"
WRITER_ENGINES = ("gemini", "gpt", "deepseek", "codex", "claude")

DEFAULT_HOST = os.environ.get("CONTENT_LOOP_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("CONTENT_LOOP_PORT", "8787"))
DEFAULT_WRITER = os.environ.get("DEFAULT_WRITER") or (
    "deepseek" if os.environ.get("DEEPSEEK_API_KEY") else "codex"
)
PUBLIC_URL = os.environ.get("CONTENT_LOOP_PUBLIC_URL", "")

# 麦田大屏（数据分析）完整地址，含口令：http://127.0.0.1:8788/?key=xxx
# 配好后总控台顶部会出现「麦田大屏」入口，一键跳转。
MAITIAN_URL = os.environ.get("MAITIAN_URL", "")

# 小红书采集结果所在的飞书多维表格地址（拾贝 xhs2feishu 写入的那张表）。
XHS_FEISHU_URL = os.environ.get("XHS_FEISHU_URL", "")

# 任务互相触发的层数上限（防死循环，对齐 agent-autoloop 思路）。
# 只统计「机器自动触发机器」的链条；人工打回 / 通过 / 重试沿用原层数，不会把作者自己锁死。
MAX_TRIGGER_DEPTH = int(os.environ.get("CONTENT_LOOP_MAX_DEPTH", "6"))

# 同一个 Run 因服务重启被自动续跑的次数上限，防止「一跑就崩、一启动又续跑」的死循环
MAX_AUTO_RESUMES = int(os.environ.get("CONTENT_LOOP_MAX_AUTO_RESUMES", "3"))

# 管理员口令：配置后 /api 与 /outputs 需要先访问 /login?token=口令 拿到 Cookie。
# 监听非本机地址（上云）时必须配置，否则拒绝启动。
ADMIN_TOKEN = os.environ.get("CONTENT_LOOP_ADMIN_TOKEN", "")

# 文章项目内部辅助资源子目录名（参考 starwrite 文章项目目录规范）
ASSETS_SUBDIR = "_资源"


def ensure_dirs() -> None:
    """确保输出目录和状态目录存在。"""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def has_cover_api_key() -> bool:
    """是否已配置封面生图 Key。"""
    return bool(os.environ.get("COVER_API_KEY") or os.environ.get("OPENAI_API_KEY"))


def has_deepseek_key() -> bool:
    """是否已配置 DeepSeek Key。"""
    return bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())


def deepseek_model() -> str:
    """当前使用的 DeepSeek 模型名（运行时读取，便于改 .env 后测试）。"""
    return os.environ.get("DEEPSEEK_MODEL", "").strip() or DEEPSEEK_DEFAULT_MODEL


def gemini_model() -> str:
    """当前使用的 Gemini 模型名（运行时读取）。"""
    return os.environ.get("GEMINI_MODEL", "").strip() or GEMINI_DEFAULT_MODEL


def gpt_model() -> str:
    """当前使用的 GPT 模型名（运行时读取）。"""
    return os.environ.get("GPT_MODEL", "").strip() or GPT_DEFAULT_MODEL


def engine_available(engine: str) -> bool:
    """这个写作引擎现在能不能用：接口类看有没有 Key，命令行类看本机装没装。"""
    import shutil as _shutil

    keys = {"gemini": "GEMINI_API_KEY", "gpt": "GPT_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
    if engine in keys:
        return bool(os.environ.get(keys[engine], "").strip())
    return bool(_shutil.which(engine))


def current_writer() -> str:
    """全局“写作用谁”（运行时读取，总控台顶部切换后立即生效）。

    顺序：.env / 设置里的 DEFAULT_WRITER → 配了 Gemini Key 用 gemini → 配了 DeepSeek Key 用 deepseek → codex。
    """
    explicit = os.environ.get("DEFAULT_WRITER", "").strip().lower()
    if explicit in WRITER_ENGINES:
        return explicit
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return "gemini"
    if has_deepseek_key():
        return "deepseek"
    return "codex"


def resolve_script_engine(run_writer: str = "") -> str:
    """口播、课程物料、事实核对用哪个引擎：SCRIPT_WRITER（单独指定）→ 全局写作引擎。"""
    explicit = os.environ.get("SCRIPT_WRITER", "").strip().lower()
    if explicit:
        return explicit
    return current_writer() or (run_writer or "codex").strip().lower()


def codex_model() -> str:
    """codex CLI 实际会用的模型：.env 的 CODEX_MODEL，否则 ~/.codex/config.toml 的 model。"""
    if os.environ.get("CODEX_MODEL"):
        return os.environ["CODEX_MODEL"]
    cfg = Path("~/.codex/config.toml").expanduser()
    if cfg.exists():
        for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("model ") or line.strip().startswith("model="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "codex 默认模型"


def claude_model() -> str:
    """claude CLI 实际会用的模型：~/.claude/settings.json 的 model，没写就是 CLI 默认。"""
    cfg = Path("~/.claude/settings.json").expanduser()
    try:
        import json as _json

        model = _json.loads(cfg.read_text(encoding="utf-8")).get("model") if cfg.exists() else None
    except ValueError:
        model = None
    return model or "Claude Code 默认模型"


def engine_label(engine: str, effort: str = "") -> str:
    """给日志、界面和文件看的“用什么写的”：引擎 + 实际模型 + 调用方式。"""
    if engine == "deepseek":
        fast = "，快写" if effort == "low" else ""
        return f"DeepSeek {deepseek_model()}（接口{fast}）"
    if engine == "gemini":
        return f"Gemini {gemini_model()}（次元神接口）"
    if engine == "gpt":
        return f"GPT {gpt_model()}（次元神接口）"
    if engine == "codex":
        return f"Codex CLI（{codex_model()}）"
    if engine == "claude":
        return f"Claude Code CLI（{claude_model()}）"
    if engine.startswith("agent"):
        return f"当前 agent 自己写（{engine.partition(':')[2] or '未注明'}）"
    return engine


def has_unifuncs_key() -> bool:
    """是否已配置 UniFuncs 搜索 Key（检查当前环境及 vibe-random/.env）。"""
    if os.environ.get("UNIFUNCS_API_KEY"):
        return True
    vr_env = VIBE_RANDOM_DIR / ".env"
    if vr_env.exists():
        for line in vr_env.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("UNIFUNCS_API_KEY=") and line.split("=", 1)[1].strip():
                return True
    return False
