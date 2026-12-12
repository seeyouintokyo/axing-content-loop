# viral-cover

中文知识类爆款封面的生成流水线。一次出两张：公众号 2.35:1 + 小红书 3:4，需要时加 4:3。

不是「让 AI 随便画个封面」，而是**按固定规范生成 + 逐项验收**：锁定色彩、锁定标题三行结构、锁定素材来源，出来的每张都像同一个账号的。

## 装法

```bash
cp -r . ~/.workbuddy/skills/viral-cover
```

或放进项目里的 `.workbuddy/skills/viral-cover`。Agent 读到 `SKILL.md` 就会按里面的流程走。

## 用法

```bash
pip install pillow requests

export COVER_API_BASE="https://www.unikeyx.com/v1"
export COVER_API_KEY="sk-..."
export COVER_IMAGE_MODEL="gpt-image-1"

# 先看 prompt，不花钱
python3 scripts/cover.py --format xhs \
  --line1 "3年了" --line2 "和Claude聊完IP打造" --line3 "我发现自己完全错了" \
  --brand "阿星 · AI 实操" --dry-run

# 出图（默认两张，两次独立请求）
python3 scripts/cover.py --format both \
  --line1 "3年了" --line2 "和Claude聊完IP打造" --line3 "我发现自己完全错了" \
  --brand "阿星 · AI 实操" --portrait ./me.jpg --outdir ./covers
```

## 输出

| 版式 | 请求尺寸 | 成片 | 附加 |
|---|---|---|---|
| `wechat` | `1536x640` | 1504×640（2.35:1） | 900×383 |
| `xhs` | `1024x1536` | 1080×1440（3:4） | — |
| `bili` | `1024x768` | 1200×900（4:3） | 800×600 |

`--format both` 出前两张（默认），`--format all` 加 4:3。

## 规矩（摘几条）

- 底色只有 `#FFF6BB`，文字只有深黑 `#111111` 和正红 `#FF0808`，高亮只有 `#FFD400`。
- 一次生成，禁止拼贴。参考图只喂给模型看，不贴进成品；后期只许裁切、抹水印、等比缩放。
- 素材必须有实物参考：人像、logo、产品界面截图，缺一样就停下要，别用文字描述硬画。
- 标题逐字不改，超 20 字就砍。
- UI 卡片里不许出现任何文字——写了必出乱码。

## API

默认走 UNIKey（`https://www.unikeyx.com/v1`）。`COVER_API_BASE` / `COVER_API_KEY` / `COVER_IMAGE_MODEL` 三个环境变量可切到任意 OpenAI 兼容服务。

Key 只从环境变量读，不接受命令行明文。仓库里不要放 key。

## 依赖

Python 3.9+，`pillow`、`requests`。`--mode` 三档：`generations` 纯文生图、`edits` 带参考图重绘（人像最像本人）、`chat` 走 chat/completions。

MIT.
