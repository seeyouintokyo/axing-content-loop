# 参与麦田

谢谢你愿意一起把麦田做好。bug 修复和使用上的问题仍然欢迎，比如已有平台改版、安装体验、Windows 兼容和数据看板。

**不接受平台扩展类 PR。** 新平台由官方团队统一开发和维护。想接入新平台，请提 [issue](https://github.com/CzzzzzzJ/mdldm-maitian/issues)，不要开 PR。这类 PR 会直接关闭。

## 先了解麦田的三个部分

| 部分 | 在哪 | 负责什么 |
|---|---|---|
| 麦田 Skill | 本仓库 `skills/maitian-publish/` | 看片、按平台规则写文案，生成清单 `publish.json` 并校验 |
| 麦田本体 | 本仓库 `src/` | 调度、任务状态、防重、取链接、每天采数据、飞书通知、网页大屏 |
| 麦田发布助手 | [mdldm-maitian-publisher](https://github.com/CzzzzzzJ/mdldm-maitian-publisher)（Chrome 插件） | 在用户自己的浏览器里打开各平台上传页，填写并核对 |

## 提 PR 前

- 一个 PR 只做一件事。不要把多件互不依赖的改动放进同一个 PR。这类 PR 会直接关闭，请拆开再提。
- 不接受平台扩展类 PR。新平台由官方团队统一开发和维护；想接入新平台，提 issue，不要开 PR。已有平台的 bug 修复仍然欢迎。
- 大改动，或会改到账号、登录态、调度这些公共结构的，先开 issue 或在 [Discussions](https://github.com/CzzzzzzJ/mdldm-maitian/discussions) 里聊方案，确认后再动手。
- 不要提交任何账号、Cookie、token、个人数据或截图里的隐私信息。
- `node --test tests/` 能过；改了页面逻辑，附一张前后对比截图。
- 写清楚在什么系统、什么版本上验证过。

## 不知道从哪开始？

看带 [`good first issue`](https://github.com/CzzzzzzJ/mdldm-maitian/labels/good%20first%20issue) 标签的 issue，或者在 Discussions 的 [Show and tell](https://github.com/CzzzzzzJ/mdldm-maitian/discussions/categories/show-and-tell) 晒一晒你自己改的版本。合入的贡献会写进 [SHOWCASE.md](SHOWCASE.md)，并在麦当的视频 / X 上点名感谢。
