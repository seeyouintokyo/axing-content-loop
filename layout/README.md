# 阿星排版器 · axing-layout

把 Markdown 排成公众号文章：导入文章和图片，选择风格与配色，预览后复制到公众号编辑器。

作者阿星，微信 **YOUR_WECHAT_ID**，欢迎加我交流。

开源免费，MIT 协议。提供离线网页版、命令行和 AI Skill，共用同一套 JavaScript 排版引擎，无第三方 npm 依赖。网页版排版本身不调用模型，不需要 API Key。

![阿星排版器界面](docs/images/overview.png)

## 直接用网页版

1. [下载源码 ZIP](https://github.com/YOUR_GITHUB/axing-layout/archive/refs/heads/main.zip)，解压。
2. 用浏览器打开 `dist/index.html`，无需安装 Node.js，断网也能排版。
3. 把 Markdown 文件和对应图片一起拖进去，也可以直接粘贴 Markdown。
4. 选择风格和配色，点击「复制全文到公众号」，粘贴到公众号正文编辑器。

也可以点击「下载 HTML」保存排版结果。公众号文章标题需在后台单独填写。

## 能做什么

- **5 套风格 × 6 套配色**：风格决定版式，配色决定颜色，可独立切换。
- **实时预览**：左侧编辑 Markdown，中间查看手机宽度下的排版，右侧查看检查结果。
- **列表编号**：保留被图片或段落隔开的编号；全写成 `1.` 的列表自动顺序编号。
- **常用内容**：标题、加粗、高亮、下划线、引用、提示框、代码块、表格、图片和图注。
- **本地图片**：嵌入导出的 HTML；网页版会压缩较大的静态图片，GIF 保留动画。
- **粘贴前检查**：检查部分不兼容写法、字号、缺失图片和外链等问题。

| 风格 | ID | 配色 | ID |
| --- | --- | --- | --- |
| 大气（默认） | `airy` | 阿星（默认） | `axing` |
| 标准 | `standard` | 阿星黄底 | `axing-yellow` |
| 卡片 | `card` | 白底红 | `frank` |
| 杂志 | `magazine` | 青灰 | `teal` |
| 极简 | `minimal` | 藏蓝 | `navy` |
| | | 奶咖 | `coffee` |

## 命令行

需要 Node.js 18 或更高版本，无需执行 `npm install`。

```bash
git clone https://github.com/YOUR_GITHUB/axing-layout.git
cd axing-layout
node bin/axing-layout.mjs "文章.md" --preview
```

默认在文章旁生成正文 HTML 和可切换风格的预览页。图片相对路径以 Markdown 所在目录为准。

```bash
# 指定风格、配色和输出位置
node bin/axing-layout.mjs "文章.md" -s magazine -p coffee -o "正文.html" --preview

# 查看可用风格和配色
node bin/axing-layout.mjs --list

# 只检查，不生成文件
node bin/axing-layout.mjs "文章.md" --check
```

完整参数见 [SKILL.md](SKILL.md)。命令行图片压缩在 macOS 上使用系统自带的 `sips`；其他系统会保留原图数据。

## 作为 AI Skill 使用

把完整仓库放进支持 `SKILL.md` 的工具的技能目录，并将文件夹命名为 `axing-layout`。例如 Claude Code 的 `~/.claude/skills/axing-layout` 或 Codex 的 `~/.codex/skills/axing-layout`。

随后提供 Markdown 路径并说明：「用 axing-layout 把这篇排成公众号文章，生成可换风格的预览页。」

Skill 让 Agent 执行排版命令、读取简短检查结果；正文 HTML 由代码生成。

## Markdown 约定

- 第一个 `#` 作为文章标题，不放进正文；`##` 作为章节标题，可自动编号。
- `**加粗**`、`==高亮==`、`++下划线++`；独立成段的高亮会渲染为金句卡。
- `> 引用`；`> [!TIP] 标题`、`> [!NOTE] 标题` 等渲染为提示框。
- 代码块可携带语言或 `Prompt` 标签。
- `[[待补：这里插入视频]]` 渲染为待补素材占位框。
- 外链渲染为普通文字；本项目实现的是常用 Markdown 子集。

可参考 [示例文章](web/sample/示例文章.md) 和 [飞书导出示例](fixtures/飞书导出示例/飞书导出.md)。

## 图片、复制与保存

本工具负责排版，不直接上传图片到公众号，也不自动发布文章。粘贴后需等待公众号完成图片处理，并在保存后重新打开检查。网络图片还取决于来源是否可访问。

本地预览和检查通过不代表公众号保存后的效果一定相同。若浏览器不允许一键复制，可在预览区域手动选择并复制；线上使用建议通过 HTTPS 访问。

文章在本地浏览器处理；引用网络图片时，浏览器仍会访问图片来源。网页会在当前浏览器保存部分编辑状态。

## 开发与部署

```bash
npm test          # 构建并运行测试
npm run build    # 重新生成 dist/index.html
```

`src/` 是解析和渲染引擎，`web/` 是网页界面，`bin/` 是命令行入口，`tools/bundle.mjs` 将它们打包成单文件网页。

将 `dist/` 部署到静态网站托管服务即可。仓库已包含 Vercel 配置：构建命令 `npm run build`，输出目录 `dist`。

修改排版引擎或界面后，请重新构建并提交更新后的 `dist/index.html`，确保下载即用的网页版与源码一致。

## 反馈与许可证

作者阿星，微信 **YOUR_WECHAT_ID**，使用中有问题或想交流可以直接加我。

欢迎通过 [Issues](https://github.com/YOUR_GITHUB/axing-layout/issues) 提交问题。描述使用的浏览器、风格与配色，并附上可复现的 Markdown 示例（请先移除私人内容）。

[MIT License](LICENSE) · Copyright (c) 2026 axingAI Studio
