# Handoff 总结 · 阿星本地内容总控台（`axing-content-loop`）

- **工作区路径**：`~/Downloads/code/axing-content-loop`
- **一条命令启动**：`./start.sh`（默认端口 `8787`，被占自动顺延至 `8788` 等可用端口）
- **测试命令**：`python3 -m unittest discover -s tests -v`（共 10 项；本机没有 layout 时排版那项自动跳过）
- **核心红线**：只从外部只读调用 4 个主力仓（`writing-dna`、`layout`、`cover`、`vibe`），不改它们任何源码；不做假数据。

---

## 一、已落地的架构与核心模块

### 1. 事件溯源内核（对齐 `KKKKhazix/agent-autoloop` 4 项核心思想）
- `app/store.py`：追加式事件日志 `.state/events.jsonl`，所有 Run 状态由 `replay_events()` 纯函数推导，重启无损还原。
- `app/pipeline.py`：
  - 初稿完成后写入 `review.requested` 并退出线程，**挂起等拍板零进程占用**；拍板通过写入 `review.approved` 并发跑下游三路（重启后仍接原 `run_id` 继续）；
  - 启动自动 `resume_incomplete_runs()` 续跑中断任务；
  - 每次任务/事件互相触发递增 `depth`，超过 `MAX_TRIGGER_DEPTH=6` 熔断（`LoopDepthError` + `loop.guard_triggered`）；
  - 记录每步真实耗时，并在关键节点通过通道插件广播通知。
- `app/scheduler.py`：每日定时选题雷达（一天只触发一次，持久化在 `.state/scheduler.json`）。
- `app/server.py`：零外部依赖 `ThreadingHTTPServer`，提供 REST API、SSE `/api/events`、`/api/runs/<id>/events` 事件流、`/outputs/` 交付物静态托管。

### 2. 独立适配器插件（`app/adapters/`，自动发现，加能力只加文件不改旧代码）
- `app/adapters/radar.py`：只读调用 `~/Downloads/code/vibe/vibeflow`（HN / GitHub Trending / follow-builders / UniFuncs + 历史标题查重打分）+ 并行解析 `feeds.json`（少数派、36氪、阮一峰周刊、V2EX、知乎热榜、OpenAI Blog 等 RSS/Atom 源）。
- `app/adapters/media.py`：自动抓取来源新闻页真实配图（兼容 GBK/UTF-8、Referer 防盗链、PIL 校验）落盘 `_资源/新闻配图-01.*`；`sanitize_missing_images()` 拦截 AI 编造的本地假路径转 `[[待补配图：...]]`，杜绝裂图。
- `app/adapters/writer.py`：只读加载 `~/Downloads/code/writing-dna/SKILL.md`（及默认饼干风参考），调本机 `codex` / `claude` CLI 生成 `任务说明.md` + `文章母稿.md`；打回重写会带当前母稿做局部精修。
- `app/adapters/layout.py`：调用 `node ~/Downloads/code/layout/bin/layout.mjs <文章母稿.md> -o 公众号排版.html --preview`（默认大气+阿星，排版前二次防裂图检查，预览页移入 `_资源/`）。
- `app/adapters/cover.py`：调用 `python3 ~/Downloads/code/cover/scripts/cover.py --format both ...`（无 `COVER_API_KEY` 时自动 `--dry-run` 输出 `封面_提示词.md`）。
- `app/adapters/script.py`：生成录屏用 **90 秒提词器版** `短视频脚本_提词器.txt`。规则读 `video-script/SKILL.md`；配了 `DEEPSEEK_API_KEY` 默认用 DeepSeek（`DEEPSEEK_MODEL`，默认 `deepseek-v4-pro`），`SCRIPT_WRITER` 可改回 codex / claude。

### 3. 独立通知通道插件（`app/channels/`，自动发现）
- `app/channels/desktop.py`：macOS 原生桌面通知（零配置已实测连通）。
- `app/channels/feishu.py`：飞书群自定义机器人交互卡片（配 `FEISHU_WEBHOOK_URL` 即启用，无需新建飞书应用）。
- `app/channels/webhook.py`：通用 JSON Webhook（配 `GENERIC_WEBHOOK_URL` 即启用）。

### 4. 前端与文章项目交付目录
- `web/index.html` / `web/styles.css` / `web/app.js`：一屏四宫格（`#FAF7F0` / `#1F1D1A` / `#C8402F`），7 颗实时流水线状态灯、定时雷达开关、测试通知、一键补抓新闻图、富文本 `ClipboardItem`「复制全文到公众号」（已修纯文本乱码）、文风下拉框已改为「默认：饼干风」。
- `app/delivery.py`：对齐 `starwrite` 文章项目目录规范（未用其 Skill 内容与 UniFuncs）：根目录纯中文平铺（`任务说明.md`、`文章母稿.md`、`公众号排版.html`、`封面_*.png` 或 `封面_提示词.md`、`短视频脚本.md`、`交付清单.md`），辅助文件归入 `_资源/`，交付清单不含绝对路径和密钥。

---

## 二、当前环境与未配置项

1. **本机 CLI**：`codex` 已登录可用（默认引擎）；`claude` 未登录（需运行 `/login`）。
2. **可选环境变量**（见 `.env.example`）：
   - `COVER_API_KEY`：未配（封面走 `--dry-run` 提示词模式）；
   - `FEISHU_WEBHOOK_URL`：未配（飞书群自定义机器人 Webhook，30 秒可建）；
   - `UNIFUNCS_API_KEY`：自动读取了 `vibe/.env` 中的配置，可用。
3. **公众号认证**：已确认暂不花 300 元认证服务号，用「复制全文到公众号」一键富文本粘贴即可满足日常发文。

---

## 三、下一步待做（已对齐方向，待新会话直接开工）

目标：**部署上线到阿里云 ECS（参考 `~/Downloads/code/homepage/.appmanager/` 的 `appmanager` 方式）并集成进 `~/Downloads/code/homepage` 作品集**。

1. **云端写作引擎 + BYOK（访客自带 Key）+ 管理员口令**：
   - 新增标准 HTTP API 写作引擎（兼容 OpenAI / 通义千问 / Claude API Key），摆脱 ECS 上无法交互登录本机 CLI 的限制；
   - 陌生访客默认可免费浏览精选产出与公开选题雷达，试用 AI 写稿时在前端填自己的 Key（仅存浏览器 `localStorage`，单次请求透传，服务端不落盘、不写日志）；管理员输口令用服务器默认配置。
2. **补齐实用小功能 & 飞书远程拍板**：
   - 补「取消运行中任务」按钮；
   - 配置 `FEISHU_WEBHOOK_URL` 并给飞书卡片加上带签名的一次性拍板链接（上云后手机飞书点一下即可远程通过）。
3. **阿里云 ECS `appmanager` 部署配置 + 集成 `homepage` 作品集**：
   - 准备 `.appmanager` 启动/停止脚本与 4 个外部依赖仓的云端部署策略；
   - 在 `~/Downloads/code/homepage`（Next.js）新增「阿星内容总控台」作品集卡片与在线体验入口。
