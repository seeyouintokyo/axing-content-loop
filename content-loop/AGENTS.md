# 阿星内容总控台：给 agent 的说明

你在阿星（公众号「阿星AI工作室」）的内容总控仓库里。这里能做：每天该干什么、公众号文章流水线、课程物料（软文 / 朋友圈 / 课程口播）、口播脚本两版、剪辑交接、各项目状态、IP 成长记录。

**不用开网页。** 下面的能力都能用 `./axing` 命令直接做（在任何目录都可以用绝对路径调用：`~/Downloads/code/axing-content-loop/axing`）。网页总控台（`./start-all.sh`，http://127.0.0.1:8787）只是同一套能力的界面。

**端口约定（三件套，别乱动）**：总控台 8787（`./start-all.sh` 拉起）· 麦田大屏 8788（麦田守护进程托管）· 小红书采集服务 8789（xhs2feishu 的 `src/server.mjs`，现在扩展已直连飞书、一般不用起）。总控台顶部「麦田大屏」「小红书采集」两个按钮，分别跳麦田大屏和飞书多维表格，地址在 `.env` 的 `MAITIAN_URL` / `XHS_FEISHU_URL`（都能在总控台「设置」里改）。

## 先跑这个

```bash
./axing today
```

告诉你今天建议先做的事（来自各仓库的计划表、清单、还没拍的视频脚本）和今天各仓库动过的代码。每条都写了出处文件。

## 阿星说什么 → 你做什么

| 阿星说 | 做法 |
|---|---|
| 今天干啥 / 还有什么没做 | `./axing today` |
| 写课程软文 / 朋友圈 / 卖课口播 | 先 `./axing course list` 看课程 id 和价格；价格标着“待阿星确认”时先问阿星，用 `./axing course price <id> --price ... --period ...` 改；再 `./axing course gen <id> --kinds softpost,moments,script --platform 视频号/抖音 --notes "这次的角度"`。输出里的 ⚠️ 没依据项必须转告阿星 |
| 阿星说“你自己写”，或你就是 WorkBuddy / 桌面版 agent | `./axing course brief <id> --kind softpost（或 moments、script）` 拿写作包（和后台 DeepSeek 拿到的规则、事实、配图完全一样），用你自己的模型照着写，再 `./axing course import <id> --kind ... --file <文件> --by "<你的名字和模型>"`。系统会落盘、出两版口播、记执笔人并做事实核对 |
| 把文章 / 素材写成短视频口播、提词器稿 | `./axing script <文件.md> --seconds 90 --notes "补充要求"`，同目录出 `_剪辑版.md`（带画面标注）和 `_提词器.txt`（纯文字直接念）。交给模型的只有格式规则 `rules/口播格式.md`（真实、平台红线、署名），写法和结构由模型按作品资料自己定；`video-script` 的写法模板不再使用 |
| 录完了，帮我剪 | `./axing handoff --course <课程任务id> --raw <原片> --mats <素材文件夹>`（或 `--dir <口播目录>`），把输出的“一键剪辑提示词”照着做：用 `video/skills/video-package` 剪 |
| 我要录 XX，脚本在哪 | `./axing scripts 圣诞树`（各仓库的提词器 / 剪辑脚本，按作品分组）；`./axing today` 里“还没拍”的每条也带脚本路径 |
| 各项目进度 / 哪些没提交 | `./axing projects` |
| 记这个月的四个数 / 记复盘 | `./axing ip --month 2026-12 --income 3000 --tickets 5`；`./axing ip --note "想法"` |
| 写一篇公众号文章（全流程） | 1）把真实事实写成一个笔记文件（不能编，没有的写 `[[待补：…]]`）；要配截图就先截好。2）`./axing article new --title "…" --notes-file 笔记.md --images 图1.png 图2.png`，等初稿写完。3）**看输出里的 ⚠️ 没依据项（系统已自动对照素材核过一遍，也写在 `事实核对.md`），再自己逐段核对母稿**：删掉笔记里没有的经历、数字、轶事，图注要和图对得上，然后告诉阿星改了什么。4）阿星同意或明确让你全做完时，`./axing article approve <任务id>`：同时出排版、双封面（没配生图 Key 时只出提示词）、口播两版。5）`./axing today add "录《…》口播" --script <提词器路径>` 把后续要阿星做的事加进今天 |
| 写给某个阶段的人 | `./axing stages` 看 S1–S7；`course gen` / `course brief` / `script` 都能加 `--stage S5` |
| 出封面 | 公众号 2.35:1 和小红书 3:4 是**两张图，分开出，绝不拼在一张里**。配了生图 Key（总控台「设置」或 `.env` 的 `COVER_API_KEY`）就 `./axing cover <任务id>` 直接出 PNG；没配：**你自己能生图**就分别读任务目录里的 `封面_提示词_公众号.md`、`封面_提示词_小红书.md`，把里面列的人像照和界面截图当参考图，一次出一张；**你不能生图**就 `./axing cover <任务id>`，会本地出 SVG 版两张（真人抠图 + 真实截图）。人像照在 `data/portraits/` |
| 给今天加一条待办 | `./axing today add "要做的事" --script <相关文件路径>` |

加 `--json` 放在命令前（`./axing --json today`）得到机器可读结果。

## 事实从哪来（不能编）

- 课程价格、原价、期次、状态：`data/courses.json`（阿星在网页或 `course price` 里确认的为准）。
- 课程详述、口径、红线：`~/Downloads/code/content-archive/paid-courses/课程事实总表.md`（只读）。
- 阿星背景：同目录 `README.md` 的“一、我是谁”。
- IP 定位、语气、待办：`~/Downloads/code/about/阿星IP总方案.md`（只读；不要改它，阿星的数和复盘记在 `.state/ip.json`）。
- 写法规则：本仓库 `rules/`（课程软文、朋友圈），改写法只改这里。

## 写作用哪个模型

全局只有一个开关：总控台顶部「写作用」，或 `.env` 的 `DEFAULT_WRITER`（gemini / deepseek / codex / claude）。文章、口播、课程物料、事实核对都跟它走；命令里 `--engine` / `--writer` 可以临时指定。现在主力是 Gemini（次元神「Gemini Ultra」分组，`GEMINI_MODEL`，实测只有 gemini-3.8-flash 有通道），备用 DeepSeek。

## 每份文字都要写明“用什么写的”

后台写的会自动记（DeepSeek 型号 / Codex CLI 读的模型 / Claude Code CLI）；你自己写时 `--by` 必须写清你是谁、用的什么模型。

## 红线

- 不编学员案例、某次直播发生的事、数字、截图；没有就写 `[[待补：……]]`。
- “回放只增不减 / 价格只升不降”是对内口径，不能写给客户。不承诺包会、包变现、随叫随到。
- 小红书不谈钱、不写品牌名。
- Key 只在 `.env`（已被 git 忽略），不要写进任何文件或提交。
- 其他仓库只读；要改别的仓库先问阿星。

## 目录

```
app/            Python 后端（cli.py 命令行、course.py 课程物料、videoscript.py 两版口播、handoff.py 剪辑交接、today.py 每日待办、ip.py、workspace.py）
data/courses.json  课程清单（价格期次）
rules/          写法规则
projects.json   项目清单：路径、清单文件、计划表、视频脚本（today 和 projects 都读它）
outputs/        产物（文章任务、outputs/课程/）
web/            网页总控台
```

测试：`python3 -m unittest discover -s tests`。
