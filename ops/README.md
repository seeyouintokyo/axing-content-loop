# ops

阿星各网站的部署和运维仓库。各网站的代码在各自的仓库里；这里放的是把它们拼成一个站的那一层：Nginx、systemd、DNS、部署记录和操作手册。

**任何人或 AI 来部署、改服务器之前，先读完这一页。**

## 站点表

| 域名 | 仓库 | 端口 | systemd 服务 | 数据和密钥目录（服务器上） | 状态 |
|---|---|---|---|---|---|
| example.com（计划，2026-11-20 定；当前仍在 home.example.com） | YOUR_GITHUB/homepage | 3000 | homepage | 密钥和订单库：`/root/homepage-secrets/` | 已上线，发布 6eb0c31（2026-11-18）；`systemctl is-active homepage` = active，`/`、`/works`、`/courses`、`/speaking` 均 200 |
| xmas.example.com | YOUR_GITHUB/xmas-2026 | 3100 | xmas | 数据：`/root/xmas-data/`；密钥：`/root/xmas-secrets/xmas.env` | 已上线（2026-11-18，发布 05e5a46）；`systemctl is-active xmas` = active，`/api/trees` 返回 JSON，`XMAS_UPLOADS=0` |
| redtool.example.com | （未接入，纯静态） | 无（静态文件） | 无 | 站点根目录：`/www/wwwroot/redtool.example.com` | 2026-11-20 从 example.com 挪过来（RedTool 技术支持页） |
| liuyao.example.com | （未接入，纯静态） | 无（静态文件） | 无 | 站点根目录：`/www/wwwroot/liuyao.example.com`（Nginx 直接返回，无反向代理） | 在运行，**不要动** |
| lab.example.com | YOUR_GITHUB/vibe-random（`works/beijing-civ-map` 分支的 `works/_lab/site/`） | 无（静态文件） | 无 | 站点根目录：`/www/wwwroot/lab.example.com`（Nginx 直接返回，无反向代理） | 已上线（2026-11-27）；`/`、`/sunset/`、`/graveyard/`、`/beijing/`、`/gba/` 均 200 |
| xmas-preview.pages.dev | YOUR_GITHUB/xmas-2026（静态包） | — | — | — | 已上线（2026-11-17），Cloudflare Pages，只给自己预览 |

服务器：阿里云 ECS `ECS_INSTANCE_ID`，河源（cn-heyuan）。域名 `example.com` 已备案。

状态一列以《部署日志.md》最新一节为准；状态变了，两处一起改。

## 这个仓库里有什么

| 文件 | 内容 |
|---|---|
| `README.md` | 本页：站点表和规则 |
| `部署日志.md` | 每次部署或改服务器追加一节。**先看最新一节，了解现状** |
| `SEO与GEO.md` | 搜索和 AI 引用的做法、已做和待做 |
| `操作手册.md` | 发布、回滚、查状态、加新子站、续证书的步骤 |
| `部署提示词.md` | 交给部署 AI 的提示词 |
| `项目总述.md` | 每个项目的页面、商品、支付流程等细节 |
| `nginx/` | 每个子域名一份 Nginx 配置 |
| `systemd/` | 每个服务一份 unit 文件 |
| `dns.md` | 解析记录 |

## 规则

1. **仓库要和服务器一致。** 在服务器上改了 Nginx、systemd 或 DNS，同一次把改动提交到这里，并在部署日志里记一节。发现两边不一致时，以服务器为准，把服务器上的抄回来，并在日志里写明。
2. **密钥不进仓库。** 只记"叫什么、放在服务器哪个路径"，不记值。Token、AccessKey、口令也不写进日志和对话。
3. **不碰的东西：** `/root/homepage-secrets/`、`/root/xmas-secrets/` 不读取、不打印、不移动；`/root/xmas-data/` 和订单库不删除；六爻算卦站的配置不改。
4. **改 DNS 先问阿星。** 改 Nginx 先把完整配置给阿星看，`nginx -t` 通过再生效。
5. **不改业务代码。** 部署因代码出错，记下报错，交回各自的代码仓库处理。
6. **如实记录。** 失败写失败，没验证写没验证。

## 新开一次部署

把 `部署提示词.md` 里的那段话发给能登录阿里云的 AI，并告诉它这次要做什么。
