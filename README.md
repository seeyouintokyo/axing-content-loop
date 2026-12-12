# axing-content-loop

阿星 AI 工作室的内容生产基建，单仓库（monorepo）平替版。原为多个私有仓库，这里合并成一套、剥掉个人信息后开源：**代码与 Skill 全量，付费课程/文章/照片/视频素材不含在内**。

> 敏感信息说明：本仓库已做脱敏。真实密钥、域名、服务器 IP、微信号、课程价格、学员数据均不在仓库里；所有占位符（`YOUR_WECHAT_ID`、`SERVER_PUBLIC_IP`、`YOUR_GITHUB` 等）需你换成自己的值。

## 目录导航

| 目录 | 是什么 | 怎么用 |
|---|---|---|
| [`content-loop/`](content-loop/) | 内容总控台：每日待办、公众号文章流水线、课程物料、口播脚本、剪辑交接、IP 成长记录 | `cd content-loop && ./axing today`（见 `content-loop/AGENTS.md`） |
| [`writing-dna/`](writing-dna/) | 阿星写作 DNA：公众号长文的唯一写作 Skill，基于 286 篇历史文章蒸馏 | 装到 `~/.claude/skills/` 或 Codex `$axing-writing-dna` |
| [`layout/`](layout/) | 阿星排版器：Markdown 一键排成公众号文章 | 离线网页版 / CLI / AI Skill，共用一套 JS 引擎 |
| [`cover/`](cover/) | viral-cover：中文知识类爆款封面流水线，一次出公众号 2.35:1 + 小红书 3:4 | `cp -r cover ~/.workbuddy/skills/viral-cover` |
| [`video-skills/`](video-skills/) | 视频三件套：写口播稿 / 录屏准备 / 口播包装 | 三个独立 Skill，见各自 `SKILL.md` |
| [`maitian/`](maitian/) | 麦田：多平台自媒体发布中控与数据监控（**第三方项目**，见下） | 一行安装脚本见其 `README.md` |
| [`ops/`](ops/) | 运维：部署文档、Nginx/systemd 配置副本、DNS 记录模板 | 部署新站时参考；服务器信息已泛化 |

## 依赖关系

`content-loop`（总控台）是核心，它调用其余 Skill 完成整条流水线：

```
content-loop（总控台 ./axing）
 ├─ writing-dna   → 写公众号长文
 ├─ layout        → 排版
 ├─ cover         → 双封面（公众号 + 小红书）
 ├─ video-skills  → 口播稿 / 录屏准备 / 口播包装
 └─ maitian       → 多平台发布与数据（外部进程，总控台只放一个跳转链接）
```

`ops/` 独立，是服务器部署与运维的文档和配置副本。

## 快速开始

最核心的一条：总控台。

```bash
cd content-loop
./axing today        # 今天该干啥（读各仓库计划表/清单/脚本）
./axing --json today # 机器可读
```

其余子项目按各自 `README.md` / `SKILL.md` 安装。总控台的网页版 `content-loop/start-all.sh`（http://127.0.0.1:8787）。

## 脱敏占位符对照

用到时把这些占位符换成你自己的值（多数在 `.env.example` / `ops/` / `layout/` / `writing-dna/` 里）：

| 占位符 | 含义 |
|---|---|
| `YOUR_WECHAT_ID` | 原微信号 |
| `YOUR_GITHUB` | 原 GitHub 用户名 |
| `example.com`（及 `*.example.com`） | 原域名及全部子域 |
| `SERVER_PUBLIC_IP` | 原服务器公网 IP |
| `ECS_INSTANCE_ID` | 原阿里云 ECS 实例 ID |
| `<RECORD_ID>` | 原阿里云云解析记录 ID |

密钥一律不进仓库：配置统一写在 `.env`（已被 gitignore），各子项目的 `.env.example` 是模板。

## 第三方代码声明

- `maitian/` 是第三方开源项目 [mdldm-maitian](https://github.com/CzzzzzzJ/mdldm-maitian)（作者「麦当 mdldm」，MIT）。这里按 vendor 方式纳入，保留原协议与署名；不属阿星原创。
- 其余目录为阿星 AI 工作室原创，MIT。

## 协议

MIT，见 [LICENSE](LICENSE)。
